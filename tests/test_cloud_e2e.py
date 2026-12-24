"""End to end (openspec add-hosted-app task 10.1): sign in, subscribe through Stripe
Checkout and its webhook, create a project, run tracking with fake engines, read the
dashboard and the digest, request a fix, hit the quotas, export and delete the account."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jinja2")

from fastapi.testclient import TestClient  # noqa: E402

from cloud import billing, fixes, notify, runtime, worker  # noqa: E402
from cloud.app import create_app  # noqa: E402
from cloud.mailer import ConsoleMailer  # noqa: E402
from cloud.settings import Settings  # noqa: E402
from egeo import jev  # noqa: E402

from test_cloud_app import Clock, post, sign_in  # noqa: E402
from test_cloud_fixes_notify import FakeLLM, fetcher  # noqa: E402
from test_cloud_integration import WHSEC, FakeStripe, ScriptedEngine, checkout_event, send_webhook  # noqa: E402


def test_customer_journey(tmp_path: Path) -> None:
    settings = Settings(
        db_path=str(tmp_path / "cloud.sqlite3"), base_url="http://testserver",
        stripe_secret_key="sk_test_x", stripe_webhook_secret=WHSEC, stripe_price_id="price_pro",
        env={"GEO_EVAL_MOCK": "1"},
    )
    mailer, clock, stripe = ConsoleMailer(), Clock(), FakeStripe()
    app = create_app(settings, mailer=mailer, clock=clock, stripe=stripe)
    client = TestClient(app, follow_redirects=False)

    class Env:  # what sign_in needs
        pass
    env = Env()
    env.mailer = mailer

    # 1. Arrive from the free audit's "Track this page weekly" link and sign in.
    landing = client.get("/signup?url=https://www.acme.io/pricing")
    assert "Create your account" in landing.text
    sign_in(env, client)

    # 2. No plan yet: projects are locked; check out with Stripe.
    assert "Start your plan" in client.get("/projects").text
    checkout = post(client, "/billing/checkout", {})
    assert checkout.headers["location"].startswith("https://checkout.stripe.com/")
    account_id = stripe.checkouts[0]["client_reference_id"]
    assert send_webhook(client, checkout_event(account_id)).json()["result"] == "processed"

    # 3. Create the project the audit link pointed at.
    assert 'value="acme.io"' in client.get("/projects/new?domain=acme.io").text
    created = post(client, "/projects", {"domain": "acme.io", "brand_terms": "Acme"})
    project_id = created.headers["location"].rsplit("/", 1)[1]
    post(client, f"/projects/{project_id}/competitors", {"domain": "rival.com"})
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm for startups\ncrm with email sync"})

    # 4. The worker runs the first weekly check on four engines; one engine fails.
    engines = {
        "openai": ScriptedEngine("openai", {"best crm for startups": ("https://rival.com/best-crm",),
                                            "crm with email sync": ("https://acme.io/email", "https://rival.com/x")}),
        "perplexity": ScriptedEngine("perplexity", {"crm with email sync": ("https://acme.io/email",)}),
        "gemini": ScriptedEngine("gemini", {}),
        "ai_overview": ScriptedEngine("ai_overview", fail=True),
    }
    kwargs = runtime.worker_kwargs(settings, clock)
    kwargs.update(engines=engines, retry_pause=0, pacing=None,
                  after_run=lambda conn, run_id, status: notify.after_run(
                      conn, run_id, status, mailer=mailer, settings=settings, now=clock()))
    from cloud import db
    with db.connect(settings.db_path) as conn:
        assert set(worker.run_pending(conn, **kwargs).values()) == {"done"}

    # 5. Dashboard: rates with samples and intervals; the failed engine is missing, not uncited.
    page = client.get(f"/projects/{project_id}").text
    assert "Perplexity" in page and "<strong>50%</strong> <span class=\"detail\">1/2 · 95%:" in page
    assert "2 missing answers left out" in page
    digest = mailer.outbox[-1]
    assert digest.subject == "Weekly AI-search citations for acme.io"
    assert "Google AI Overviews: no answers this run" in digest.text and "2 answers were missing" in digest.text

    # 6. A fix for the prompt where only the competitor is cited.
    fixes_page = client.get(f"/projects/{project_id}/fixes").text
    assert "best crm for startups" in fixes_page and "crm with email sync" not in fixes_page.split("Requested fixes")[0]
    prompt_id = re.search(r'name="prompt_id" value="([^"]+)"', fixes_page).group(1)
    requested = post(client, f"/projects/{project_id}/fixes", {"prompt_id": prompt_id, "page_url": "https://acme.io/"})
    fix_id = requested.headers["location"].rsplit("/", 1)[1]
    with db.connect(settings.db_path) as conn:
        result = fixes.process_pending(conn, env={}, clock=clock, fetcher=fetcher, llm=FakeLLM([
            "## Features\n\nAcme is the best CRM ever, guaranteed.", "## Features\n\nAcme is the best CRM ever."]),
            jev_client=jev.make_client(mock=True))
    assert result[fix_id] == "withheld"
    assert "Withheld" in client.get(f"/projects/{project_id}/fixes/{fix_id}").text

    # 7. Manual runs stop at the plan's monthly cap.
    for _ in range(billing.PRO_QUOTAS["manual_runs_per_month"]):
        assert "Run queued" in post(client, f"/projects/{project_id}/run", {}).text
        with db.connect(settings.db_path) as conn:
            worker.run_pending(conn, **kwargs)
    assert post(client, f"/projects/{project_id}/run", {}).status_code == 403

    # 8. Export everything, then delete the account; the subscription is cancelled first.
    export = client.get("/account/export").json()
    assert export["projects"][0]["runs"] and export["subscription"]["status"] == "active"
    assert post(client, "/account/delete", {"confirm_email": "owner@example.com"}).status_code == 200
    assert stripe.cancelled and client.get("/projects").status_code == 303
