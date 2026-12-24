"""Projects: one domain, brand terms, competitors and prompts, within the plan quotas.

Every function takes the account id and only touches that account's rows.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional
from urllib.parse import urlsplit

from .clock import iso
from .db import tx
from .security import new_id

MAX_BRAND_TERMS = 10
MAX_TERM_LENGTH = 60
PROMPT_MIN, PROMPT_MAX = 3, 500
NAME_MAX = 80

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN_RE = re.compile(rf"^(?=.{{1,253}}$)(?:{_LABEL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{1,59}})$")


class InvalidInput(ValueError):
    pass


class NotFound(LookupError):
    """The project does not exist or belongs to another account."""


class QuotaExceeded(Exception):
    def __init__(self, what: str, limit: int, message: str) -> None:
        super().__init__(message)
        self.what, self.limit, self.message = what, limit, message


def clean_domain(value: str) -> str:
    """``https://www.Example.com/pricing`` → ``example.com``. Raises InvalidInput."""
    raw = (value or "").strip().lower()
    if not raw:
        raise InvalidInput("Enter a domain, for example example.com.")
    host = urlsplit(raw if "://" in raw else "//" + raw).hostname or ""
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise InvalidInput(f"{value!r} is not a valid domain.") from None
    if not _DOMAIN_RE.match(host):
        raise InvalidInput(f"{value.strip()!r} is not a valid domain.")
    return host


def parse_brand_terms(value: str) -> List[str]:
    terms: List[str] = []
    for part in (value or "").split(","):
        term = " ".join(part.split())
        if term and term.lower() not in (t.lower() for t in terms):
            if len(term) > MAX_TERM_LENGTH:
                raise InvalidInput(f"Brand terms can be at most {MAX_TERM_LENGTH} characters.")
            terms.append(term)
    if len(terms) > MAX_BRAND_TERMS:
        raise InvalidInput(f"Use at most {MAX_BRAND_TERMS} brand terms.")
    return terms


def parse_prompts(value: str) -> List[str]:
    """One prompt per line; blank lines and repeats are dropped."""
    prompts: List[str] = []
    for line in (value or "").splitlines():
        text = " ".join(line.split())
        if not text:
            continue
        if not PROMPT_MIN <= len(text) <= PROMPT_MAX:
            raise InvalidInput(f"Each prompt needs {PROMPT_MIN} to {PROMPT_MAX} characters.")
        if text not in prompts:
            prompts.append(text)
    return prompts


def _count(conn: sqlite3.Connection, sql: str, *args: Any) -> int:
    return int(conn.execute(sql, args).fetchone()[0])


def create_project(
    conn: sqlite3.Connection,
    account_id: str,
    *,
    name: str,
    domain: str,
    brand_terms: str,
    quotas: Mapping[str, int],
    now: datetime,
) -> str:
    domain = clean_domain(domain)
    terms = parse_brand_terms(brand_terms)
    name = " ".join((name or "").split())[:NAME_MAX] or domain
    with tx(conn, immediate=True):
        limit = int(quotas.get("projects", 0))
        if _count(conn, "SELECT COUNT(*) FROM projects WHERE account_id = ?", account_id) >= limit:
            raise QuotaExceeded("projects", limit, f"Your plan allows {limit} project{'s' if limit != 1 else ''}.")
        project_id = new_id("prj")
        conn.execute(
            "INSERT INTO projects (id, account_id, name, domain, brand_terms, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, account_id, name, domain, json.dumps(terms), iso(now)),
        )
    return project_id


def list_projects(conn: sqlite3.Connection, account_id: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """SELECT p.*,
                  (SELECT COUNT(*) FROM prompts q WHERE q.project_id = p.id) AS prompt_count,
                  (SELECT COUNT(*) FROM competitors c WHERE c.project_id = p.id) AS competitor_count
           FROM projects p WHERE p.account_id = ? ORDER BY p.created_at, p.rowid""",
        (account_id,),
    ).fetchall()
    return [_project_dict(r) for r in rows]


def get_project(conn: sqlite3.Connection, account_id: str, project_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM projects WHERE id = ? AND account_id = ?", (project_id, account_id)
    ).fetchone()
    if row is None:
        return None
    project = _project_dict(row)
    project["competitors"] = [
        dict(r)
        for r in conn.execute(
            "SELECT id, domain, created_at FROM competitors WHERE project_id = ? ORDER BY created_at, domain",
            (project_id,),
        )
    ]
    project["prompts"] = [
        dict(r)
        for r in conn.execute(
            "SELECT id, text, created_at FROM prompts WHERE project_id = ? ORDER BY created_at, rowid", (project_id,)
        )
    ]
    return project


