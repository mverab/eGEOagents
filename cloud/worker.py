"""Tracking worker: weekly runs, manual runs, usage caps.

One run asks every prompt of a project on every enabled engine. Engines run in
parallel threads (one per engine, prompts in order); results are written by the
calling thread in one transaction per run.

Caps (spec "Usage Caps"): before a run starts, its estimated cost must fit both the
account's monthly engine budget and the service-wide daily budget. A run that does not
fit is stored as ``skipped`` with the reason, so the dashboard can show it.
"""
from __future__ import annotations

import json
import logging
import signal
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .clock import Clock, iso, utcnow
from .db import connect, migrate, tx
from .projects import NotFound, QuotaExceeded
from .security import new_id

log = logging.getLogger("egeo.cloud.worker")

RUN_INTERVAL = timedelta(days=7)
SKIP_DAILY_BUDGET = "daily budget"
SKIP_MONTHLY_QUOTA = "monthly quota"
SKIP_NOT_SUBSCRIBED = "no active subscription"
SKIP_NO_PROMPTS = "no prompts"
SKIP_NO_ENGINES = "no engines configured"


@dataclass(frozen=True)
class Budget:
    daily_usd: float = 20.0               # whole service, per UTC day
    account_monthly_usd: float = 15.0     # per account, per calendar month (UTC)
    estimate_per_call_usd: float = 0.02   # used to decide whether a run fits

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Budget":
        def num(name: str, default: float) -> float:
            try:
                return float(env.get(name, default))
            except (TypeError, ValueError):
                return default

        return cls(
            daily_usd=num("EGEO_CLOUD_DAILY_BUDGET_USD", cls.daily_usd),
            account_monthly_usd=num("EGEO_CLOUD_ACCOUNT_MONTHLY_USD", cls.account_monthly_usd),
            estimate_per_call_usd=num("EGEO_CLOUD_ESTIMATE_PER_CALL_USD", cls.estimate_per_call_usd),
        )


# Seconds between two calls to the same engine (spec "Scheduled Tracking Across Engines", task 3.4: per-provider rate
# limits). Perplexity's lowest tier allows 50 requests a minute. EGEO_CLOUD_PACE_<ENGINE>_S overrides.
DEFAULT_PACE_S: Dict[str, float] = {"openai": 0.5, "perplexity": 1.3, "gemini": 0.5, "ai_overview": 0.5}
RATE_LIMITED_PAUSE_FACTOR = 5  # a 429 waits this many retry pauses before the one retry


def pacing_from_env(env: Mapping[str, str]) -> Dict[str, float]:
    out = dict(DEFAULT_PACE_S)
    for name in list(out):
        raw = env.get(f"EGEO_CLOUD_PACE_{name.upper()}_S")
        if raw is None:
            continue
        try:
            out[name] = max(float(raw), 0.0)
        except ValueError:
            log.warning("ignoring EGEO_CLOUD_PACE_%s_S=%r: not a number", name.upper(), raw)
    return out


class Pacer:
    """Keeps at least ``interval`` seconds between calls; one per engine, shared by runs."""

    def __init__(self, interval: float, *, sleep: Callable[[float], None] = time.sleep,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self.interval, self._sleep, self._now = interval, sleep, monotonic
        self._last: Optional[float] = None
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            if self._last is not None and self.interval > 0:
                delay = self._last + self.interval - self._now()
                if delay > 0:
                    self._sleep(delay)
            self._last = self._now()


_PACERS: Dict[str, Pacer] = {}


def pacer_for(engine: str, pacing: Mapping[str, float]) -> Pacer:
    interval = float(pacing.get(engine, 0.0))
    pacer = _PACERS.get(engine)
    if pacer is None or pacer.interval != interval:
        pacer = _PACERS[engine] = Pacer(interval)
    return pacer


def _day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _month_start(now: datetime) -> datetime:
    return _day_start(now).replace(day=1)


def spent_today(conn: sqlite3.Connection, now: datetime) -> float:
    row = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM usage WHERE created_at >= ?", (iso(_day_start(now)),))
    return float(row.fetchone()[0])


def spent_this_month(conn: sqlite3.Connection, account_id: str, now: datetime) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(cost_usd), 0) FROM usage WHERE account_id = ? AND created_at >= ?",
        (account_id, iso(_month_start(now))),
    )
    return float(row.fetchone()[0])


def manual_runs_this_month(conn: sqlite3.Connection, account_id: str, now: datetime) -> int:
    row = conn.execute(
        """SELECT COUNT(*) FROM runs r JOIN projects p ON p.id = r.project_id
           WHERE p.account_id = ? AND r.kind = 'manual' AND r.created_at >= ?""",
        (account_id, iso(_month_start(now))),
    )
    return int(row.fetchone()[0])


# ---- queueing ---------------------------------------------------------------------------


def _insert_run(conn: sqlite3.Connection, project_id: str, kind: str, now: datetime) -> str:
    run_id = new_id("run")
    conn.execute(
        "INSERT INTO runs (id, project_id, kind, status, created_at) VALUES (?, ?, ?, 'queued', ?)",
        (run_id, project_id, kind, iso(now)),
    )
    return run_id


