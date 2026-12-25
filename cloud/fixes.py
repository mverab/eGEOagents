"""Fixes: a section rewrite of one project page for one prompt the project is not cited for.

The rewrite goes through section-mode ``fix-gaps`` (``egeo.gaps._section_page``): it picks
the page section that answers the prompt worst against the pages the engines cited, rewrites
it, and checks it with the deterministic fidelity rules and the fidelity judge. When the rules
fail, the rewriter gets one repair attempt with the violations; a rewrite that still fails is
withheld with its violations and never offered (spec "Fixes Pass The Fidelity Gate").

Pages are fetched through the URL audit's SSRF guard.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from .clock import Clock, iso, parse_iso, utcnow
from .db import tx
from .extract import domain_matches, normalize_domain
from .metrics import compare_windows
from .projects import InvalidInput, NotFound, QuotaExceeded
from .runtime import load_analyses
from .security import new_id

log = logging.getLogger("egeo.cloud.fixes")

MAX_SOURCES = 6
FETCH_SECONDS = 20.0
REWRITE_COST_USD = 0.01  # estimate per rewriter call (llm_client reports no usage)
OFFERED, WITHHELD, NO_FIX, ERROR = "rewritten", "withheld", "no_fix", "error"
FINAL_STATUSES = (OFFERED, WITHHELD, NO_FIX, ERROR)

REPAIR_NOTE = (
    "Your previous rewrite of this section was rejected by an automatic fidelity check. Violations "
    "(`link_removed:X` / `number_removed:X`: X is in the original and missing from your rewrite; "
    "`link_added` / `number_added`: you introduced it; `too_short`: you cut more than 20% of the words; "
    "`table_rows_decreased` / `code_block_changed`: a table or code block was altered; `heading_changed`: "
    "keep the heading line exactly; `claim_added:X`: you added a promotional, absolute or urgency claim "
    "such as X that the original does not make, so remove it):\n{violations}\n\n"
    "Rewrite the section again from the original. Fix every violation and follow all the rules.\n\n"
    "Previous rejected rewrite, for reference only:\n{previous}\n"
)


def fixes_available(env: Mapping[str, str]) -> bool:
    """Fixes need the fidelity judge (TypeSafe) and the rewriter (OpenAI-compatible) keys,
    or ``GEO_EVAL_MOCK`` for an offline demo."""
    if (env.get("GEO_EVAL_MOCK") or "").strip().lower() in {"1", "true", "yes"}:
        return True
    return bool((env.get("TYPESAFE_API_KEY") or "").strip() and (env.get("OPENAI_API_KEY") or "").strip())


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def fixes_this_month(conn: sqlite3.Connection, account_id: str, now: datetime) -> int:
    """Fixes counted against the monthly quota: every request except infrastructure errors."""
    return int(conn.execute(
        """SELECT COUNT(*) FROM fixes f JOIN projects p ON p.id = f.project_id
           WHERE p.account_id = ? AND f.created_at >= ? AND f.status != 'error'""",
        (account_id, iso(_month_start(now))),
    ).fetchone()[0])


# ---- candidates and requests -------------------------------------------------------------


def candidates(conn: sqlite3.Connection, project: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Prompts with at least one answer in the latest finished run that cites other pages
    but not the project. ``missing_on`` lists those engines; ``sources`` are the URLs those
    answers cite (the pages a fix is compared with). Prompts missing on more engines first."""
    from .dashboard import engine_label, engine_order

    latest = conn.execute(
        "SELECT id FROM runs WHERE project_id = ? AND status = 'done' ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (project["id"],),
    ).fetchone()
    if latest is None:
        return []
    by_prompt: Dict[str, Dict[str, Any]] = {}
    for a in conn.execute(
        """SELECT a.prompt_id, q.text, a.engine, a.cited_urls,
                  COALESCE((SELECT d.cited FROM answer_domains d WHERE d.answer_id = a.id AND d.is_project = 1), 0) AS cited
           FROM answers a JOIN prompts q ON q.id = a.prompt_id
           WHERE a.run_id = ? AND a.status = 'ok' ORDER BY q.created_at, q.rowid""",
        (latest["id"],),
    ):
        if a["cited"]:
            continue
        others = [u for u in json.loads(a["cited_urls"] or "[]")
                  if normalize_domain(u) and not domain_matches(normalize_domain(u), project["domain"])]
        if not others:
            continue
        entry = by_prompt.setdefault(a["prompt_id"], {"prompt_id": a["prompt_id"], "prompt": a["text"],
                                                       "engines": [], "sources": []})
        entry["engines"].append(a["engine"])
        entry["sources"].extend(u for u in others if u not in entry["sources"])
    found = []
    for e in by_prompt.values():
        engines = sorted(e.pop("engines"), key=engine_order)
        found.append(dict(e, missing_on=[engine_label(x) for x in engines], sources=e["sources"][:MAX_SOURCES]))
    found.sort(key=lambda e: -len(e["missing_on"]))  # stable: prompt order within a tie
    return found


