"""Page audits with JSON-LD suggestions, and per-project CSV/JSON export."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jinja2")

from fastapi.testclient import TestClient  # noqa: E402

from cloud import audits  # noqa: E402
from cloud.app import create_app  # noqa: E402
from egeo import url_audit as ua  # noqa: E402

from test_cloud_app import new_project, post, sign_in  # noqa: E402
from test_cloud_integration import Env, ScriptedEngine, run_worker  # noqa: E402

HTML = {"content-type": "text/html; charset=utf-8"}
HOME = """<html><head><title>Acme CRM | Acme</title>
<meta name="description" content="Acme is a CRM for small teams."></head>
<body><main><h1>Acme CRM</h1><p>Track every deal in one shared pipeline. Setup takes 15 minutes.</p>
<h2>How long does setup take?</h2><p>About 15 minutes, with the CSV import.</p>
<h2>Is there a free trial?</h2><p>Yes, 14 days, no card required.</p>
<h2>Pricing</h2><p>Plans start at $12 per user per month.</p></main></body></html>"""
WITH_ORG = HOME.replace("</head>", '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","name":"Acme"}</script></head>')


class Net:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def resolver(self, host, port):
        return ["93.184.216.34"]

    def transport(self, ip, url, timeout, deadline):
        self.calls.append(url)
        status, headers, body = self.routes.get(url, (404, HTML, "not found"))
        return ua.RawResponse(status=status, headers=headers, body=body.encode("utf-8"))


def app_env(tmp_path: Path, routes) -> tuple:
    env = Env(tmp_path, billing_on=False)
    net = Net(routes)
    env.app = create_app(env.settings, mailer=env.mailer, clock=env.clock,
                         audit_net={"resolver": net.resolver, "transport": net.transport})
    client = TestClient(env.app, follow_redirects=False)
    sign_in(env, client)
    return env, client, net, new_project(client, "acme.io")


def test_faq_and_schema_come_only_from_the_page() -> None:
    md = "# Acme\n\nIntro.\n\n## How long does setup take?\n\nAbout **15 minutes**.\n\n## Is there a free trial?\n\n- Yes, [14 days](https://acme.io/trial).\n"
    assert audits.faq_pairs(md) == [("How long does setup take?", "About 15 minutes."),
                                    ("Is there a free trial?", "Yes, 14 days.")]
    blocks = audits.suggest_schema("https://acme.io/", "Acme CRM | Acme", "A CRM.", ["Organization"], md)
    assert [b["type"] for b in blocks] == ["WebSite", "FAQPage"]
    site = json.loads(blocks[0]["json"])
    assert site == {"@context": "https://schema.org", "@type": "WebSite", "name": "Acme", "url": "https://acme.io/"}
    page = audits.suggest_schema("https://acme.io/pricing", "Pricing", "", [], "# Pricing\n\n$12.")
    assert [json.loads(b["json"]) for b in page] == [
        {"@context": "https://schema.org", "@type": "WebPage", "name": "Pricing", "url": "https://acme.io/pricing"}]


def test_audit_a_project_page(tmp_path: Path) -> None:
    env, client, net, project_id = app_env(tmp_path, {
        "https://acme.io/": (200, HTML, WITH_ORG),
        "https://acme.io/robots.txt": (200, {"content-type": "text/plain"}, "User-agent: GPTBot\nDisallow: /\n"),
    })
    created = post(client, f"/projects/{project_id}/audits", {"page_url": "acme.io"})
    assert created.status_code == 303
    page = client.get(created.headers["location"]).text
    assert "AI crawlers allowed in robots.txt" in page and "badge-fail" in page
    assert "JSON-LD types: Organization." in page
    assert "Scannable format" in page and "there is no overall score" in page
    assert "&#34;@type&#34;: &#34;FAQPage&#34;" in page and "About 15 minutes, with the CSV import." in page
    assert "&#34;@type&#34;: &#34;Organization&#34;" not in page  # already on the page
    assert all(u.startswith("https://acme.io/") for u in net.calls)


def test_audit_rules(tmp_path: Path) -> None:
    env, client, net, project_id = app_env(tmp_path, {"https://acme.io/": (200, HTML, HOME)})
    assert "must be on acme.io" in post(client, f"/projects/{project_id}/audits", {"page_url": "https://evil.example/"}).text
    assert net.calls == []
    failed = post(client, f"/projects/{project_id}/audits", {"page_url": "https://acme.io/missing"})
    assert "HTTP 404" in client.get(failed.headers["location"]).text
    with env.db() as conn:
        account_id = conn.execute("SELECT id FROM accounts").fetchone()[0]
        assert audits.audits_this_month(conn, account_id, env.clock()) == 0  # errors do not count
        with pytest.raises(audits.QuotaExceeded, match="active plan"):
            audits.run_audit(conn, account_id, project_id, "https://acme.io/", quotas={}, now=env.clock())
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    assert stranger.get(failed.headers["location"]).status_code == 404


def test_project_csv_and_json_export(tmp_path: Path) -> None:
    env = Env(tmp_path, billing_on=False)
    client = env.client()
    sign_in(env, client)
    project_id = new_project(client, "acme.io", brand_terms="Acme")
    post(client, f"/projects/{project_id}/competitors", {"domain": "rival.com"})
    post(client, f"/projects/{project_id}/prompts", {"prompts": "best crm"})
    run_worker(env, {"openai": ScriptedEngine("openai", {"best crm": ("https://rival.com/x", "https://www.acme.io/")}),
                     "gemini": ScriptedEngine("gemini", fail=True)})
    res = client.get(f"/projects/{project_id}/export.csv")
    assert res.headers["content-type"].startswith("text/csv")
    assert 'filename="acme.io-answers.csv"' in res.headers["content-disposition"]
    rows = {r["engine"]: r for r in csv.DictReader(io.StringIO(res.text))}
    assert rows["openai"]["project_cited"] == "yes" and rows["openai"]["project_position"] == "2"
    assert rows["openai"]["competitors_cited"] == "rival.com"
    assert rows["gemini"]["status"] == "missing" and rows["gemini"]["project_cited"] == ""
    data = client.get(f"/projects/{project_id}/export.json").json()
    assert data["domain"] == "acme.io" and data["competitors"][0]["domain"] == "rival.com"
    assert len(data["runs"][0]["answers"]) == 2 and data["fixes"] == [] and data["audits"] == []
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    assert stranger.get(f"/projects/{project_id}/export.csv").status_code == 404
    assert stranger.get(f"/projects/{project_id}/export.json").status_code == 404
