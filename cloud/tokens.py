"""API tokens: one account's credentials for the REST API and the MCP server.

A token is ``egeo_`` followed by 32 random bytes (URL-safe). It is shown once, when it
is created; only its SHA-256 is stored. Revoked tokens stay listed (with
``revoked_at``) and never authenticate again.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .clock import iso
from .db import tx
from .projects import QuotaExceeded
from .security import hash_token, new_id, new_token

TOKEN_PREFIX = "egeo_"
MAX_ACTIVE_TOKENS = 10
NAME_MAX = 60
DEFAULT_NAME = "API token"
MAX_TOKEN_LENGTH = 200
LAST_USED_RESOLUTION = timedelta(minutes=1)

_PUBLIC_COLUMNS = "id, name, created_at, last_used_at, revoked_at"


def _clean_name(name: Optional[str]) -> str:
    return " ".join((name or "").split())[:NAME_MAX] or DEFAULT_NAME


def create_token(conn: sqlite3.Connection, account_id: str, name: str, now: datetime) -> Dict[str, Any]:
    """Create a token. Returns ``{id, name, created_at, token}``; ``token`` is the raw
    value, which is not stored and cannot be shown again.

    Raises :class:`cloud.projects.QuotaExceeded` when the account already has
    ``MAX_ACTIVE_TOKENS`` active tokens.
    """
    clean = _clean_name(name)
    raw = TOKEN_PREFIX + new_token()
    token_id = new_id("tok")
    with tx(conn, immediate=True):
        active = conn.execute(
            "SELECT COUNT(*) FROM api_tokens WHERE account_id = ? AND revoked_at IS NULL", (account_id,)
        ).fetchone()[0]
        if active >= MAX_ACTIVE_TOKENS:
            raise QuotaExceeded(
                "api_tokens", MAX_ACTIVE_TOKENS,
                f"You can have at most {MAX_ACTIVE_TOKENS} active API tokens. Revoke one first.",
            )
        conn.execute(
            "INSERT INTO api_tokens (id, account_id, name, token_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (token_id, account_id, clean, hash_token(raw), iso(now)),
        )
    return {"id": token_id, "name": clean, "created_at": iso(now), "token": raw}


def list_tokens(conn: sqlite3.Connection, account_id: str) -> List[Dict[str, Any]]:
    """The account's tokens, newest first, revoked ones included. Never the hash."""
    rows = conn.execute(
        f"SELECT {_PUBLIC_COLUMNS} FROM api_tokens WHERE account_id = ? ORDER BY created_at DESC, rowid DESC",
        (account_id,),
    ).fetchall()
    return [{**dict(r), "active": r["revoked_at"] is None} for r in rows]


def active_token_count(conn: sqlite3.Connection, account_id: str) -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM api_tokens WHERE account_id = ? AND revoked_at IS NULL", (account_id,)
    ).fetchone()[0])


def revoke_token(conn: sqlite3.Connection, account_id: str, token_id: str, now: datetime) -> bool:
    """Revoke one of the account's tokens. False when it does not exist, belongs to
    another account or was already revoked."""
    cur = conn.execute(
        "UPDATE api_tokens SET revoked_at = ? WHERE id = ? AND account_id = ? AND revoked_at IS NULL",
        (iso(now), token_id, account_id),
    )
    return cur.rowcount == 1


def account_for_token(conn: sqlite3.Connection, raw: Optional[str], now: datetime) -> Optional[sqlite3.Row]:
    """The account a raw token belongs to, or None (unknown, malformed or revoked).

    Records ``last_used_at``, at most once per ``LAST_USED_RESOLUTION``.
    """
    if not raw or not raw.startswith(TOKEN_PREFIX) or len(raw) > MAX_TOKEN_LENGTH:
        return None
    row = conn.execute(
        "SELECT id, account_id, last_used_at FROM api_tokens WHERE token_hash = ? AND revoked_at IS NULL",
        (hash_token(raw),),
    ).fetchone()
    if row is None:
        return None
    cutoff = iso(now - LAST_USED_RESOLUTION)
    if row["last_used_at"] is None or row["last_used_at"] <= cutoff:
        conn.execute(
            "UPDATE api_tokens SET last_used_at = ? WHERE id = ? AND (last_used_at IS NULL OR last_used_at <= ?)",
            (iso(now), row["id"], cutoff),
        )
    return conn.execute("SELECT * FROM accounts WHERE id = ?", (row["account_id"],)).fetchone()
