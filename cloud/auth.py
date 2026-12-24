"""Email-link sign-in and sessions. No passwords; tokens are stored hashed."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, Tuple

from .clock import iso
from .db import tx
from .security import hash_token, new_id, new_token

LOGIN_TTL = timedelta(minutes=15)
SESSION_TTL = timedelta(days=30)
MAX_LINKS_PER_HOUR = 5

_EMAIL_RE = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+$")


class TooManyRequests(Exception):
    """Too many sign-in links were requested for one address in the last hour."""


def normalize_email(value: str) -> Optional[str]:
    email = (value or "").strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        return None
    return email


def safe_next_path(value: Optional[str]) -> Optional[str]:
    """Keep only same-site relative paths, so a link cannot redirect elsewhere."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return None
    if any(ord(ch) < 32 for ch in value) or len(value) > 500:
        return None
    return value


def create_login_token(conn: sqlite3.Connection, email: str, now: datetime, next_path: Optional[str] = None) -> str:
    """Store a new single-use link token for ``email`` and return the raw token."""
    with tx(conn, immediate=True):
        conn.execute("DELETE FROM login_tokens WHERE expires_at < ?", (iso(now - timedelta(days=1)),))
        recent = conn.execute(
            "SELECT COUNT(*) FROM login_tokens WHERE email = ? AND created_at > ?",
            (email, iso(now - timedelta(hours=1))),
        ).fetchone()[0]
        if recent >= MAX_LINKS_PER_HOUR:
            raise TooManyRequests(email)
        raw = new_token()
        conn.execute(
            "INSERT INTO login_tokens (token_hash, email, next_path, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            (hash_token(raw), email, safe_next_path(next_path), iso(now), iso(now + LOGIN_TTL)),
        )
    return raw


def login_token_is_valid(conn: sqlite3.Connection, raw: str, now: datetime) -> bool:
    row = conn.execute(
        "SELECT 1 FROM login_tokens WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
        (hash_token(raw or ""), iso(now)),
    ).fetchone()
    return row is not None


def consume_login_token(conn: sqlite3.Connection, raw: str, now: datetime) -> Optional[Tuple[str, Optional[str]]]:
    """Use a link token once. Returns ``(account_id, next_path)``, creating the account
    on first sign-in, or ``None`` when the token is unknown, used or expired."""
    token_hash = hash_token(raw or "")
    with tx(conn, immediate=True):
        cur = conn.execute(
            "UPDATE login_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
            (iso(now), token_hash, iso(now)),
        )
        if cur.rowcount != 1:
            return None
        row = conn.execute("SELECT email, next_path FROM login_tokens WHERE token_hash = ?", (token_hash,)).fetchone()
        account = conn.execute("SELECT id FROM accounts WHERE email = ?", (row["email"],)).fetchone()
        if account is None:
            account_id = new_id("acc")
            conn.execute(
                "INSERT INTO accounts (id, email, created_at, last_login_at) VALUES (?, ?, ?, ?)",
                (account_id, row["email"], iso(now), iso(now)),
            )
        else:
            account_id = account["id"]
            conn.execute("UPDATE accounts SET last_login_at = ? WHERE id = ?", (iso(now), account_id))
    return account_id, row["next_path"]


def create_session(conn: sqlite3.Connection, account_id: str, now: datetime) -> str:
    raw = new_token()
    with tx(conn):
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(now),))
        conn.execute(
            "INSERT INTO sessions (token_hash, account_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (hash_token(raw), account_id, iso(now), iso(now + SESSION_TTL)),
        )
    return raw


def account_for_session(conn: sqlite3.Connection, raw: Optional[str], now: datetime) -> Optional[sqlite3.Row]:
    if not raw:
        return None
    return conn.execute(
        "SELECT a.* FROM sessions s JOIN accounts a ON a.id = s.account_id WHERE s.token_hash = ? AND s.expires_at > ?",
        (hash_token(raw), iso(now)),
    ).fetchone()


def delete_session(conn: sqlite3.Connection, raw: Optional[str]) -> None:
    if raw:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(raw),))
