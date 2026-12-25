"""Hosted app skeleton (openspec/changes/add-hosted-app): sign-in, projects, quotas,
account export and deletion. Fake clock and console mailer; no network."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("jinja2")
from fastapi.testclient import TestClient  # noqa: E402

from cloud import auth, db as cloud_db  # noqa: E402
from cloud.app import CSRF_COOKIE, SESSION_COOKIE, create_app  # noqa: E402
from cloud.mailer import ConsoleMailer  # noqa: E402
from cloud.settings import Settings  # noqa: E402

T0 = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, t: datetime = T0) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **delta: float) -> None:
        self.t = self.t + timedelta(**delta)


class Env:
    def __init__(self, tmp_path: Path, quotas: Optional[Dict[str, int]] = None) -> None:
        self.settings = Settings(db_path=str(tmp_path / "cloud.sqlite3"), base_url="http://testserver")
        self.mailer = ConsoleMailer()
        self.clock = Clock()
        provider = (lambda conn, account_id: quotas) if quotas else None
        self.app = create_app(self.settings, mailer=self.mailer, clock=self.clock, quotas_for=provider)

    def client(self) -> TestClient:
        return TestClient(self.app, follow_redirects=False)

    def db(self) -> sqlite3.Connection:
        return cloud_db.connect(self.settings.db_path)


def csrf_of(client: TestClient, path: str = "/login") -> str:
    response = client.get(path)
    assert response.status_code in (200, 400)
    token = client.cookies.get(CSRF_COOKIE)
    assert token and f'value="{token}"' in response.text
    return token


def request_link(env: Env, client: TestClient, email: str, next_path: str = "") -> str:
    csrf = csrf_of(client)
    response = client.post("/login", data={"csrf": csrf, "email": email, "next": next_path})
    assert response.status_code == 200, response.text
    link = re.search(r"(http://testserver/login/verify\?token=\S+)", env.mailer.outbox[-1].text).group(1)
    return parse_qs(urlsplit(link).query)["token"][0]


def sign_in(env: Env, client: TestClient, email: str = "owner@example.com") -> None:
    token = request_link(env, client, email)
    page = client.get(f"/login/verify?token={token}")
    assert page.status_code == 200 and "Sign in" in page.text
    response = client.post("/login/verify", data={"csrf": client.cookies.get(CSRF_COOKIE), "token": token})
    assert response.status_code == 303
    assert client.cookies.get(SESSION_COOKIE)


def post(client: TestClient, path: str, data: Dict[str, str]):
    return client.post(path, data={"csrf": client.cookies.get(CSRF_COOKIE), **data})


def new_project(client: TestClient, domain: str = "example.com", **extra: str) -> str:
    response = post(client, "/projects", {"domain": domain, **extra})
    assert response.status_code == 303, response.text
    return response.headers["location"].rsplit("/", 1)[1]


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


# ---- database ---------------------------------------------------------------------------


def test_migrations_apply_once(tmp_path: Path) -> None:
    conn = cloud_db.connect(str(tmp_path / "m.sqlite3"))
    assert cloud_db.migrate(conn) == ["0001_init", "0002_notifications_fixes", "0003_audits"]
    assert cloud_db.migrate(conn) == []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"accounts", "login_tokens", "sessions", "projects", "prompts", "answers", "usage"} <= tables
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_split_sql_keeps_triggers_whole() -> None:
    script = "CREATE TABLE t (a);\nCREATE TRIGGER tr AFTER INSERT ON t BEGIN\n  SELECT 1;\n  SELECT 2;\nEND;\n-- done\n"
    assert len(cloud_db.split_sql(script)) == 2


# ---- sign-in ------------------------------------------------------------------------------


def test_terms_and_privacy_links_are_optional(tmp_path: Path) -> None:
    plain = TestClient(create_app(Settings(db_path=str(tmp_path / "a.sqlite3")), mailer=ConsoleMailer()))
    page = plain.get("/login").text
    assert "Terms" not in page and "privacy policy" not in page
    settings = Settings(db_path=str(tmp_path / "b.sqlite3"),
                        terms_url="https://example.com/terms/", privacy_url="https://example.com/privacy/")
    page = TestClient(create_app(settings, mailer=ConsoleMailer())).get("/login").text
    assert '<a href="https://example.com/terms/">Terms</a>' in page
    assert '<a href="https://example.com/privacy/">Privacy</a>' in page
    assert "you agree to the" in page
    env_settings = Settings.from_env({"EGEO_CLOUD_TERMS_URL": "https://t", "EGEO_CLOUD_PRIVACY_URL": "https://p"})
    assert (env_settings.terms_url, env_settings.privacy_url) == ("https://t", "https://p")


def test_health(env: Env) -> None:
    assert env.client().get("/healthz").json() == {"status": "ok"}


def test_email_link_sign_in_round_trip(env: Env) -> None:
    client = env.client()
    assert client.get("/projects").headers["location"] == "/login?next=%2Fprojects"
    sign_in(env, client)
    assert env.mailer.outbox[-1].to == "owner@example.com"
    assert "expires in 15 minutes" in env.mailer.outbox[-1].text
    page = client.get("/projects")
    assert page.status_code == 200 and "No projects yet" in page.text
    with env.db() as conn:
        stored = conn.execute("SELECT token_hash FROM login_tokens").fetchone()[0]
    assert len(stored) == 64  # only the hash is stored


def test_link_works_once(env: Env) -> None:
    client = env.client()
    token = request_link(env, client, "owner@example.com")
    client.get(f"/login/verify?token={token}")
    csrf = client.cookies.get(CSRF_COOKIE)
    assert client.post("/login/verify", data={"csrf": csrf, "token": token}).status_code == 303
    other = env.client()
    csrf2 = csrf_of(other, f"/login/verify?token={token}")
    reused = other.post("/login/verify", data={"csrf": csrf2, "token": token})
    assert reused.status_code == 400 and "already used" in reused.text
    assert not other.cookies.get(SESSION_COOKIE)


def test_expired_link_is_refused(env: Env) -> None:
    client = env.client()
    token = request_link(env, client, "owner@example.com")
    env.clock.advance(minutes=16)
    page = client.get(f"/login/verify?token={token}")
    assert page.status_code == 400 and "expired" in page.text
    assert page.headers["referrer-policy"] == "no-referrer"
    response = post(client, "/login/verify", {"token": token})
    assert response.status_code == 400 and not client.cookies.get(SESSION_COOKIE)


def test_sign_in_redirects_to_next(env: Env) -> None:
    client = env.client()
    token = request_link(env, client, "owner@example.com", next_path="/projects/new?domain=acme.io")
    client.get(f"/login/verify?token={token}")
    response = post(client, "/login/verify", {"token": token})
    assert response.headers["location"] == "/projects/new?domain=acme.io"


@pytest.mark.parametrize("bad", ["https://evil.example/", "//evil.example", "/\\evil", "javascript:alert(1)"])
def test_next_path_cannot_leave_the_site(bad: str) -> None:
    assert auth.safe_next_path(bad) is None


def test_link_requests_are_rate_limited(env: Env) -> None:
    client = env.client()
    for _ in range(auth.MAX_LINKS_PER_HOUR):
        request_link(env, client, "owner@example.com")
    response = post(client, "/login", {"email": "owner@example.com"})
    assert response.status_code == 429 and "Try again in an hour" in response.text
    env.clock.advance(minutes=61)
    assert post(client, "/login", {"email": "owner@example.com"}).status_code == 200


def test_invalid_email(env: Env) -> None:
    client = env.client()
    csrf_of(client)
    response = post(client, "/login", {"email": "not-an-email"})
    assert response.status_code == 400 and "valid email" in response.text
    assert env.mailer.outbox == []


def test_post_without_csrf_is_refused(env: Env) -> None:
    client = env.client()
    sign_in(env, client)
    response = client.post("/projects", data={"domain": "example.com", "csrf": "forged"})
    assert response.status_code == 403
    csrf = client.cookies.get(CSRF_COOKIE)
    as_json = client.post("/projects", json={"domain": "example.com", "csrf": csrf})
    assert as_json.status_code == 403
    oversized = client.post("/projects", data={"domain": "example.com", "csrf": csrf, "pad": "x" * 70_000})
    assert oversized.status_code == 403
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0


def test_sign_out_ends_the_session(env: Env) -> None:
    client = env.client()
    sign_in(env, client)
    session = client.cookies.get(SESSION_COOKIE)
    assert post(client, "/logout", {}).status_code == 303
    replay = env.client()
    replay.cookies.set(SESSION_COOKIE, session)
    assert replay.get("/projects").status_code == 303


def test_security_headers(env: Env) -> None:
    response = env.client().get("/login")
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


# ---- projects -----------------------------------------------------------------------------


def test_create_project_normalizes_domain_and_terms(env: Env) -> None:
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "https://www.Acme.io/pricing", brand_terms="Acme, acme , Acme Analytics")
    page = client.get(f"/projects/{project_id}")
    assert page.status_code == 200
    assert "acme.io" in page.text and "Acme, Acme Analytics" in page.text


@pytest.mark.parametrize("domain", ["", "localhost", "not a domain", "http://", "-bad-.com"])
def test_invalid_domain_is_refused(env: Env, domain: str) -> None:
    client = env.client()
    sign_in(env, client)
    response = post(client, "/projects", {"domain": domain})
    assert response.status_code == 400


def test_project_quota(tmp_path: Path) -> None:
    env = Env(tmp_path, quotas={"projects": 1, "prompts": 3, "competitors_per_project": 1})
    client = env.client()
    sign_in(env, client)
    new_project(client, "one.com")
    response = post(client, "/projects", {"domain": "two.com"})
    assert response.status_code == 403 and "allows 1 project" in response.text


def test_prompt_quota_names_the_limit_and_adds_none(tmp_path: Path) -> None:
    env = Env(tmp_path, quotas={"projects": 2, "prompts": 3, "competitors_per_project": 1})
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client)
    assert post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm\nbest crm\ncrm for startups"}).status_code == 303
    response = post(client, f"/projects/{project_id}/prompts", {"prompts": "crm pricing\ncrm reviews"})
    assert response.status_code == 403
    assert "allows 3 prompts" in response.text and "you have 2" in response.text
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM prompts").fetchone()[0] == 2


def test_competitor_rules(tmp_path: Path) -> None:
    env = Env(tmp_path, quotas={"projects": 1, "prompts": 3, "competitors_per_project": 1})
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io")
    assert post(client, f"/projects/{project_id}/competitors", {"domain": "www.acme.io"}).status_code == 400
    assert post(client, f"/projects/{project_id}/competitors", {"domain": "rival.com"}).status_code == 303
    assert post(client, f"/projects/{project_id}/competitors", {"domain": "rival.com"}).status_code == 400
    response = post(client, f"/projects/{project_id}/competitors", {"domain": "other.com"})
    assert response.status_code == 403 and "1 competitors per project" in response.text


def test_other_accounts_cannot_see_or_change_a_project(env: Env) -> None:
    owner, stranger = env.client(), env.client()
    sign_in(env, owner, "owner@example.com")
    sign_in(env, stranger, "stranger@example.com")
    project_id = new_project(owner, "acme.io")
    assert stranger.get(f"/projects/{project_id}").status_code == 404
    assert post(stranger, f"/projects/{project_id}/prompts", {"prompts": "best crm"}).status_code == 404
    assert post(stranger, f"/projects/{project_id}/delete", {}).status_code == 404
    assert "acme.io" not in stranger.get("/projects").text
    assert owner.get(f"/projects/{project_id}").status_code == 200


def test_signup_link_prefills_the_domain(env: Env) -> None:
    client = env.client()
    response = client.get("/signup?url=https://www.acme.io/blog/post")
    assert response.status_code == 200 and "Create your account" in response.text
    assert 'value="/projects/new?domain=acme.io"' in response.text
    sign_in(env, client)
    assert client.get("/signup?url=acme.io").headers["location"] == "/projects/new?domain=acme.io"
    assert 'value="acme.io"' in client.get("/projects/new?domain=acme.io").text


def test_delete_project_removes_its_prompts(env: Env) -> None:
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client)
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm"})
    assert post(client, f"/projects/{project_id}/delete", {}).status_code == 303
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM prompts").fetchone()[0] == 0


def test_page_output_is_escaped(env: Env) -> None:
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, name="<script>alert(1)</script>")
    page = client.get(f"/projects/{project_id}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


# ---- account ------------------------------------------------------------------------------


def test_export_contains_the_account_data(env: Env) -> None:
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io")
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm"})
    response = client.get("/account/export")
    assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
    data = response.json()
    assert data["account"]["email"] == "owner@example.com"
    assert data["projects"][0]["domain"] == "acme.io"
    assert data["projects"][0]["prompts"][0]["text"] == "best crm"
    assert "token_hash" not in response.text


def test_account_deletion_removes_everything(env: Env) -> None:
    cancelled = []
    env.app.state.cancel_subscription = cancelled.append
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client)
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm"})
    with env.db() as conn:
        account_id = conn.execute("SELECT id FROM accounts").fetchone()[0]
        conn.execute(
            "INSERT INTO subscriptions VALUES (?, 'cus_1', 'sub_1', 'active', NULL, NULL, '2026-12-24T12:00:00Z')",
            (account_id,),
        )
    assert post(client, "/account/delete", {"confirm_email": "wrong@example.com"}).status_code == 400
    response = post(client, "/account/delete", {"confirm_email": "Owner@Example.com"})
    assert response.status_code == 200 and "deleted" in response.text
    assert cancelled == ["sub_1"]
    with env.db() as conn:
        for table in ("accounts", "projects", "prompts", "sessions", "subscriptions"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    assert client.get("/projects").status_code == 303


def test_settings_from_env() -> None:
    settings = Settings.from_env({"EGEO_CLOUD_BASE_URL": "https://app.example.com", "STRIPE_SECRET_KEY": "sk_test"})
    assert settings.secure_cookies and not settings.billing_enabled
    full = Settings.from_env(
        {"STRIPE_SECRET_KEY": "sk_test_hidden", "STRIPE_WEBHOOK_SECRET": "whsec_hidden", "STRIPE_PRICE_ID": "price_1"}
    )
    assert full.billing_enabled
    assert "hidden" not in repr(full)
