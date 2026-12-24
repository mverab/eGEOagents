"""Hosted app API tokens and REST API (/api/v1): hashed tokens, bearer auth, account
scoping, every endpoint and the manual-run status codes. Fake clock and fake engines."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
import json
import re
from pathlib import Path
from typing import Any, Dict

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("jinja2")
from fastapi.testclient import TestClient  # noqa: E402

from cloud import tokens  # noqa: E402
from cloud.clock import iso  # noqa: E402
from cloud.metrics import wilson_interval  # noqa: E402
from cloud.projects import QuotaExceeded  # noqa: E402

from test_cloud_app import T0, new_project, post, sign_in  # noqa: E402
from test_cloud_app import Env as QuotaEnv  # noqa: E402
from test_cloud_integration import Env, ScriptedEngine, run_worker, subscribe, tracked_project  # noqa: E402


def account_id_of(env: Any, email: str = "owner@example.com") -> str:
    with env.db() as conn:
        return conn.execute("SELECT id FROM accounts WHERE email = ?", (email,)).fetchone()[0]


def token_for(env: Any, email: str = "owner@example.com", name: str = "test") -> str:
    with env.db() as conn:
        return tokens.create_token(conn, account_id_of(env, email), name, env.clock())["token"]


def bearer(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@dataclass
class Seeded:
    env: Env
    client: TestClient
    project_id: str
    prompt_id: str
    token: str

    def get(self, path: str, token: str = "", **kwargs: Any):
        return self.env.client().get(path, headers=bearer(token or self.token), **kwargs)

    def post(self, path: str, token: str = ""):
        return self.env.client().post(path, headers=bearer(token or self.token))


def seed(tmp_path: Path, billing_on: bool = False) -> Seeded:
    """acme.io with rival.com and two prompts; one finished run where OpenAI cites rival.com
    then acme.io for "best crm" and nothing for "crm for startups", and Perplexity fails."""
    env = Env(tmp_path, billing_on=billing_on)
    client = env.client()
    sign_in(env, client)
    if billing_on:
        subscribe(env, client)
    project_id = tracked_project(env, client)
    engines = {
        "openai": ScriptedEngine("openai", {"best crm": ("https://rival.com/x", "https://acme.io/crm")}),
        "perplexity": ScriptedEngine("perplexity", fail=True),
    }
    assert set(run_worker(env, engines).values()) == {"done"}
    with env.db() as conn:
        prompt_id = conn.execute("SELECT id FROM prompts WHERE text = 'best crm'").fetchone()[0]
    return Seeded(env, client, project_id, prompt_id, token_for(env))


@pytest.fixture
def seeded(tmp_path: Path) -> Seeded:
    return seed(tmp_path)


def interval(k: int, n: int):
    return list(wilson_interval(k, n))


# ---- tokens ---------------------------------------------------------------------------------


def test_tokens_are_created_once_stored_hashed_listed_and_revoked(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    sign_in(env, env.client())
    account_id = account_id_of(env)
    with env.db() as conn:
        created = tokens.create_token(conn, account_id, "  CI   pipeline ", env.clock())
        raw = created["token"]
        assert raw.startswith("egeo_") and len(raw) > 40
        assert created["name"] == "CI pipeline" and created["created_at"] == iso(T0)
        row = conn.execute("SELECT * FROM api_tokens WHERE id = ?", (created["id"],)).fetchone()
        assert row["token_hash"] == hashlib.sha256(raw.encode()).hexdigest()
        assert raw not in [str(v) for v in tuple(row)]  # only the hash is stored

        listed = tokens.list_tokens(conn, account_id)
        assert listed == [{"id": created["id"], "name": "CI pipeline", "created_at": iso(T0),
                           "last_used_at": None, "revoked_at": None, "active": True}]
        assert tokens.create_token(conn, account_id, "", env.clock())["name"] == tokens.DEFAULT_NAME

        assert tokens.account_for_token(conn, raw, env.clock())["id"] == account_id
        env.clock.advance(minutes=5)
        assert tokens.revoke_token(conn, account_id, created["id"], env.clock()) is True
        assert tokens.revoke_token(conn, account_id, created["id"], env.clock()) is False
        assert tokens.account_for_token(conn, raw, env.clock()) is None
        revoked = [t for t in tokens.list_tokens(conn, account_id) if t["id"] == created["id"]][0]
        assert revoked["active"] is False and revoked["revoked_at"] == iso(T0 + timedelta(minutes=5))
        assert all("token_hash" not in t and "token" not in t for t in tokens.list_tokens(conn, account_id))


def test_tokens_belong_to_one_account(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    sign_in(env, env.client())
    sign_in(env, env.client(), "stranger@example.com")
    owner, stranger = account_id_of(env), account_id_of(env, "stranger@example.com")
    with env.db() as conn:
        created = tokens.create_token(conn, owner, "mine", env.clock())
        assert tokens.list_tokens(conn, stranger) == []
        assert tokens.revoke_token(conn, stranger, created["id"], env.clock()) is False
        assert tokens.account_for_token(conn, created["token"], env.clock())["id"] == owner


def test_unknown_or_malformed_tokens_do_not_authenticate(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    sign_in(env, env.client())
    raw = token_for(env)
    with env.db() as conn:
        for value in (None, "", "egeo_unknown", raw[len("egeo_"):], raw + "x", "egeo_" + "a" * 500):
            assert tokens.account_for_token(conn, value, env.clock()) is None


def test_at_most_ten_active_tokens(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    sign_in(env, env.client())
    account_id = account_id_of(env)
    with env.db() as conn:
        made = [tokens.create_token(conn, account_id, f"t{i}", env.clock()) for i in range(tokens.MAX_ACTIVE_TOKENS)]
        with pytest.raises(QuotaExceeded) as exc:
            tokens.create_token(conn, account_id, "one too many", env.clock())
        assert exc.value.what == "api_tokens" and "Revoke one" in exc.value.message
        assert tokens.revoke_token(conn, account_id, made[0]["id"], env.clock())
        assert tokens.create_token(conn, account_id, "replacement", env.clock())["token"]
        assert tokens.active_token_count(conn, account_id) == tokens.MAX_ACTIVE_TOKENS
        assert len(tokens.list_tokens(conn, account_id)) == tokens.MAX_ACTIVE_TOKENS + 1


def test_last_used_is_recorded_at_most_once_a_minute(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    sign_in(env, env.client())
    raw = token_for(env)

    def last_used() -> str:
        with env.db() as conn:
            return conn.execute("SELECT last_used_at FROM api_tokens").fetchone()[0]

    assert last_used() is None
    assert env.client().get("/api/v1/projects", headers=bearer(raw)).status_code == 200
    assert last_used() == iso(T0)
    env.clock.advance(seconds=59)
    env.client().get("/api/v1/projects", headers=bearer(raw))
    assert last_used() == iso(T0)
    env.clock.advance(seconds=1)
    env.client().get("/api/v1/projects", headers=bearer(raw))
    assert last_used() == iso(T0 + timedelta(seconds=60))


# ---- authentication -------------------------------------------------------------------------


def test_missing_invalid_and_revoked_tokens_get_401(seeded: Seeded) -> None:
    client = seeded.env.client()
    path = f"/api/v1/projects/{seeded.project_id}"
    missing = client.get(path)
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"].startswith("Bearer")
    assert missing.json()["error"]["code"] == "unauthorized"
    for header in ("Basic dXNlcjpwYXNz", "Bearer", "Bearer a b", seeded.token):
        response = client.get(path, headers={"Authorization": header})
        assert response.status_code == 401 and response.headers["www-authenticate"].startswith("Bearer")
    invalid = client.get(path, headers=bearer("egeo_not-a-real-token"))
    assert invalid.status_code == 401 and 'error="invalid_token"' in invalid.headers["www-authenticate"]
    assert invalid.json() == {"error": {"code": "invalid_token", "message": "The API token is invalid or was revoked."}}
    assert "acme.io" not in invalid.text

    assert client.get(path, headers={"Authorization": f"bearer {seeded.token}"}).status_code == 200
    with seeded.env.db() as conn:
        token_id = conn.execute("SELECT id FROM api_tokens").fetchone()[0]
        tokens.revoke_token(conn, account_id_of(seeded.env), token_id, seeded.env.clock())
    assert client.get(path, headers=bearer(seeded.token)).status_code == 401
    assert client.post(f"{path}/runs", headers=bearer(seeded.token)).status_code == 401


def test_the_session_cookie_is_never_accepted(seeded: Seeded) -> None:
    signed_in = seeded.client  # has a valid session cookie
    assert signed_in.get(f"/projects/{seeded.project_id}").status_code == 200
    for path in ("/api/v1/projects", f"/api/v1/projects/{seeded.project_id}"):
        response = signed_in.get(path)
        assert response.status_code == 401 and "acme.io" not in response.text
    assert signed_in.post(f"/api/v1/projects/{seeded.project_id}/runs").status_code == 401
    with seeded.env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs WHERE kind = 'manual'").fetchone()[0] == 0


def test_another_accounts_project_is_404_with_no_data(seeded: Seeded) -> None:
    env = seeded.env
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    new_project(stranger, "other.io")
    token = token_for(env, "stranger@example.com")
    listed = seeded.get("/api/v1/projects", token).json()["projects"]
    assert [p["domain"] for p in listed] == ["other.io"]

    base = f"/api/v1/projects/{seeded.project_id}"
    for response in (
        seeded.get(base, token),
        seeded.get(f"{base}/visibility", token),
        seeded.get(f"{base}/prompts/{seeded.prompt_id}/answers", token),
        seeded.get(f"{base}/runs", token),
        seeded.post(f"{base}/runs", token),
    ):
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found", "message": "Project not found."}}
        for secret in ("acme.io", "rival.com", "best crm", seeded.project_id, seeded.prompt_id):
            assert secret not in response.text
    # The same answer as for a project that does not exist at all.
    assert seeded.get("/api/v1/projects/prj_missing", token).json() == seeded.get(base, token).json()
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs WHERE kind = 'manual'").fetchone()[0] == 0
    # The stranger's own project id cannot reach the owner's prompts either.
    other_id = listed[0]["id"]
    assert seeded.get(f"/api/v1/projects/{other_id}/prompts/{seeded.prompt_id}/answers", token).status_code == 404


# ---- endpoints ------------------------------------------------------------------------------


def test_list_and_get_projects(seeded: Seeded) -> None:
    response = seeded.get("/api/v1/projects")
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/json")
    assert response.headers["cache-control"] == "no-store"
    projects = response.json()["projects"]
    assert projects == [{
        "id": seeded.project_id, "name": "acme.io", "domain": "acme.io", "brand_terms": ["Acme"],
        "created_at": iso(T0), "prompt_count": 2, "competitor_count": 1,
    }]
    project = seeded.get(f"/api/v1/projects/{seeded.project_id}").json()
    assert set(project) == {"id", "name", "domain", "brand_terms", "created_at", "competitors", "prompts"}
    assert [c["domain"] for c in project["competitors"]] == ["rival.com"]
    assert [p["text"] for p in project["prompts"]] == ["best crm", "crm for startups"]
    assert seeded.prompt_id in [p["id"] for p in project["prompts"]]
    assert "account_id" not in response.text


def test_visibility_reports_rates_with_n_interval_and_missing(seeded: Seeded) -> None:
    data = seeded.get(f"/api/v1/projects/{seeded.project_id}/visibility").json()
    assert data["source"] == "api" and data["domain"] == "acme.io"
    assert data["window"] == {"days": 28, "since": iso(T0 - timedelta(days=28)), "until": iso(T0)}
    overall = data["overall"]
    assert (overall["answers"], overall["n"], overall["missing"]) == (4, 2, 2)
    assert overall["citation_rate"] == {"k": 1, "n": 2, "value": 0.5, "interval": interval(1, 2), "missing": 2}
    assert overall["visibility_rate"] == {"k": 2, "n": 2, "value": 1.0, "interval": interval(2, 2), "missing": 2}
    assert overall["share_of_voice"] == {"k": 1, "n": 2, "value": 0.5, "interval": interval(1, 2), "missing": 2}
    assert overall["mean_position"] == {"n": 1, "value": 2.0, "answers": 2, "missing": 2}

    engines = {e["engine"]: e for e in data["engines"]}
    assert list(engines) == ["openai", "perplexity"]
    assert engines["openai"]["label"] == "ChatGPT (OpenAI web search)"
    assert engines["openai"]["citation_rate"]["k"] == 1 and engines["openai"]["missing"] == 0
    # Failed calls are missing, not "not cited": no data, not 0%.
    assert engines["perplexity"]["citation_rate"] == {"k": 0, "n": 0, "value": None, "interval": [0.0, 1.0],
                                                      "missing": 2}
    assert engines["perplexity"]["mean_position"]["value"] is None
    assert data["competitors"] == [{
        "domain": "rival.com",
        "citation_rate": {"k": 1, "n": 2, "value": 0.5, "interval": interval(1, 2), "missing": 2},
        "share_of_voice": {"k": 1, "n": 2, "value": 0.5, "interval": interval(1, 2), "missing": 2},
    }]


def test_visibility_window_and_days_validation(seeded: Seeded) -> None:
    path = f"/api/v1/projects/{seeded.project_id}/visibility"
    seeded.env.clock.advance(days=30)
    empty = seeded.get(path).json()
    assert empty["overall"]["answers"] == 0 and empty["overall"]["citation_rate"]["value"] is None
    assert empty["engines"] == []
    assert seeded.get(path, params={"days": 31}).json()["overall"]["answers"] == 4
    assert seeded.get(path, params={"days": 365}).json()["window"]["days"] == 365
    assert seeded.get(path, params={"days": 1}).status_code == 200
    for bad in ("0", "366", "-1", "abc", "2.5"):
        response = seeded.get(path, params={"days": bad})
        assert response.status_code == 400, bad
        assert response.json()["error"]["code"] == "invalid_parameter" and "days" in response.json()["error"]["message"]


def test_prompt_answers_from_the_latest_finished_run(seeded: Seeded) -> None:
    path = f"/api/v1/projects/{seeded.project_id}/prompts/{seeded.prompt_id}/answers"
    data = seeded.get(path).json()
    assert data["prompt"]["text"] == "best crm" and data["source"] == "api"
    with seeded.env.db() as conn:
        run_id = conn.execute("SELECT id FROM runs WHERE status = 'done'").fetchone()[0]
    assert data["run"]["id"] == run_id and data["run"]["finished_at"] == iso(T0)
    answers = {a["engine"]: a for a in data["answers"]}
    assert set(answers) == {"openai", "perplexity"}
    openai = answers["openai"]
    assert openai["status"] == "ok" and openai["error"] is None
    assert openai["cited_urls"] == ["https://rival.com/x", "https://acme.io/crm"]
    assert openai["text"].startswith("Answer about best crm.")
    assert openai["domains"] == [
        {"domain": "acme.io", "is_project": True, "cited": True, "position": 2, "mentioned": True},
        {"domain": "rival.com", "is_project": False, "cited": True, "position": 1, "mentioned": False},
    ]
    assert answers["perplexity"] == {"engine": "perplexity", "label": "Perplexity", "status": "missing",
                                     "error": "HTTP 503", "cited_urls": [], "domains": [], "text": ""}

    # A newer run replaces the answers.
    seeded.env.clock.advance(days=7)
    run_worker(seeded.env, {"gemini": ScriptedEngine("gemini", {"best crm": ("https://acme.io/new",)})})
    newer = seeded.get(path).json()
    assert [a["engine"] for a in newer["answers"]] == ["gemini"] and newer["run"]["id"] != run_id

    assert seeded.get(f"/api/v1/projects/{seeded.project_id}/prompts/prm_missing/answers").status_code == 404


def test_prompt_without_runs_has_no_answers(seeded: Seeded) -> None:
    post(seeded.client, f"/projects/{seeded.project_id}/prompts", {"prompts": "brand new prompt"})
    with seeded.env.db() as conn:
        prompt_id = conn.execute("SELECT id FROM prompts WHERE text = 'brand new prompt'").fetchone()[0]
    data = seeded.get(f"/api/v1/projects/{seeded.project_id}/prompts/{prompt_id}/answers").json()
    assert data["run"] is None and data["answers"] == []


def test_runs_list_status_skip_reason_and_limit(seeded: Seeded) -> None:
    path = f"/api/v1/projects/{seeded.project_id}/runs"
    seeded.env.clock.advance(hours=1)
    assert seeded.post(path).status_code == 202
    run_worker(seeded.env, {})  # no engines: the manual run is skipped with a reason
    runs = seeded.get(path).json()["runs"]
    assert [(r["kind"], r["status"], r["skip_reason"]) for r in runs] == [
        ("manual", "skipped", "no engines configured"),
        ("scheduled", "done", None),
    ]
    assert (runs[1]["answers"], runs[1]["missing"]) == (4, 2)
    assert set(runs[0]) == {"id", "kind", "status", "skip_reason", "created_at", "started_at", "finished_at",
                            "answers", "missing"}
    assert [r["kind"] for r in seeded.get(path, params={"limit": 1}).json()["runs"]] == ["manual"]
    for bad in ("0", "101", "x"):
        assert seeded.get(path, params={"limit": bad}).status_code == 400, bad


def test_manual_run_queue_and_conflict_and_monthly_cap(tmp_path: Path) -> None:
    quotas = {"projects": 3, "prompts": 50, "competitors_per_project": 5, "manual_runs_per_month": 1}
    env = QuotaEnv(tmp_path, quotas=quotas)
    client = env.client()
    sign_in(env, client)
    project_id = tracked_project(env, client)
    token = token_for(env)
    path = f"/api/v1/projects/{project_id}/runs"
    api = env.client()

    queued = api.post(path, headers=bearer(token))
    assert queued.status_code == 202
    body = queued.json()
    assert body["run"]["status"] == "queued" and body["run"]["kind"] == "manual"
    assert body["run"]["project_id"] == project_id and body["manual_runs_left"] == 0
    with env.db() as conn:
        assert conn.execute("SELECT status FROM runs WHERE id = ?", (body["run"]["id"],)).fetchone()[0] == "queued"

    busy = api.post(path, headers=bearer(token))
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "run_in_progress"
    run_worker(env, {"openai": ScriptedEngine("openai")})
    capped = api.post(path, headers=bearer(token))
    assert capped.status_code == 429 and capped.json()["error"]["code"] == "manual_run_limit"
    assert "1 manual runs a month" in capped.json()["error"]["message"]
    assert api.post("/api/v1/projects/prj_missing/runs", headers=bearer(token)).status_code == 404


def test_manual_run_needs_an_active_plan(tmp_path: Path) -> None:
    seeded = seed(tmp_path, billing_on=True)
    path = f"/api/v1/projects/{seeded.project_id}/runs"
    with seeded.env.db() as conn:
        conn.execute("UPDATE subscriptions SET status = 'canceled'")
    refused = seeded.post(path)
    assert refused.status_code == 402
    assert refused.json() == {"error": {"code": "plan_required", "message": "Runs need an active plan."}}
    # History stays readable without a plan.
    assert seeded.get(f"/api/v1/projects/{seeded.project_id}/visibility").status_code == 200
    with seeded.env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs WHERE kind = 'manual'").fetchone()[0] == 0
        conn.execute("UPDATE subscriptions SET status = 'active'")
    assert seeded.post(path).status_code == 202


def test_api_routes_do_not_need_csrf_and_errors_are_json(seeded: Seeded) -> None:
    # A POST with no CSRF cookie or form field: token auth only.
    response = seeded.env.client().post(f"/api/v1/projects/{seeded.project_id}/runs", headers=bearer(seeded.token))
    assert response.status_code == 202
    error = seeded.get("/api/v1/projects/prj_missing")
    assert error.headers["content-type"].startswith("application/json")
    assert set(error.json()["error"]) == {"code", "message"}


def test_tokens_go_with_the_account(seeded: Seeded) -> None:
    assert post(seeded.client, "/account/delete", {"confirm_email": "owner@example.com"}).status_code == 200
    assert seeded.get("/api/v1/projects").status_code == 401
    with seeded.env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM api_tokens").fetchone()[0] == 0


def test_account_export_lists_tokens_without_hashes(seeded: Seeded) -> None:
    exported = seeded.client.get("/account/export").json()
    assert [t["name"] for t in exported["api_tokens"]] == ["test"]
    assert seeded.token not in str(exported) and "token_hash" not in str(exported)


# ---- fixes ------------------------------------------------------------------------------------


def with_fixes(seeded: Seeded) -> Seeded:
    """Same database, an app whose environment enables fixes (offline mock)."""
    from dataclasses import replace

    from cloud.app import create_app

    env = seeded.env
    env.settings = replace(env.settings, env={"GEO_EVAL_MOCK": "1"})
    env.app = create_app(env.settings, mailer=env.mailer, clock=env.clock)
    # A newer run where OpenAI cites only rival.com for "best crm": a fix candidate.
    env.clock.advance(days=7)
    run_worker(env, {"openai": ScriptedEngine("openai", {"best crm": ("https://rival.com/x",)})})
    return seeded


def test_fix_endpoints(seeded: Seeded) -> None:
    pid = seeded.project_id
    unavailable = seeded.env.client().post(f"/api/v1/projects/{pid}/fixes", headers=bearer(seeded.token),
                                           json={"prompt_id": seeded.prompt_id, "page_url": "https://acme.io/"})
    assert unavailable.status_code == 503 and unavailable.json()["error"]["code"] == "fixes_unavailable"
    with_fixes(seeded)
    listed = seeded.get(f"/api/v1/projects/{pid}/fixes").json()
    assert listed["available"] is True and listed["fixes_left"] == 20 and listed["fixes"] == []
    assert [(c["prompt"], c["missing_on"], c["sources"]) for c in listed["candidates"]] == [
        ("best crm", ["ChatGPT (OpenAI web search)"], ["https://rival.com/x"])]
    client = seeded.env.client()
    bad = client.post(f"/api/v1/projects/{pid}/fixes", headers=bearer(seeded.token),
                      json={"prompt_id": seeded.prompt_id, "page_url": "https://evil.example/"})
    assert bad.status_code == 400 and "must be on acme.io" in bad.json()["error"]["message"]
    assert client.post(f"/api/v1/projects/{pid}/fixes", headers=bearer(seeded.token),
                       content=b"[]").status_code == 400
    created = client.post(f"/api/v1/projects/{pid}/fixes", headers=bearer(seeded.token),
                          json={"prompt_id": seeded.prompt_id, "page_url": "acme.io/crm"})
    assert created.status_code == 202, created.text
    fix = created.json()["fix"]
    assert fix["status"] == "queued" and fix["page_url"] == "https://acme.io/crm" and fix["rewritten_text"] is None
    with seeded.env.db() as conn:
        conn.execute("UPDATE fixes SET status = 'withheld', rewritten_text = 'secret claim', "
                     "violations = '[\"claim_added:leading\"]' WHERE id = ?", (fix["id"],))
    got = seeded.get(f"/api/v1/projects/{pid}/fixes/{fix['id']}").json()
    assert got["fix"]["violations"] == ["claim_added:leading"] and got["fix"]["rewritten_text"] is None
    assert "secret claim" not in json.dumps(got) and got["comparison"] is None
    assert seeded.get(f"/api/v1/projects/{pid}/fixes/fix_nope").status_code == 404


def test_fix_endpoints_are_scoped_to_the_account(seeded: Seeded) -> None:
    env = with_fixes(seeded).env
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    token = token_for(env, "stranger@example.com")
    pid = seeded.project_id
    assert seeded.get(f"/api/v1/projects/{pid}/fixes", token=token).status_code == 404
    res = env.client().post(f"/api/v1/projects/{pid}/fixes", headers=bearer(token),
                            json={"prompt_id": seeded.prompt_id, "page_url": "https://acme.io/"})
    assert res.status_code == 404
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM fixes").fetchone()[0] == 0


def test_account_page_creates_shows_once_and_revokes_tokens(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    created = post(client, "/account/tokens", {"name": "Claude Desktop"})
    assert created.status_code == 200 and created.headers["cache-control"] == "no-store"
    raw = re.search(r"(egeo_[A-Za-z0-9_\-]+)", created.text).group(1)
    assert "http://testserver/mcp" in created.text
    page = client.get("/account").text
    assert "Claude Desktop" in page and raw not in page and "never" in page
    assert env.client().get("/api/v1/projects", headers=bearer(raw)).status_code == 200
    token_id = re.search(r'/account/tokens/(tok_[a-z0-9]+)/revoke', page).group(1)
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    post(stranger, f"/account/tokens/{token_id}/revoke", {})
    assert env.client().get("/api/v1/projects", headers=bearer(raw)).status_code == 200  # not theirs
    assert post(client, f"/account/tokens/{token_id}/revoke", {}).status_code == 303
    assert env.client().get("/api/v1/projects", headers=bearer(raw)).status_code == 401
    assert "revoked" in client.get("/account").text
    assert client.post("/account/tokens", data={"name": "x"}).status_code == 403  # no CSRF token
