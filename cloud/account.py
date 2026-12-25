"""Account data export and deletion."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable, Dict, List, Optional

from .db import tx


def _rows(conn: sqlite3.Connection, sql: str, *args: Any) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, args)]


def export_project(conn: sqlite3.Connection, project: Dict[str, Any]) -> Dict[str, Any]:
    """One project with its competitors, prompts, runs (answers and domains), fixes and audits."""
    pid = project["id"]
    project = dict(project)
    project["brand_terms"] = json.loads(project["brand_terms"] or "[]")
    project["competitors"] = _rows(
        conn, "SELECT id, domain, created_at FROM competitors WHERE project_id = ? ORDER BY domain", pid)
    project["prompts"] = _rows(
        conn, "SELECT id, text, created_at FROM prompts WHERE project_id = ? ORDER BY created_at, rowid", pid)
    runs = _rows(conn, "SELECT * FROM runs WHERE project_id = ? ORDER BY created_at, rowid", pid)
    for run in runs:
        answers = _rows(conn, "SELECT * FROM answers WHERE run_id = ? ORDER BY created_at, rowid", run["id"])
        for answer in answers:
            answer["cited_urls"] = json.loads(answer["cited_urls"] or "[]")
            answer["domains"] = _rows(
                conn,
                "SELECT domain, is_project, cited, first_position, mentioned FROM answer_domains WHERE answer_id = ?",
                answer["id"],
            )
        run["answers"] = answers
    project["runs"] = runs
    fixes = _rows(conn, "SELECT * FROM fixes WHERE project_id = ? ORDER BY created_at, rowid", pid)
    for fix in fixes:
        for key in ("sources", "violations", "report"):
            fix[key] = json.loads(fix[key]) if fix.get(key) else None
    project["fixes"] = fixes
    audits = _rows(conn, "SELECT * FROM audits WHERE project_id = ? ORDER BY created_at, rowid", pid)
    for audit in audits:
        for key in ("report", "schema"):
            audit[key] = json.loads(audit[key]) if audit.get(key) else None
    project["audits"] = audits
    return project


CSV_COLUMNS = ("run_started", "run_kind", "engine", "prompt", "status", "error", "project_cited",
               "project_position", "project_mentioned", "competitors_cited", "cited_urls")


def project_csv(conn: sqlite3.Connection, project_id: str) -> str:
    """One row per answer of every finished run; a missing answer has status 'missing' and
    empty citation columns, never 'not cited'."""
    import csv
    import io

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for a in conn.execute(
        """SELECT r.created_at AS run_started, r.kind, a.id, a.engine, q.text AS prompt, a.status, a.error, a.cited_urls
           FROM answers a JOIN runs r ON r.id = a.run_id JOIN prompts q ON q.id = a.prompt_id
           WHERE r.project_id = ? AND r.status = 'done' ORDER BY r.created_at, r.rowid, q.created_at, q.rowid, a.engine""",
        (project_id,),
    ):
        domains = conn.execute(
            "SELECT domain, is_project, cited, first_position, mentioned FROM answer_domains WHERE answer_id = ? ORDER BY domain",
            (a["id"],)).fetchall()
        mine = next((d for d in domains if d["is_project"]), None)
        ok = a["status"] == "ok"
        writer.writerow([
            a["run_started"], a["kind"], a["engine"], a["prompt"], a["status"], a["error"] or "",
            ("yes" if mine and mine["cited"] else "no") if ok else "",
            (mine["first_position"] or "") if ok and mine else "",
            ("yes" if mine and mine["mentioned"] else "no") if ok else "",
            " ".join(d["domain"] for d in domains if not d["is_project"] and d["cited"]) if ok else "",
            " ".join(json.loads(a["cited_urls"] or "[]")),
        ])
    return buf.getvalue()


def export_account(conn: sqlite3.Connection, account_id: str) -> Dict[str, Any]:
    """Everything stored for the account, as JSON-ready data. Token hashes are left out."""
    account = conn.execute("SELECT id, email, created_at, last_login_at FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if account is None:
        raise LookupError(account_id)
    projects = [export_project(conn, p) for p in conn.execute(
        "SELECT * FROM projects WHERE account_id = ? ORDER BY created_at, rowid", (account_id,))]
    subscription = conn.execute(
        "SELECT status, current_period_end, past_due_since, updated_at FROM subscriptions WHERE account_id = ?",
        (account_id,),
    ).fetchone()
    tokens = _rows(
        conn, "SELECT id, name, created_at, last_used_at, revoked_at FROM api_tokens WHERE account_id = ?", account_id
    )
    return {
        "account": dict(account),
        "subscription": dict(subscription) if subscription else None,
        "api_tokens": tokens,
        "projects": projects,
    }


def delete_account(
    conn: sqlite3.Connection,
    account_id: str,
    *,
    cancel_subscription: Optional[Callable[[str], None]] = None,
) -> bool:
    """Cancel the Stripe subscription (when one exists and a canceller is given), then
    remove the account; projects, runs, sessions and tokens go with it (ON DELETE CASCADE)."""
    sub = conn.execute("SELECT subscription_id, status FROM subscriptions WHERE account_id = ?", (account_id,)).fetchone()
    if sub and cancel_subscription and sub["status"] not in ("canceled",):
        cancel_subscription(sub["subscription_id"])
    with tx(conn, immediate=True):
        cur = conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    return cur.rowcount == 1