def enqueue_due(conn: sqlite3.Connection, now: datetime) -> List[str]:
    """Queue a scheduled run for every project with prompts whose last scheduled run is a
    week old (or that never ran) and that has nothing queued or running."""
    with tx(conn, immediate=True):
        rows = conn.execute(
            """SELECT p.id FROM projects p
               WHERE EXISTS (SELECT 1 FROM prompts q WHERE q.project_id = p.id)
                 AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.project_id = p.id AND r.status IN ('queued', 'running'))
                 AND COALESCE((SELECT MAX(r.created_at) FROM runs r
                               WHERE r.project_id = p.id AND r.kind = 'scheduled'), '') <= ?
               ORDER BY p.created_at""",
            (iso(now - RUN_INTERVAL),),
        ).fetchall()
        return [_insert_run(conn, r["id"], "scheduled", now) for r in rows]


def enqueue_manual(
    conn: sqlite3.Connection, account_id: str, project_id: str, *, quotas: Mapping[str, int], now: datetime
) -> str:
    """Queue a run now. Refused when one is already queued or running, or at the monthly cap."""
    with tx(conn, immediate=True):
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ? AND account_id = ?", (project_id, account_id)
        ).fetchone()
        if project is None:
            raise NotFound(project_id)
        busy = conn.execute(
            "SELECT 1 FROM runs WHERE project_id = ? AND status IN ('queued', 'running')", (project_id,)
        ).fetchone()
        if busy:
            raise QuotaExceeded("busy", 0, "A run for this project is already queued.")
        limit = int(quotas.get("manual_runs_per_month", 0))
        if manual_runs_this_month(conn, account_id, now) >= limit:
            raise QuotaExceeded("manual_runs", limit, f"Your plan allows {limit} manual runs a month.")
        return _insert_run(conn, project_id, "manual", now)


# ---- execution ----------------------------------------------------------------------------

Analyzer = Callable[[Any, str, Sequence[str], Sequence[str]], Any]
DomainRows = Callable[[Any], Iterable[Tuple[str, bool, bool, Optional[int], bool]]]


def _skip(conn: sqlite3.Connection, run_id: str, reason: str, now: datetime) -> str:
    conn.execute(
        "UPDATE runs SET status = 'skipped', skip_reason = ?, finished_at = ? WHERE id = ?",
        (reason, iso(now), run_id),
    )
    return "skipped"


def _ask_all(engine: Any, prompts: Sequence[Tuple[str, str]], retry_pause: float,
             pacer: Optional[Pacer] = None) -> List[Tuple[str, Any]]:
    """Ask one engine every prompt, in order, paced; retry a missing answer once (after a
    longer pause when the engine said it was rate limited)."""
    results: List[Tuple[str, Any]] = []
    for prompt_id, text in prompts:
        if pacer is not None:
            pacer.wait()
        answer = engine.ask(text)
        if getattr(answer, "status", "missing") != "ok":
            pause = retry_pause
            if "429" in str(getattr(answer, "error", "") or ""):
                pause *= RATE_LIMITED_PAUSE_FACTOR
            if pause:
                time.sleep(pause)
            if pacer is not None:
                pacer.wait()
            answer = engine.ask(text)
        results.append((prompt_id, answer))
    return results