def request_fix(
    conn: sqlite3.Connection,
    account_id: str,
    project_id: str,
    prompt_id: str,
    page_url: str,
    *,
    quotas: Mapping[str, int],
    now: datetime,
) -> str:
    with tx(conn, immediate=True):
        project = conn.execute(
            "SELECT * FROM projects WHERE id = ? AND account_id = ?", (project_id, account_id)
        ).fetchone()
        if project is None:
            raise NotFound(project_id)
        url = (page_url or "").strip()
        if not url.startswith(("https://", "http://")):
            url = "https://" + url
        host = normalize_domain(url)
        if not host or not domain_matches(host, project["domain"]):
            raise InvalidInput(f"The page must be on {project['domain']}.")
        match = next((c for c in candidates(conn, project) if c["prompt_id"] == prompt_id), None)
        if match is None:
            raise InvalidInput("Fixes are for prompts where an engine cites other pages and not yours, in the latest run.")
        limit = int(quotas.get("fixes_per_month", 0))
        if fixes_this_month(conn, account_id, now) >= limit:
            raise QuotaExceeded("fixes", limit, f"Your plan allows {limit} fixes a month.")
        fix_id = new_id("fix")
        conn.execute(
            """INSERT INTO fixes (id, project_id, prompt_id, page_url, sources, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'queued', ?)""",
            (fix_id, project_id, prompt_id, url, json.dumps(match["sources"]), iso(now)),
        )
    return fix_id


def mark_deployed(conn: sqlite3.Connection, account_id: str, project_id: str, fix_id: str, now: datetime) -> None:
    cur = conn.execute(
        """UPDATE fixes SET deployed_at = ? WHERE id = ? AND project_id = ? AND status = 'rewritten'
             AND deployed_at IS NULL AND project_id IN (SELECT id FROM projects WHERE account_id = ?)""",
        (iso(now), fix_id, project_id, account_id),
    )
    if cur.rowcount != 1:
        raise NotFound(fix_id)


def get_fix(conn: sqlite3.Connection, account_id: str, project_id: str, fix_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        """SELECT f.*, q.text AS prompt FROM fixes f JOIN projects p ON p.id = f.project_id
           JOIN prompts q ON q.id = f.prompt_id
           WHERE f.id = ? AND f.project_id = ? AND p.account_id = ?""",
        (fix_id, project_id, account_id),
    ).fetchone()
    if row is None:
        return None
    fix = dict(row)
    for key in ("sources", "violations", "report"):
        fix[key] = json.loads(fix[key] or ("[]" if key != "report" else "{}"))
    return fix