def _project_dict(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    data["brand_terms"] = json.loads(data.get("brand_terms") or "[]")
    return data


def _require_project(conn: sqlite3.Connection, account_id: str, project_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM projects WHERE id = ? AND account_id = ?", (project_id, account_id)
    ).fetchone()
    if row is None:
        raise NotFound(project_id)
    return row


def update_project(
    conn: sqlite3.Connection, account_id: str, project_id: str, *, name: str, brand_terms: str
) -> None:
    project = _require_project(conn, account_id, project_id)
    terms = parse_brand_terms(brand_terms)
    name = " ".join((name or "").split())[:NAME_MAX] or project["domain"]
    conn.execute(
        "UPDATE projects SET name = ?, brand_terms = ? WHERE id = ?", (name, json.dumps(terms), project_id)
    )


def delete_project(conn: sqlite3.Connection, account_id: str, project_id: str) -> bool:
    cur = conn.execute("DELETE FROM projects WHERE id = ? AND account_id = ?", (project_id, account_id))
    return cur.rowcount == 1


def add_competitor(
    conn: sqlite3.Connection,
    account_id: str,
    project_id: str,
    domain: str,
    *,
    quotas: Mapping[str, int],
    now: datetime,
) -> str:
    domain = clean_domain(domain)
    with tx(conn, immediate=True):
        project = _require_project(conn, account_id, project_id)
        if domain == project["domain"]:
            raise InvalidInput("A competitor cannot be the project's own domain.")
        if conn.execute(
            "SELECT 1 FROM competitors WHERE project_id = ? AND domain = ?", (project_id, domain)
        ).fetchone():
            raise InvalidInput(f"{domain} is already a competitor.")
        limit = int(quotas.get("competitors_per_project", 0))
        if _count(conn, "SELECT COUNT(*) FROM competitors WHERE project_id = ?", project_id) >= limit:
            raise QuotaExceeded("competitors", limit, f"Your plan allows {limit} competitors per project.")
        competitor_id = new_id("cmp")
        conn.execute(
            "INSERT INTO competitors (id, project_id, domain, created_at) VALUES (?, ?, ?, ?)",
            (competitor_id, project_id, domain, iso(now)),
        )
    return competitor_id


def remove_competitor(conn: sqlite3.Connection, account_id: str, project_id: str, competitor_id: str) -> bool:
    _require_project(conn, account_id, project_id)
    cur = conn.execute("DELETE FROM competitors WHERE id = ? AND project_id = ?", (competitor_id, project_id))
    return cur.rowcount == 1


def add_prompts(
    conn: sqlite3.Connection,
    account_id: str,
    project_id: str,
    texts: Iterable[str],
    *,
    quotas: Mapping[str, int],
    now: datetime,
) -> int:
    """Add prompts; all or none. Returns how many were new."""
    with tx(conn, immediate=True):
        _require_project(conn, account_id, project_id)
        existing = {
            r[0] for r in conn.execute("SELECT text FROM prompts WHERE project_id = ?", (project_id,))
        }
        new = [t for t in texts if t not in existing]
        if not new:
            return 0
        limit = int(quotas.get("prompts", 0))
        used = _count(
            conn,
            "SELECT COUNT(*) FROM prompts q JOIN projects p ON p.id = q.project_id WHERE p.account_id = ?",
            account_id,
        )
        if used + len(new) > limit:
            raise QuotaExceeded(
                "prompts",
                limit,
                f"Your plan allows {limit} prompts in total across projects; you have {used}, "
                f"so you can add {max(limit - used, 0)} more.",
            )
        for text in new:
            conn.execute(
                "INSERT INTO prompts (id, project_id, text, created_at) VALUES (?, ?, ?, ?)",
                (new_id("prm"), project_id, text, iso(now)),
            )
    return len(new)


def remove_prompt(conn: sqlite3.Connection, account_id: str, project_id: str, prompt_id: str) -> bool:
    _require_project(conn, account_id, project_id)
    cur = conn.execute("DELETE FROM prompts WHERE id = ? AND project_id = ?", (prompt_id, project_id))
    return cur.rowcount == 1


def usage_summary(conn: sqlite3.Connection, account_id: str) -> Dict[str, int]:
    return {
        "projects": _count(conn, "SELECT COUNT(*) FROM projects WHERE account_id = ?", account_id),
        "prompts": _count(
            conn,
            "SELECT COUNT(*) FROM prompts q JOIN projects p ON p.id = q.project_id WHERE p.account_id = ?",
            account_id,
        ),
    }
