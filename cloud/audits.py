"""Page audits from the dashboard (spec "Page Audits And Schema"): the public URL audit's
checks and per-feature heuristic scores for a page on the project's domain, plus JSON-LD
suggestions built only from what the page itself says.

No LLM is called: rewrites are what fixes are for. An audit fetches the page, its
robots.txt and llms.txt through the URL audit's SSRF guard."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from egeo import sections as _sections
from egeo import url_audit

from .clock import iso
from .db import tx
from .extract import domain_matches, normalize_domain
from .projects import InvalidInput, NotFound, QuotaExceeded
from .security import new_id

AUDITS_QUOTA = "audits_per_month"
PAGE_FETCH_S = 20.0
MAX_FAQ = 10
SCHEMA_NOTE = ("Built only from text on the page. Add what the page does not state (logo, sameAs links, "
               "address, prices) yourself, and only if it is true. Paste each block into a "
               '<script type="application/ld+json"> tag.')


def audits_this_month(conn: sqlite3.Connection, account_id: str, now: datetime) -> int:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return conn.execute(
        """SELECT COUNT(*) FROM audits a JOIN projects p ON p.id = a.project_id
           WHERE p.account_id = ? AND a.created_at >= ? AND a.status = 'ok'""",
        (account_id, iso(start)),
    ).fetchone()[0]


def page_url_for(project_domain: str, value: str) -> str:
    """Normalize the URL and require it to be on the project's domain."""
    raw = (value or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    try:
        url = url_audit.normalize_url(raw)
    except url_audit.AuditError as exc:
        raise InvalidInput(str(exc)) from None
    host = normalize_domain(url)
    if not host or not domain_matches(host, project_domain):
        raise InvalidInput(f"The page must be on {project_domain}.")
    return url


# ---- JSON-LD suggestions -----------------------------------------------------------------


_MD_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_MARK = re.compile(r"[*_`>#|]+")


def _plain(markdown: str) -> str:
    text = _MD_LINK.sub(r"\1", markdown)
    lines = [re.sub(r"^\s*(?:[-+*]|\d+[.)])\s+", "", line) for line in text.splitlines()]
    text = _MD_MARK.sub("", " ".join(lines))
    return re.sub(r"\s+", " ", text).strip()


def faq_pairs(markdown: str) -> List[Tuple[str, str]]:
    """Headings phrased as questions, each with the text under it, verbatim."""
    pairs = []
    for section in _sections.split_sections(markdown):
        question = _plain(section.heading or "")
        if not question.endswith("?"):
            continue
        body = section.text
        if section.heading and body.lstrip().startswith("#"):
            body = body.split("\n", 1)[1] if "\n" in body else ""
        answer = _plain(body)
        if answer:
            pairs.append((question, answer))
        if len(pairs) == MAX_FAQ:
            break
    return pairs


def _site_name(title: str) -> str:
    """'Pricing | Acme' -> 'Acme' is a guess; only the part before a separator is the page name."""
    parts = re.split(r"\s+[|\-–—·:]\s+", title)
    return parts[-1].strip() if len(parts) > 1 else title.strip()


def suggest_schema(url: str, title: str, description: str, existing_types: Sequence[str],
                   markdown: str) -> List[Dict[str, Any]]:
    """JSON-LD blocks for types the page lacks, with only fields read from the page."""
    have = {t.lower() for t in existing_types}
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    is_home = parts.path in ("", "/")
    title = (title or "").strip()
    description = (description or "").strip()
    out: List[Dict[str, Any]] = []

    def block(schema_type: str, why: str, doc: Dict[str, Any]) -> None:
        if schema_type.lower() in have:
            return
        doc = {"@context": "https://schema.org", "@type": schema_type,
               **{k: v for k, v in doc.items() if v}}
        out.append({"type": schema_type, "why": why, "json": json.dumps(doc, indent=2, ensure_ascii=False)})

    if is_home:
        name = _site_name(title) if title else parts.hostname or ""
        block("Organization", "The home page names the organization behind the site.",
              {"name": name, "url": origin + "/", "description": description})
        block("WebSite", "Lets engines connect the site's pages to one name.", {"name": name, "url": origin + "/"})
    else:
        block("WebPage", "Names and describes this page with its own title and meta description.",
              {"name": title, "description": description, "url": url})
    pairs = faq_pairs(markdown)
    if len(pairs) >= 2:
        block("FAQPage", f"The page has {len(pairs)} headings phrased as questions, each with an answer under it.",
              {"mainEntity": [{"@type": "Question", "name": q,
                               "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs]})
    return out


# ---- running an audit --------------------------------------------------------------------


def run_audit(
    conn: sqlite3.Connection,
    account_id: str,
    project_id: str,
    page_url: str,
    *,
    quotas: Mapping[str, int],
    now: datetime,
    resolver: Optional[Callable[..., Any]] = None,
    transport: Optional[Callable[..., Any]] = None,
) -> str:
    """Audit one project page now; stores the report (or the error) and returns its id."""
    project = conn.execute("SELECT * FROM projects WHERE id = ? AND account_id = ?", (project_id, account_id)).fetchone()
    if project is None:
        raise NotFound(project_id)
    url = page_url_for(project["domain"], page_url)
    limit = int(quotas.get(AUDITS_QUOTA, 0))
    if audits_this_month(conn, account_id, now) >= limit:
        raise QuotaExceeded(AUDITS_QUOTA, limit,
                            f"Your plan includes {limit} page audits a month." if limit else
                            "Page audits need an active plan.")

    net = {"resolver": resolver, "transport": transport}
    status, report, schema, error = "ok", None, None, None
    try:
        report = url_audit.audit_url(url, reserve_llm=lambda: False, **net)
        report.pop("rewrite", None)
        if report.get("challenge") is None:
            page = url_audit.guarded_fetch(report["final_url"], deadline=time.monotonic() + PAGE_FETCH_S, **net)
            facts = url_audit.html_to_markdown(page.text, page.url)
            record = url_audit._parse_page(page.url, page.status, page.text)
            types = [t for t in record.get("jsonld_types") or [] if t != url_audit._INVALID_JSONLD]
            schema = suggest_schema(page.url, record.get("title") or facts.first_h1 or "",
                                    record.get("meta_description") or "", types, facts.markdown)
    except url_audit.AuditError as exc:
        status, error = "error", str(exc) or type(exc).__name__
    audit_id = new_id("aud")
    with tx(conn):
        conn.execute(
            """INSERT INTO audits (id, project_id, page_url, status, report, schema, error, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (audit_id, project_id, url, status, json.dumps(report) if report else None,
             json.dumps(schema) if schema is not None else None, error, iso(now)),
        )
    return audit_id


def _decode(row: sqlite3.Row) -> Dict[str, Any]:
    out = dict(row)
    out["report"] = json.loads(out["report"]) if out.get("report") else None
    out["schema"] = json.loads(out["schema"]) if out.get("schema") else []
    return out


def get_audit(conn: sqlite3.Connection, account_id: str, project_id: str, audit_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        """SELECT a.* FROM audits a JOIN projects p ON p.id = a.project_id
           WHERE a.id = ? AND a.project_id = ? AND p.account_id = ?""",
        (audit_id, project_id, account_id),
    ).fetchone()
    return _decode(row) if row else None


def list_audits(conn: sqlite3.Connection, account_id: str, project_id: str) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        """SELECT a.id, a.page_url, a.status, a.error, a.created_at FROM audits a JOIN projects p ON p.id = a.project_id
           WHERE a.project_id = ? AND p.account_id = ? ORDER BY a.created_at DESC, a.rowid DESC LIMIT 50""",
        (project_id, account_id),
    )]


FEATURE_LABELS = {
    "ranking_emphasis": "Ranking emphasis", "user_intent": "User intent alignment",
    "competitive_diff": "Competitive differentiation", "social_proof": "Social proof",
    "narrative": "Compelling narrative", "authority": "Authoritativeness", "usps": "Unique selling points",
    "urgency": "Urgency signals", "scannable": "Scannable format", "factual": "Factual accuracy",
}
CHECK_LABELS = {
    "ai_crawler_access": "AI crawlers allowed in robots.txt", "llms_txt": "llms.txt",
    "json_ld": "JSON-LD structured data", "title": "Title", "meta_description": "Meta description",
    "single_h1": "One H1 heading", "visible_text": "Text visible without JavaScript",
}