def list_fixes(conn: sqlite3.Connection, account_id: str, project_id: str) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        """SELECT f.id, f.status, f.outcome, f.page_url, f.created_at, f.deployed_at, q.text AS prompt
           FROM fixes f JOIN projects p ON p.id = f.project_id JOIN prompts q ON q.id = f.prompt_id
           WHERE f.project_id = ? AND p.account_id = ? ORDER BY f.created_at DESC, f.rowid DESC""",
        (project_id, account_id),
    )]


def remeasure(conn: sqlite3.Connection, fix: Mapping[str, Any], domain: str) -> Optional[Any]:
    """Observational before/after comparison of the prompt's visibility around the deploy date."""
    if not fix.get("deployed_at"):
        return None
    before = load_analyses(conn, fix["project_id"], prompt_id=fix["prompt_id"], until=fix["deployed_at"])
    after = load_analyses(conn, fix["project_id"], prompt_id=fix["prompt_id"], since=fix["deployed_at"])
    return compare_windows(before, after, domain)


# ---- processing ---------------------------------------------------------------------------


def guarded_fetcher(url: str) -> Tuple[int, str, str]:
    """``egeo.sources`` fetcher contract over the URL audit's SSRF guard."""
    from egeo import url_audit

    result = url_audit.guarded_fetch(url, deadline=time.monotonic() + FETCH_SECONDS)
    return result.status, result.content_type, result.text


def make_rewrite_fn(model: str, client: Any, captured: Dict[str, Any]) -> Callable[[str, str, str], str]:
    """Section rewriter with one repair attempt when the fidelity rules fail."""
    from egeo import fidelity, section_rewriter

    def rewrite(query: str, text: str, title: str) -> str:
        captured.update(original=text, attempts=1, first_violations=[])
        first = section_rewriter.rewrite_section(query, text, page_title=title, model=model, client=client)
        if first == text:
            captured["rewritten"] = first
            return first
        check = fidelity.check_fidelity(text, first)
        if check.passed:
            captured["rewritten"] = first
            return first
        system, user = section_rewriter.render_prompts(query, text, title)
        user += "\n\n" + REPAIR_NOTE.format(violations="\n".join(f"- {v}" for v in check.violations), previous=first)
        raw = client.chat_text(model=model, system=system, user=user,
                               temperature=section_rewriter.REWRITE_TEMPERATURE)
        second = section_rewriter.clean_output(raw, text)
        captured.update(attempts=2, rewritten=second, first_violations=list(check.violations))
        return second

    return rewrite


def _page_markdown(url: str, fetcher: Callable[[str], Tuple[int, str, str]]) -> Tuple[str, str]:
    from egeo import url_audit

    status, content_type, html = fetcher(url)
    if status != 200 or "html" not in (content_type or ""):
        raise ValueError(f"the page returned HTTP {status} ({content_type or 'no content type'})")
    facts = url_audit.html_to_markdown(html, url)
    if not facts.markdown.strip():
        raise ValueError("the page has no readable text")
    title = facts.first_h1 or normalize_domain(url)
    body = facts.markdown if facts.markdown.lstrip().startswith("# ") else f"# {title}\n\n{facts.markdown}"
    return title, body