def execute_run(
    conn: sqlite3.Connection,
    run_id: str,
    *,
    engines: Mapping[str, Any],
    budget: Budget,
    clock: Clock = utcnow,
    tracking_allowed: Callable[[sqlite3.Connection, str], bool] = lambda conn, account_id: True,
    analyze: Optional[Analyzer] = None,
    domain_rows: Optional[DomainRows] = None,
    retry_pause: float = 2.0,
    pacing: Optional[Mapping[str, float]] = None,
) -> str:
    """Run one queued run. Returns its final status: done, skipped or failed."""
    now = clock()
    with tx(conn, immediate=True):
        run = conn.execute(
            """SELECT r.*, p.account_id, p.domain, p.brand_terms FROM runs r JOIN projects p ON p.id = r.project_id
               WHERE r.id = ? AND r.status = 'queued'""",
            (run_id,),
        ).fetchone()
        if run is None:
            return "gone"
        account_id = run["account_id"]
        prompts = [(r["id"], r["text"]) for r in conn.execute(
            "SELECT id, text FROM prompts WHERE project_id = ? ORDER BY created_at, rowid", (run["project_id"],))]
        competitors = [r["domain"] for r in conn.execute(
            "SELECT domain FROM competitors WHERE project_id = ? ORDER BY domain", (run["project_id"],))]
        if not tracking_allowed(conn, account_id):
            return _skip(conn, run_id, SKIP_NOT_SUBSCRIBED, now)
        if not prompts:
            return _skip(conn, run_id, SKIP_NO_PROMPTS, now)
        if not engines:
            return _skip(conn, run_id, SKIP_NO_ENGINES, now)
        estimate = len(prompts) * len(engines) * budget.estimate_per_call_usd
        if spent_this_month(conn, account_id, now) + estimate > budget.account_monthly_usd:
            return _skip(conn, run_id, SKIP_MONTHLY_QUOTA, now)
        if spent_today(conn, now) + estimate > budget.daily_usd:
            return _skip(conn, run_id, SKIP_DAILY_BUDGET, now)
        conn.execute("UPDATE runs SET status = 'running', started_at = ? WHERE id = ?", (iso(now), run_id))

    try:
        with ThreadPoolExecutor(max_workers=len(engines)) as pool:
            futures = {name: pool.submit(_ask_all, engine, prompts, retry_pause,
                                         pacer_for(name, pacing) if pacing else None)
                       for name, engine in engines.items()}
            results = {name: future.result() for name, future in futures.items()}
    except Exception:  # noqa: BLE001 - an adapter bug must not leave the run 'running'
        log.exception("run %s failed", run_id)
        conn.execute("UPDATE runs SET status = 'failed', finished_at = ? WHERE id = ?", (iso(clock()), run_id))
        return "failed"

    brand_terms = json.loads(run["brand_terms"] or "[]")
    finished = clock()
    with tx(conn, immediate=True):
        for engine_name, answers in results.items():
            for prompt_id, answer in answers:
                answer_id = new_id("ans")
                conn.execute(
                    """INSERT INTO answers (id, run_id, prompt_id, engine, status, text, cited_urls, error, cost_usd, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (answer_id, run_id, prompt_id, engine_name, answer.status, answer.text or "",
                     json.dumps(list(answer.cited_urls)), answer.error, float(answer.cost_usd or 0), iso(finished)),
                )
                conn.execute(
                    "INSERT INTO usage (account_id, kind, engine, cost_usd, created_at) VALUES (?, 'engine', ?, ?, ?)",
                    (account_id, engine_name, float(answer.cost_usd or 0), iso(finished)),
                )
                if answer.status == "ok" and analyze is not None and domain_rows is not None:
                    analysis = analyze(answer, run["domain"], competitors, brand_terms)
                    for domain, is_project, cited, position, mentioned in domain_rows(analysis):
                        conn.execute(
                            """INSERT INTO answer_domains (answer_id, domain, is_project, cited, first_position, mentioned)
                               VALUES (?, ?, ?, ?, ?, ?)""",
                            (answer_id, domain, int(is_project), int(cited), position, int(mentioned)),
                        )
        conn.execute("UPDATE runs SET status = 'done', finished_at = ? WHERE id = ?", (iso(finished), run_id))
    return "done"


def recover_stale(conn: sqlite3.Connection, now: datetime, older_than: timedelta = timedelta(hours=6)) -> int:
    """Runs left 'running' by a crashed worker become 'failed' so the project can run again."""
    cur = conn.execute(
        "UPDATE runs SET status = 'failed', finished_at = ? WHERE status = 'running' AND started_at < ?",
        (iso(now), iso(now - older_than)),
    )
    return cur.rowcount


def run_pending(
    conn: sqlite3.Connection,
    *,
    after_run: Optional[Callable[[sqlite3.Connection, str, str], Any]] = None,
    process_fixes: Optional[Callable[[sqlite3.Connection], Any]] = None,
    **kwargs: Any,
) -> Dict[str, str]:
    """Queue due runs, execute every queued run in order, then queued fixes.

    ``after_run(conn, run_id, status)`` runs after each run (emails); ``process_fixes(conn)``
    handles queued fixes. Both are optional so tests can run the tracking part alone.
    """
    clock: Clock = kwargs.get("clock", utcnow)
    recover_stale(conn, clock())
    enqueue_due(conn, clock())
    outcomes: Dict[str, str] = {}
    for row in conn.execute("SELECT id FROM runs WHERE status = 'queued' ORDER BY created_at, rowid").fetchall():
        status = execute_run(conn, row["id"], **kwargs)
        outcomes[row["id"]] = status
        if after_run is not None:
            try:
                after_run(conn, row["id"], status)
            except Exception:  # noqa: BLE001 - a notification bug must not stop tracking
                log.exception("after_run failed for %s", row["id"])
    if process_fixes is not None:
        try:
            process_fixes(conn)
        except Exception:  # noqa: BLE001
            log.exception("fix processing failed")
    return outcomes


def serve(db_path: str, interval_seconds: float = 60.0, **kwargs: Any) -> None:
    """Loop until SIGTERM or SIGINT."""
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    boot = connect(db_path)
    try:
        migrate(boot)  # the worker may start before the web app; migrations are safe to race
    finally:
        boot.close()
    log.info("worker started")
    while not stop.is_set():
        conn = connect(db_path)
        try:
            outcomes = run_pending(conn, **kwargs)
            if outcomes:
                log.info("runs: %s", outcomes)
        except Exception:  # noqa: BLE001 - keep the loop alive; the error is logged
            log.exception("worker pass failed")
        finally:
            conn.close()
        stop.wait(interval_seconds)
    log.info("worker stopped")
