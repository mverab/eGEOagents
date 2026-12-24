"""Tracking worker: scheduling, manual-run cap, usage caps, missing answers."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from cloud import db as cloud_db
from cloud import projects, worker
from cloud.clock import iso
from cloud.security import new_id

T0 = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)
QUOTAS = {"projects": 3, "prompts": 50, "competitors_per_project": 5, "manual_runs_per_month": 2}


@dataclass(frozen=True)
class Answer:
    status: str
    text: str = ""
    cited_urls: Tuple[str, ...] = ()
    error: Optional[str] = None
    cost_usd: float = 0.01
    engine: str = "fake"
    prompt: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


class FakeEngine:
    def __init__(self, name: str, answers: List[Answer]) -> None:
        self.name, self.answers, self.calls = name, list(answers), []

    def ask(self, prompt: str) -> Answer:
        self.calls.append(prompt)
        return self.answers.pop(0) if self.answers else Answer("ok", text="no citations")


def analyze(answer: Answer, domain: str, competitors, brand_terms):
    hosts = [u.split("/")[2] for u in answer.cited_urls]
    tracked = [(domain, True)] + [(c, False) for c in competitors]
    return [
        (d, is_project, d in hosts, hosts.index(d) + 1 if d in hosts else None, d in answer.text)
        for d, is_project in tracked
    ]


class Clock:
    def __init__(self, t: datetime = T0) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture
def conn(tmp_path: Path):
    c = cloud_db.connect(str(tmp_path / "w.sqlite3"))
    cloud_db.migrate(c)
    yield c
    c.close()


def make_project(conn, email: str = "a@example.com", prompts=("best crm", "crm for startups"), competitors=("rival.com",)):
    account_id = new_id("acc")
    conn.execute("INSERT INTO accounts (id, email, created_at) VALUES (?, ?, ?)", (account_id, email, iso(T0)))
    project_id = projects.create_project(conn, account_id, name="", domain="acme.io", brand_terms="Acme",
                                         quotas=QUOTAS, now=T0)
    projects.add_prompts(conn, account_id, project_id, list(prompts), quotas=QUOTAS, now=T0)
    for c in competitors:
        projects.add_competitor(conn, account_id, project_id, c, quotas=QUOTAS, now=T0)
    return account_id, project_id


def run_all(conn, engines, clock=None, budget=worker.Budget(), **kw):
    return worker.run_pending(conn, engines=engines, budget=budget, clock=clock or Clock(), analyze=analyze,
                              domain_rows=lambda rows: rows, retry_pause=0, **kw)


def test_weekly_run_stores_answers_and_citations(conn) -> None:
    _, project_id = make_project(conn)
    engine = FakeEngine("openai", [
        Answer("ok", text="Acme and Rival", cited_urls=("https://rival.com/a", "https://acme.io/b")),
        Answer("ok", text="nothing here"),
    ])
    outcomes = run_all(conn, {"openai": engine})
    assert list(outcomes.values()) == ["done"]
    assert engine.calls == ["best crm", "crm for startups"]
    rows = conn.execute(
        "SELECT d.domain, d.cited, d.first_position FROM answer_domains d ORDER BY d.domain").fetchall()
    cited = {(r["domain"], r["cited"], r["first_position"]) for r in rows}
    assert ("acme.io", 1, 2) in cited and ("rival.com", 1, 1) in cited
    assert conn.execute("SELECT COUNT(*) FROM answers").fetchone()[0] == 2
    assert conn.execute("SELECT ROUND(SUM(cost_usd), 4) FROM usage").fetchone()[0] == 0.02
    assert json.loads(conn.execute("SELECT cited_urls FROM answers ORDER BY rowid").fetchone()[0])[0] == "https://rival.com/a"


def test_runs_are_weekly(conn) -> None:
    make_project(conn)
    clock = Clock()
    assert len(run_all(conn, {"openai": FakeEngine("openai", [])}, clock)) == 1
    clock.t = T0 + timedelta(days=6, hours=23)
    assert run_all(conn, {"openai": FakeEngine("openai", [])}, clock) == {}
    clock.t = T0 + timedelta(days=7)
    assert len(run_all(conn, {"openai": FakeEngine("openai", [])}, clock)) == 1


def test_project_without_prompts_is_not_scheduled(conn) -> None:
    make_project(conn, prompts=())
    assert run_all(conn, {"openai": FakeEngine("openai", [])}) == {}


def test_failed_call_is_missing_not_uncited(conn) -> None:
    make_project(conn, prompts=("best crm",))
    engine = FakeEngine("perplexity", [Answer("missing", error="timeout", cost_usd=0),
                                       Answer("missing", error="timeout", cost_usd=0)])
    run_all(conn, {"perplexity": engine})
    assert len(engine.calls) == 2  # retried once
    answer = conn.execute("SELECT status, error FROM answers").fetchone()
    assert tuple(answer) == ("missing", "timeout")
    assert conn.execute("SELECT COUNT(*) FROM answer_domains").fetchone()[0] == 0


def test_retry_recovers_an_answer(conn) -> None:
    make_project(conn, prompts=("best crm",))
    engine = FakeEngine("gemini", [Answer("missing", error="503"), Answer("ok", text="Acme")])
    run_all(conn, {"gemini": engine})
    assert conn.execute("SELECT status FROM answers").fetchone()[0] == "ok"


def test_daily_budget_skips_the_run_with_its_reason(conn) -> None:
    make_project(conn)
    budget = worker.Budget(daily_usd=0.05, account_monthly_usd=100, estimate_per_call_usd=0.02)
    engines = {"a": FakeEngine("a", []), "b": FakeEngine("b", [])}  # 2 prompts x 2 engines x 0.02 = 0.08
    outcomes = run_all(conn, engines, budget=budget)
    assert list(outcomes.values()) == ["skipped"]
    assert conn.execute("SELECT skip_reason FROM runs").fetchone()[0] == worker.SKIP_DAILY_BUDGET
    assert engines["a"].calls == []


def test_monthly_account_quota_skips(conn) -> None:
    account_id, _ = make_project(conn)
    conn.execute("INSERT INTO usage (account_id, kind, cost_usd, created_at) VALUES (?, 'engine', 14.99, ?)",
                 (account_id, iso(T0 - timedelta(days=1))))
    outcomes = run_all(conn, {"a": FakeEngine("a", [])})
    assert list(outcomes.values()) == ["skipped"]
    assert conn.execute("SELECT skip_reason FROM runs").fetchone()[0] == worker.SKIP_MONTHLY_QUOTA


def test_unsubscribed_account_is_skipped(conn) -> None:
    make_project(conn)
    outcomes = run_all(conn, {"a": FakeEngine("a", [])}, tracking_allowed=lambda c, a: False)
    assert list(outcomes.values()) == ["skipped"]
    assert conn.execute("SELECT skip_reason FROM runs").fetchone()[0] == worker.SKIP_NOT_SUBSCRIBED


def test_manual_runs_are_capped_per_month(conn) -> None:
    account_id, project_id = make_project(conn)
    worker.enqueue_manual(conn, account_id, project_id, quotas=QUOTAS, now=T0)
    with pytest.raises(projects.QuotaExceeded, match="already queued"):
        worker.enqueue_manual(conn, account_id, project_id, quotas=QUOTAS, now=T0)
    run_all(conn, {"a": FakeEngine("a", [])})
    worker.enqueue_manual(conn, account_id, project_id, quotas=QUOTAS, now=T0)
    run_all(conn, {"a": FakeEngine("a", [])})
    with pytest.raises(projects.QuotaExceeded, match="2 manual runs a month"):
        worker.enqueue_manual(conn, account_id, project_id, quotas=QUOTAS, now=T0)
    next_month = datetime(2027, 1, 1, tzinfo=timezone.utc)
    worker.enqueue_manual(conn, account_id, project_id, quotas=QUOTAS, now=next_month)


def test_manual_run_on_another_accounts_project(conn) -> None:
    _, project_id = make_project(conn)
    with pytest.raises(projects.NotFound):
        worker.enqueue_manual(conn, "acc_other", project_id, quotas=QUOTAS, now=T0)


def test_adapter_crash_marks_the_run_failed(conn) -> None:
    make_project(conn)

    class Broken:
        def ask(self, prompt: str):
            raise RuntimeError("bug")

    outcomes = run_all(conn, {"broken": Broken()})
    assert list(outcomes.values()) == ["failed"]
    assert conn.execute("SELECT COUNT(*) FROM answers").fetchone()[0] == 0


def test_stale_running_runs_are_recovered(conn) -> None:
    _, project_id = make_project(conn)
    conn.execute("INSERT INTO runs (id, project_id, kind, status, created_at, started_at) VALUES "
                 "('run_old', ?, 'scheduled', 'running', ?, ?)", (project_id, iso(T0 - timedelta(days=1)),
                                                                   iso(T0 - timedelta(days=1))))
    run_all(conn, {"a": FakeEngine("a", [])})
    assert conn.execute("SELECT status FROM runs WHERE id = 'run_old'").fetchone()[0] == "failed"


def test_budget_from_env() -> None:
    budget = worker.Budget.from_env({"EGEO_CLOUD_DAILY_BUDGET_USD": "5", "EGEO_CLOUD_ACCOUNT_MONTHLY_USD": "bad"})
    assert budget.daily_usd == 5.0 and budget.account_monthly_usd == worker.Budget.account_monthly_usd


def test_pacer_spaces_calls_and_env_overrides() -> None:
    from cloud.worker import DEFAULT_PACE_S, Pacer, pacing_from_env

    t = [100.0]
    slept: list = []

    def sleep(s: float) -> None:
        slept.append(round(s, 3))
        t[0] += s

    pacer = Pacer(1.3, sleep=sleep, monotonic=lambda: t[0])
    pacer.wait()
    t[0] += 0.3
    pacer.wait()
    t[0] += 5
    pacer.wait()
    assert slept == [1.0]
    assert pacing_from_env({"EGEO_CLOUD_PACE_PERPLEXITY_S": "2", "EGEO_CLOUD_PACE_GEMINI_S": "x"}) == \
        dict(DEFAULT_PACE_S, perplexity=2.0)


def test_rate_limited_answer_waits_longer_before_its_retry(monkeypatch) -> None:
    from cloud import worker
    from cloud.engines import EngineAnswer

    pauses: list = []
    monkeypatch.setattr(worker.time, "sleep", pauses.append)
    replies = [EngineAnswer("perplexity", "q", "missing", "", (), error="HTTP 429: rate limited"),
               EngineAnswer("perplexity", "q", "ok", "a", ())]

    class Engine:
        def ask(self, text):
            return replies.pop(0)

    out = worker._ask_all(Engine(), [("p1", "q")], 2.0)
    assert pauses == [10.0] and out[0][1].status == "ok"