def process_fix(
    conn: sqlite3.Connection,
    fix_id: str,
    *,
    env: Mapping[str, str],
    clock: Clock = utcnow,
    fetcher: Callable[[str], Tuple[int, str, str]] = guarded_fetcher,
    llm: Any = None,
    jev_client: Any = None,
) -> str:
    from egeo import gaps, jev, sources

    with tx(conn, immediate=True):
        row = conn.execute(
            """SELECT f.*, q.text AS prompt, p.domain, p.account_id FROM fixes f
               JOIN prompts q ON q.id = f.prompt_id JOIN projects p ON p.id = f.project_id
               WHERE f.id = ? AND f.status = 'queued'""",
            (fix_id,),
        ).fetchone()
        if row is None:
            return "gone"
        conn.execute("UPDATE fixes SET status = 'running' WHERE id = ?", (fix_id,))

    mock = (env.get("GEO_EVAL_MOCK") or "").strip().lower() in {"1", "true", "yes"}
    captured: Dict[str, Any] = {}
    report: Dict[str, Any] = {}
    status, outcome, violations = ERROR, None, []
    cost = 0.0
    try:
        if llm is None:
            import llm_client
            llm = llm_client.get_client()
        if jev_client is None:
            jev_client = jev.make_client(mock=mock)
        title, body = _page_markdown(row["page_url"], fetcher)
        with tempfile.TemporaryDirectory() as tmp:
            page_file = Path(tmp) / "page.md"
            page_file.write_text(body, encoding="utf-8")
            plan = gaps.PagePlan(page_id=fix_id, source=page_file, query=row["prompt"],
                                 sources=json.loads(row["sources"] or "[]"))

            def fetch_fn(values: Sequence[str], *, exclude_domain: str, limit: int) -> Any:
                return sources.fetch_sources(values, exclude_domain=exclude_domain, limit=limit, fetcher=fetcher)

            result = gaps._section_page(
                plan, out_dir=Path(tmp) / "out", jev_client=jev_client,
                rewrite_fn=make_rewrite_fn(env.get("REWRITER_MODEL", "gpt-4o"), llm, captured),
                fetch_fn=fetch_fn, exclude_domain=row["domain"], max_sources=MAX_SOURCES,
            )
        outcome = result.get("status")
        report = {k: result.get(k) for k in ("diagnosis", "fidelity", "verification", "sources", "offpage", "reasons")}
        fidelity_rules = (result.get("fidelity") or {}).get("rules") or {}
        violations = list(fidelity_rules.get("violations") or [])
        if outcome == "rewritten":
            status = OFFERED
        elif outcome in ("rejected_fidelity_rules", "rejected_fidelity_judge"):
            status = WITHHELD
        elif outcome in ("rewriter_error", "jev_error"):
            status = ERROR
        else:
            status = NO_FIX
        cost = float(getattr(jev_client, "totals", {}).get("cost_usd", 0.0) or 0.0)
        cost += REWRITE_COST_USD * int(captured.get("attempts", 0))
    except Exception as exc:  # noqa: BLE001 - fetch or provider failure: store it, do not crash the worker
        log.warning("fix %s failed: %s", fix_id, exc)
        outcome, report = "error", {"reasons": [f"{type(exc).__name__}: {exc}"[:300]]}

    target = ((report.get("diagnosis") or {}).get("target_section") or {})
    now = clock()
    with tx(conn, immediate=True):
        conn.execute(
            """UPDATE fixes SET status = ?, outcome = ?, section_heading = ?, original_text = ?, rewritten_text = ?,
                   attempts = ?, violations = ?, report = ?, cost_usd = ?, finished_at = ? WHERE id = ?""",
            (status, outcome, target.get("heading"), captured.get("original"),
             captured.get("rewritten") if status == OFFERED else None,  # a withheld rewrite is never kept
             int(captured.get("attempts", 0)), json.dumps(violations), json.dumps(report, default=str),
             cost, iso(now), fix_id),
        )
        conn.execute("INSERT INTO usage (account_id, kind, cost_usd, created_at) VALUES (?, 'fix', ?, ?)",
                     (row["account_id"], cost, iso(now)))
    return status


def process_pending(conn: sqlite3.Connection, **kwargs: Any) -> Dict[str, str]:
    conn.execute(
        "UPDATE fixes SET status = 'error', outcome = 'interrupted' WHERE status = 'running' AND created_at < ?",
        (iso(kwargs.get("clock", utcnow)() - timedelta(hours=2)),),
    )
    return {r["id"]: process_fix(conn, r["id"], **kwargs) for r in conn.execute(
        "SELECT id FROM fixes WHERE status = 'queued' ORDER BY created_at, rowid").fetchall()}
