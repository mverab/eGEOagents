"""Account data export and deletion."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable, Dict, List, Optional

from .db import tx


def _rows(conn: sqlite3.Connection, sql: str, *args: Any) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, args)]


def export_account(conn: sqlite3.Connection, account_id: str) -> Dict[str, Any]:
    """Everything stored for the account, as JSON-ready data. Token hashes are left out."""
    account = conn.execute("SELECT id, email, created_at, last_login_at FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if account is None:
        raise LookupError(account_id)
    projects = _rows(conn, "SELECT * FROM projects WHERE account_id = ? ORDER BY created_at, rowid", account_id)
    for project in projects:
        pid = project["id"]
        project["brand_terms"] = json.loads(project["brand_terms"] or "[]")
        project["competitors"] = _rows(conn, "SELECT id, domain, created_at FROM competitors WHERE project_id = ?", pid)
        project["prompts"] = _rows(conn, "SELECT id, text, created_at FROM prompts WHERE project_id = ?", pid)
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
