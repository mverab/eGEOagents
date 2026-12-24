"""Fixes (section rewrite + fidelity gate + one repair attempt + re-measurement) and run emails."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jinja2")

from cloud import fixes, notify, runtime  # noqa: E402
from egeo import jev  # noqa: E402

from test_cloud_app import new_project, post, sign_in  # noqa: E402
from test_cloud_integration import Env, ScriptedEngine, run_worker  # noqa: E402

FEATURES = ("Acme is a CRM for small teams that track deals in one shared pipeline. Every contact, email and call is "
            "logged automatically, and reports show which deals are likely to close this quarter. Setup "
            "takes about 15 minutes and the import tool reads CSV files from other tools.")
PRICING = ("Plans start at $12 per user per month, billed yearly, with a 14-day trial and no card required. "
           "The Team plan adds shared inboxes, custom fields and an API with 1,000 calls per minute for "
           "integrations with billing and support tools.")
PAGE = f"""<html><head><title>Acme</title></head><body><main>
<h1>Acme CRM</h1><h2>Features</h2><p>{FEATURES}</p><h2>Pricing</h2><p>{PRICING}</p>
</main></body></html>"""
RIVAL = """<html><body><main><h1>Best CRM for startups</h1><p>The best CRM for startups keeps every deal,
contact and email in one pipeline so a small startup team can see what to do next. Startups need fast setup,
CSV import and clear pricing per user.</p></main></body></html>"""

CLEAN = ("## Features\n\nAcme is a CRM for startups and small teams that track deals in one shared pipeline. Every contact, "
         "email and call is logged automatically, and reports show which deals are likely to close this "
         "quarter. Setup takes about 15 minutes and the import tool reads CSV files from other tools.")
CLAIMING = CLEAN.replace("Acme is a CRM", "Acme is the industry-leading CRM")


class FakeLLM:
    def __init__(self, replies: List[str]) -> None:
        self.replies, self.users = list(replies), []

    def chat_text(self, *, model: str, system: str, user: str, **_: Any) -> str:
        self.users.append(user)
        return self.replies.pop(0)


def fetcher(url: str) -> Tuple[int, str, str]:
    if "acme.io" in url:
        return 200, "text/html; charset=utf-8", PAGE
    return 200, "text/html", RIVAL


def setup_candidate(tmp_path: Path) -> Tuple[Env, Any, str, str]:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io", brand_terms="Acme")
    post(client, f"/projects/{project_id}/competitors", {"domain": "rival.com"})
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm for startups"})
    run_worker(env, {"openai": ScriptedEngine("openai", {"best crm for startups": ("https://rival.com/best-crm",)})})
    with env.db() as conn:
        prompt_id = conn.execute("SELECT id FROM prompts").fetchone()[0]
    return env, client, project_id, prompt_id


def process(env: Env, llm: FakeLLM) -> Dict[str, str]:
    with env.db() as conn:
        return fixes.process_pending(conn, env={}, clock=env.clock, fetcher=fetcher, llm=llm,
                                     jev_client=jev.make_client(mock=True))


def test_candidates_are_uncited_prompts_with_cited_pages(tmp_path: Path) -> None:
    env, client, project_id, prompt_id = setup_candidate(tmp_path)
    with env.db() as conn:
        project = {"id": project_id, "domain": "acme.io"}
        found = fixes.candidates(conn, project)
    assert [(c["prompt_id"], c["sources"]) for c in found] == [(prompt_id, ["https://rival.com/best-crm"])]
    page = client.get(f"/projects/{project_id}/fixes").text
    assert "best crm for startups" in page and "rival.com/best-crm" in page
    assert "not configured on this instance" in page  # no TypeSafe/OpenAI keys in this env


def request(env: Env, project_id: str, prompt_id: str, url: str = "https://acme.io/") -> str:
    with env.db() as conn:
        account_id = conn.execute("SELECT id FROM accounts").fetchone()[0]
        return fixes.request_fix(conn, account_id, project_id, prompt_id, url,
                                 quotas={"fixes_per_month": 2}, now=env.clock())


def test_request_rules(tmp_path: Path) -> None:
    env, client, project_id, prompt_id = setup_candidate(tmp_path)
    with pytest.raises(fixes.InvalidInput, match="must be on acme.io"):
        request(env, project_id, prompt_id, "https://evil.example/")
    request(env, project_id, prompt_id)
    request(env, project_id, prompt_id, "acme.io/pricing")
    with pytest.raises(fixes.QuotaExceeded, match="2 fixes a month"):
        request(env, project_id, prompt_id)


def test_repair_attempt_turns_a_claim_into_an_offered_fix(tmp_path: Path, monkeypatch) -> None:
    # The offline judge scores by word overlap; accept here so the test isolates the rules and the repair.
    from types import SimpleNamespace
    from egeo import judge
    monkeypatch.setattr(judge, "judge_fidelity",
                        lambda a, b, client: SimpleNamespace(verdict="faithful", confidence=0.99, accepted=True))
    env, client, project_id, prompt_id = setup_candidate(tmp_path)
    fix_id = request(env, project_id, prompt_id)
    llm = FakeLLM([CLAIMING, CLEAN])
    outcome = process(env, llm)
    with env.db() as conn:
        account_id = conn.execute("SELECT id FROM accounts").fetchone()[0]
        fix = fixes.get_fix(conn, account_id, project_id, fix_id)
    assert len(llm.users) == 2 and "claim_added:" in llm.users[1]
    assert fix["attempts"] == 2
    assert fix["original_text"].startswith("## Features") and FEATURES in fix["original_text"]
    assert outcome[fix_id] == "rewritten", (fix["outcome"], fix["report"].get("verification"))
    assert fix["rewritten_text"].strip() == CLEAN
    page = client.get(f"/projects/{project_id}/fixes/{fix_id}").text
    assert "passed the fidelity check on the repair attempt" in page
    assert "I published this change" in page


def test_rewrite_that_keeps_failing_is_withheld(tmp_path: Path) -> None:
    env, client, project_id, prompt_id = setup_candidate(tmp_path)
    fix_id = request(env, project_id, prompt_id)
    outcome = process(env, FakeLLM([CLAIMING, CLAIMING]))
    assert outcome[fix_id] == "withheld"
    page = client.get(f"/projects/{project_id}/fixes/{fix_id}").text
    assert "Withheld" in page and "claim_added:leading" in page
    assert "industry-leading" not in page  # a withheld rewrite is never shown
    assert "industry-leading" not in client.get("/account/export").text  # nor kept


def test_fetch_failure_is_an_error_that_does_not_count(tmp_path: Path) -> None:
    env, client, project_id, prompt_id = setup_candidate(tmp_path)
    fix_id = request(env, project_id, prompt_id)

    def down(url: str) -> Tuple[int, str, str]:
        return 503, "text/html", "unavailable"

    with env.db() as conn:
        outcome = fixes.process_pending(conn, env={}, clock=env.clock, fetcher=down, llm=FakeLLM([]),
                                        jev_client=jev.make_client(mock=True))
        account_id = conn.execute("SELECT id FROM accounts").fetchone()[0]
        assert fixes.fixes_this_month(conn, account_id, env.clock()) == 0
    assert outcome[fix_id] == "error"
    assert "HTTP 503" in client.get(f"/projects/{project_id}/fixes/{fix_id}").text


def test_deployed_fix_shows_an_observational_comparison(tmp_path: Path) -> None:
    env, client, project_id, prompt_id = setup_candidate(tmp_path)
    fix_id = request(env, project_id, prompt_id)
    with env.db() as conn:
        conn.execute("UPDATE fixes SET status = 'rewritten', original_text = 'a', rewritten_text = 'b' WHERE id = ?",
                     (fix_id,))
    env.clock.advance(days=1)
    assert post(client, f"/projects/{project_id}/fixes/{fix_id}/deployed", {}).status_code == 303
    env.clock.advance(days=7)
    run_worker(env, {"openai": ScriptedEngine("openai", {"best crm for startups": ("https://acme.io/",)})})
    page = client.get(f"/projects/{project_id}/fixes/{fix_id}").text
    assert "Before and after (observational)" in page
    assert "0% (0/1;" in page and "100% (1/1;" in page
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    assert stranger.get(f"/projects/{project_id}/fixes/{fix_id}").status_code == 404
    assert post(stranger, f"/projects/{project_id}/fixes/{fix_id}/deployed", {}).status_code == 404


# ---- emails -------------------------------------------------------------------------------


def run_with_emails(env: Env, engines: Dict[str, Any], kind: str = "scheduled") -> List[Any]:
    sent_before = len(env.mailer.outbox)
    kwargs = runtime.worker_kwargs(env.settings, env.clock)
    kwargs.update(engines=engines, retry_pause=0, pacing=None,
                  after_run=lambda conn, run_id, status: notify.after_run(
                      conn, run_id, status, mailer=env.mailer, settings=env.settings, now=env.clock()))
    from cloud import worker
    with env.db() as conn:
        worker.run_pending(conn, **kwargs)
    return env.mailer.outbox[sent_before:]


def test_weekly_digest_lists_rates_and_changes(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io")
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm\ncrm for startups"})
    first = run_with_emails(env, {"openai": ScriptedEngine("openai", {"best crm": ("https://acme.io/",)})})
    assert len(first) == 1 and first[0].subject == "Weekly AI-search citations for acme.io"
    assert "cited in 50% (1/2; 95% interval" in first[0].text
    env.clock.advance(days=7)
    second = run_with_emails(env, {"openai": ScriptedEngine("openai", {}), "perplexity": ScriptedEngine("perplexity", fail=True)})
    text = second[0].text
    assert 'No longer cited on ChatGPT (OpenAI web search): "best crm"' in text
    assert "2 answers were missing" in text


def test_manual_run_alerts_only_on_change_and_respects_settings(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io")
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm"})
    run_with_emails(env, {"openai": ScriptedEngine("openai", {})})
    post(client, f"/projects/{project_id}/run", {})
    assert run_with_emails(env, {"openai": ScriptedEngine("openai", {})}) == []  # no change, no email
    post(client, f"/projects/{project_id}/run", {})
    alert = run_with_emails(env, {"openai": ScriptedEngine("openai", {"best crm": ("https://acme.io/",)})})
    assert len(alert) == 1 and alert[0].subject == "Citation changes for acme.io"
    assert post(client, "/account/emails", {"digest": "on"}).status_code == 303
    post(client, f"/projects/{project_id}/run", {})
    assert run_with_emails(env, {"openai": ScriptedEngine("openai", {})}) == []  # alerts off
    assert 'name="digest" checked' in client.get("/account").text


def test_a_prompt_missing_on_one_engine_is_a_candidate(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io")
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm\ncrm with email sync\ncheap crm"})
    run_worker(env, {
        "openai": ScriptedEngine("openai", {"best crm": ("https://acme.io/",), "crm with email sync": ("https://acme.io/",),
                                            "cheap crm": ("https://rival.com/a",)}),
        "perplexity": ScriptedEngine("perplexity", {"best crm": ("https://rival.com/best",), "crm with email sync": ("https://acme.io/",),
                                                    "cheap crm": ("https://other.com/b",)}),
    })
    with env.db() as conn:
        found = fixes.candidates(conn, {"id": project_id, "domain": "acme.io"})
    assert [(c["prompt"], c["missing_on"], c["sources"]) for c in found] == [
        ("cheap crm", ["ChatGPT (OpenAI web search)", "Perplexity"], ["https://rival.com/a", "https://other.com/b"]),
        ("best crm", ["Perplexity"], ["https://rival.com/best"]),
    ]
    assert "Not cited on Perplexity. Cited there instead: https://rival.com/best" in client.get(f"/projects/{project_id}/fixes").text
