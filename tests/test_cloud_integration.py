"""Hosted app integration: billing routes and webhooks, dashboard, manual runs,
prompt detail, citation changes and backups. Fake Stripe, fake engines, fake clock."""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("jinja2")
from fastapi.testclient import TestClient  # noqa: E402

from cloud import backup as cloud_backup  # noqa: E402
from cloud import billing, runtime, worker  # noqa: E402
from cloud.app import create_app  # noqa: E402
from cloud.engines import EngineAnswer  # noqa: E402
from cloud.mailer import ConsoleMailer  # noqa: E402
from cloud.settings import Settings  # noqa: E402

from test_cloud_app import T0, Clock, new_project, post, sign_in  # noqa: E402

FIXTURES = Path(__file__).parent / "cloud_fixtures" / "stripe"
WHSEC = "whsec_test_secret"


class FakeStripe:
    def __init__(self) -> None:
        self.checkouts: List[Dict[str, Any]] = []
        self.portals: List[Dict[str, Any]] = []
        self.cancelled: List[str] = []
        self.fail: Optional[billing.StripeError] = None

    def create_checkout_session(self, **kwargs: Any) -> Dict[str, Any]:
        if self.fail:
            raise self.fail
        self.checkouts.append(kwargs)
        return {"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}

    def create_portal_session(self, **kwargs: Any) -> Dict[str, Any]:
        self.portals.append(kwargs)
        return {"id": "bps_1", "url": "https://billing.stripe.com/p/session/bps_1"}

    def cancel_subscription(self, subscription_id: str) -> Dict[str, Any]:
        if self.fail:
            raise self.fail
        self.cancelled.append(subscription_id)
        return {"id": subscription_id, "status": "canceled"}


class Env:
    def __init__(self, tmp_path: Path, billing_on: bool = True, yearly: str = "") -> None:
        stripe_settings = dict(stripe_secret_key="sk_test_x", stripe_webhook_secret=WHSEC,
                               stripe_price_id="price_pro", stripe_price_id_yearly=yearly) if billing_on else {}
        self.settings = Settings(db_path=str(tmp_path / "cloud.sqlite3"), base_url="http://testserver",
                                 **stripe_settings)
        self.mailer = ConsoleMailer()
        self.clock = Clock()
        self.stripe = FakeStripe()
        self.app = create_app(self.settings, mailer=self.mailer, clock=self.clock,
                              stripe=self.stripe if billing_on else None)

    def client(self) -> TestClient:
        return TestClient(self.app, follow_redirects=False)

    def db(self) -> sqlite3.Connection:
        from cloud import db
        return db.connect(self.settings.db_path)

    def account_id(self, email: str = "owner@example.com") -> str:
        with self.db() as conn:
            return conn.execute("SELECT id FROM accounts WHERE email = ?", (email,)).fetchone()[0]


def signed(payload: bytes, secret: str = WHSEC, t: Optional[int] = None) -> str:
    t = int(T0.timestamp()) if t is None else t
    sig = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={sig}"


def checkout_event(account_id: str, event_id: str = "evt_checkout_1") -> bytes:
    event = json.loads((FIXTURES / "event_checkout_session_completed.json").read_text())
    event["id"] = event_id
    event["data"]["object"]["client_reference_id"] = account_id
    return json.dumps(event).encode()


def send_webhook(client: TestClient, payload: bytes, signature: Optional[str] = None):
    return client.post("/stripe/webhook", content=payload,
                       headers={"stripe-signature": signature or signed(payload), "content-type": "application/json"})


def subscribe(env: Env, client: TestClient) -> str:
    account_id = env.account_id()
    response = send_webhook(client, checkout_event(account_id))
    assert response.status_code == 200, response.text
    return account_id


# ---- billing ------------------------------------------------------------------------------


def test_unpaid_account_cannot_create_projects(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    page = client.get("/projects")
    assert "Start your plan" in page.text
    assert post(client, "/projects", {"domain": "acme.io"}).status_code == 403


def test_checkout_then_webhook_activates_the_plan(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    response = post(client, "/billing/checkout", {})
    assert response.status_code == 303 and response.headers["location"].startswith("https://checkout.stripe.com/")
    call = env.stripe.checkouts[0]
    assert call["client_reference_id"] == env.account_id() and call["customer_email"] == "owner@example.com"
    assert call["price_id"] == "price_pro"
    assert "Stripe is confirming" in client.get("/billing?checkout=success").text
    subscribe(env, client)
    assert "Plan: <strong>Pro</strong>" in client.get("/billing").text
    assert new_project(client, "acme.io")
    # A second checkout while active is refused (no double subscription).
    assert post(client, "/billing/checkout", {}).headers["location"] == "/billing"
    assert len(env.stripe.checkouts) == 1


def test_monthly_only_by_default(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    page = client.get("/billing").text
    assert "Start Pro with Stripe" in page and "Pay yearly" not in page
    assert post(client, "/billing/checkout", {"interval": "year"}).status_code == 400
    assert env.stripe.checkouts == []


def test_yearly_price_is_offered_when_set(tmp_path: Path) -> None:
    env = Env(tmp_path, yearly="price_pro_yearly")
    client = env.client()
    sign_in(env, client)
    page = client.get("/billing").text
    assert "Pay monthly with Stripe" in page and "Pay yearly with Stripe" in page
    assert post(client, "/billing/checkout", {"interval": "year"}).status_code == 303
    assert env.stripe.checkouts[-1]["price_id"] == "price_pro_yearly"
    assert post(client, "/billing/checkout", {"interval": "month"}).status_code == 303
    assert env.stripe.checkouts[-1]["price_id"] == "price_pro"
    response = post(client, "/billing/checkout", {"interval": "weekly"})
    assert response.status_code == 400 and "Choose monthly or yearly" in response.text
    assert len(env.stripe.checkouts) == 2
    # The webhook does not depend on the price: a yearly subscription activates the plan.
    subscribe(env, client)
    assert "Plan: <strong>Pro</strong>" in client.get("/billing").text
    assert Settings.from_env({"STRIPE_PRICE_ID_YEARLY": "price_y"}).stripe_price_id_yearly == "price_y"


def test_webhook_signature_and_idempotency(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    payload = checkout_event(env.account_id())
    assert send_webhook(client, payload, signed(payload, secret="whsec_wrong")).status_code == 400
    assert send_webhook(client, payload, signed(payload, t=int(T0.timestamp()) - 3600)).status_code == 400
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0] == 0
    assert send_webhook(client, payload).json()["result"] == "processed"
    assert send_webhook(client, payload).json()["result"] == "duplicate"
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM webhook_events").fetchone()[0] == 1


def test_past_due_grace_then_pause(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    account_id = subscribe(env, client)
    failed = json.loads((FIXTURES / "event_invoice_payment_failed.json").read_text())
    with env.db() as conn:
        sub = runtime.load_subscription(conn, account_id)
    failed["id"] = "evt_fail_1"
    obj = failed["data"]["object"]
    obj["customer"] = sub.customer_id
    parent = obj.get("parent") or {}
    if isinstance(parent.get("subscription_details"), dict):
        parent["subscription_details"]["subscription"] = sub.subscription_id
    else:
        obj["subscription"] = sub.subscription_id
    payload = json.dumps(failed).encode()
    assert send_webhook(client, payload).status_code == 200
    page = client.get("/billing").text
    assert "Your last payment failed" in page
    quotas, allowed = runtime.access_rules(env.settings, env.clock)
    with env.db() as conn:
        assert allowed(conn, account_id)
        env.clock.advance(days=8)
        assert not allowed(conn, account_id)
        assert quotas(conn, account_id)["projects"] == 0
        assert quotas(conn, account_id)["history_days"] == 365


def test_portal_and_deletion_cancel_at_stripe(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    subscribe(env, client)
    response = post(client, "/billing/portal", {})
    assert response.headers["location"].startswith("https://billing.stripe.com/")
    env.stripe.fail = billing.StripeError("boom", status=500)
    assert post(client, "/account/delete", {"confirm_email": "owner@example.com"}).status_code == 502
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
    env.stripe.fail = None
    assert post(client, "/account/delete", {"confirm_email": "owner@example.com"}).status_code == 200
    assert env.stripe.cancelled == ["sub_1QnB7pLkdIwHu7ixZx9YvW8u"]


def test_billing_off_gives_every_feature(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    assert new_project(client, "acme.io")
    assert "Billing is off" in client.get("/billing").text
    assert client.post("/stripe/webhook", content=b"{}").status_code == 404


# ---- dashboard and runs -------------------------------------------------------------------


@dataclass
class ScriptedEngine:
    name: str
    cite: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    fail: bool = False

    def ask(self, prompt: str) -> EngineAnswer:
        if self.fail:
            return EngineAnswer(self.name, prompt, "missing", "", (), error="HTTP 503", cost_usd=0.0)
        urls = self.cite.get(prompt, ())
        return EngineAnswer(self.name, prompt, "ok", f"Answer about {prompt}. Acme is one option.", urls, cost_usd=0.01)


def run_worker(env: Env, engines: Dict[str, Any]) -> Dict[str, str]:
    kwargs = runtime.worker_kwargs(env.settings, env.clock)
    kwargs.update(engines=engines, retry_pause=0, pacing=None)
    with env.db() as conn:
        return worker.run_pending(conn, **kwargs)


def tracked_project(env: Env, client: TestClient) -> str:
    project_id = new_project(client, "acme.io", brand_terms="Acme")
    post(client, f"/projects/{project_id}/competitors", {"domain": "rival.com"})
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm\ncrm for startups"})
    return project_id


def test_dashboard_shows_rates_with_sample_and_interval(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = tracked_project(env, client)
    assert "No results yet" in client.get(f"/projects/{project_id}").text
    engines = {
        "openai": ScriptedEngine("openai", {"best crm": ("https://acme.io/crm", "https://rival.com/x")}),
        "perplexity": ScriptedEngine("perplexity", fail=True),
    }
    assert set(run_worker(env, engines).values()) == {"done"}
    page = client.get(f"/projects/{project_id}").text
    assert "ChatGPT (OpenAI web search)" in page
    assert "<strong>50%</strong> <span class=\"detail\">1/2 · 95%:" in page          # cited in 1 of 2 OpenAI answers
    assert "2 missing answers left out" in page        # Perplexity failures are not "not cited"
    assert "rival.com" in page
    assert "done" in page


def test_prompt_page_lists_answers_and_citations(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = tracked_project(env, client)
    run_worker(env, {"openai": ScriptedEngine("openai", {"best crm": ("https://rival.com/x", "https://acme.io/crm")})})
    with env.db() as conn:
        prompt_id = conn.execute("SELECT id FROM prompts WHERE text = 'best crm'").fetchone()[0]
    page = client.get(f"/projects/{project_id}/prompts/{prompt_id}").text
    assert "acme.io: cited (position 2)" in page and "rival.com: cited (position 1)" in page
    assert "https://rival.com/x" in page
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    assert stranger.get(f"/projects/{project_id}/prompts/{prompt_id}").status_code == 404


def test_run_now_is_capped_and_needs_a_plan(tmp_path: Path) -> None:
    env = Env(tmp_path)
    client = env.client()
    sign_in(env, client)
    subscribe(env, client)
    project_id = tracked_project(env, client)
    run_worker(env, {"openai": ScriptedEngine("openai")})  # first scheduled run
    for _ in range(billing.PRO_QUOTAS["manual_runs_per_month"]):
        response = post(client, f"/projects/{project_id}/run", {})
        assert response.status_code == 200 and "Run queued" in response.text
        run_worker(env, {"openai": ScriptedEngine("openai")})
    response = post(client, f"/projects/{project_id}/run", {})
    assert response.status_code == 403 and "manual runs a month" in response.text
    assert "Run now (0 left this month)" in client.get(f"/projects/{project_id}").text


def test_citation_changes_between_runs(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    tracked_project(env, client)
    run_worker(env, {"openai": ScriptedEngine("openai", {"best crm": ("https://acme.io/a",)})})
    env.clock.advance(days=7)
    run_worker(env, {"openai": ScriptedEngine("openai", {"crm for startups": ("https://acme.io/b",)})})
    with env.db() as conn:
        latest = conn.execute("SELECT id FROM runs ORDER BY created_at DESC LIMIT 1").fetchone()[0]
        changes = runtime.citation_changes(conn, latest)
    assert {(c["prompt"], c["change"]) for c in changes} == {("best crm", "lost"), ("crm for startups", "gained")}


def test_backup_writes_a_verified_copy_and_prunes(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    new_project(client, "acme.io")
    dest = tmp_path / "backups"
    for i in range(3):
        cloud_backup.backup(env.settings.db_path, str(dest), keep=2, stamp=f"2026122{i}T000000Z")
    files = sorted(p.name for p in dest.iterdir())
    assert files == ["cloud-20261221T000000Z.sqlite3", "cloud-20261222T000000Z.sqlite3"]
    restored = sqlite3.connect(str(dest / files[-1]))
    assert restored.execute("SELECT domain FROM projects").fetchone()[0] == "acme.io"
    broken = tmp_path / "broken.sqlite3"
    broken.write_bytes(b"not a database")
    with pytest.raises(Exception):
        cloud_backup.verify(broken)
