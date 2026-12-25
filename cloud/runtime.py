"""Wiring between the modules: subscription storage, quota and access providers,
answers loaded back as analyses, and the worker process.

Kept apart from ``app.py`` and ``worker.py`` so both use the same rules.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import billing
from .clock import Clock, iso, utcnow
from .extract import AnswerAnalysis, DomainResult, analyze_answer
from .settings import Settings

log = logging.getLogger("egeo.cloud.runtime")


# ---- subscriptions ----------------------------------------------------------------------


def load_subscription(conn: sqlite3.Connection, account_id: str) -> Optional[billing.SubscriptionState]:
    row = conn.execute("SELECT * FROM subscriptions WHERE account_id = ?", (account_id,)).fetchone()
    return _state(row)


def find_subscription(
    conn: sqlite3.Connection, refs: billing.EventRefs
) -> Optional[billing.SubscriptionState]:
    """Current state for a webhook: by account, else subscription, else customer id."""
    if refs.account_id:
        state = load_subscription(conn, refs.account_id)
        if state is not None:
            return state
    for column, value in (("subscription_id", refs.subscription_id), ("customer_id", refs.customer_id)):
        if value:
            row = conn.execute(f"SELECT * FROM subscriptions WHERE {column} = ?", (value,)).fetchone()
            if row is not None:
                return _state(row)
    return None


def save_subscription(conn: sqlite3.Connection, state: billing.SubscriptionState, now: datetime) -> bool:
    """Upsert the state. Returns False when the account no longer exists."""
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (state.account_id,)).fetchone() is None:
        return False
    conn.execute(
        """INSERT INTO subscriptions (account_id, customer_id, subscription_id, status, current_period_end,
                                      past_due_since, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (account_id) DO UPDATE SET customer_id = excluded.customer_id,
             subscription_id = excluded.subscription_id, status = excluded.status,
             current_period_end = excluded.current_period_end, past_due_since = excluded.past_due_since,
             updated_at = excluded.updated_at""",
        (state.account_id, state.customer_id, state.subscription_id, state.status, state.current_period_end,
         state.past_due_since, iso(now)),
    )
    return True


def _state(row: Optional[sqlite3.Row]) -> Optional[billing.SubscriptionState]:
    if row is None:
        return None
    return billing.SubscriptionState(
        account_id=row["account_id"], customer_id=row["customer_id"], subscription_id=row["subscription_id"],
        status=row["status"], current_period_end=row["current_period_end"], past_due_since=row["past_due_since"],
    )


def access_rules(
    settings: Settings, clock: Clock = utcnow
) -> Tuple[Callable[[sqlite3.Connection, str], Mapping[str, int]], Callable[[sqlite3.Connection, str], bool]]:
    """``(quotas_for, tracking_allowed)`` for an account, from its stored subscription."""

    def quotas_for(conn: sqlite3.Connection, account_id: str) -> Mapping[str, int]:
        return billing.quotas_for(load_subscription(conn, account_id), settings.billing_enabled, now=iso(clock()))

    def tracking_allowed(conn: sqlite3.Connection, account_id: str) -> bool:
        return billing.tracking_allowed(
            load_subscription(conn, account_id), now=iso(clock()), billing_enabled=settings.billing_enabled
        )

    return quotas_for, tracking_allowed


# ---- analyses ----------------------------------------------------------------------------


def domain_rows(analysis: AnswerAnalysis) -> Iterable[Tuple[str, bool, bool, Optional[int], bool]]:
    """Rows for ``answer_domains`` (the worker's storage format)."""
    for result in analysis.results:
        yield result.domain, result.is_project, result.cited, result.first_position, result.mentioned


def load_analyses(
    conn: sqlite3.Connection,
    project_id: str,
    *,
    since: Optional[str] = None,
    until: Optional[str] = None,
    engine: Optional[str] = None,
    prompt_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> List[AnswerAnalysis]:
    """Stored answers of a project's finished runs, rebuilt as analyses (missing ones included)."""
    project = conn.execute("SELECT domain FROM projects WHERE id = ?", (project_id,)).fetchone()
    if project is None:
        return []
    where = ["r.project_id = ?", "r.status = 'done'"]
    args: List[Any] = [project_id]
    for clause, value in (("a.created_at >= ?", since), ("a.created_at < ?", until),
                          ("a.engine = ?", engine), ("a.prompt_id = ?", prompt_id), ("a.run_id = ?", run_id)):
        if value is not None:
            where.append(clause)
            args.append(value)
    rows = conn.execute(
        f"""SELECT a.id, a.engine, a.status, a.error, a.cited_urls, q.text AS prompt
            FROM answers a JOIN runs r ON r.id = a.run_id JOIN prompts q ON q.id = a.prompt_id
            WHERE {' AND '.join(where)} ORDER BY a.created_at, a.rowid""",
        args,
    ).fetchall()
    results: Dict[str, List[DomainResult]] = {}
    if rows:
        marks = ",".join("?" for _ in rows)
        for d in conn.execute(
            f"SELECT * FROM answer_domains WHERE answer_id IN ({marks}) ORDER BY is_project DESC, domain",
            [r["id"] for r in rows],
        ):
            results.setdefault(d["answer_id"], []).append(DomainResult(
                domain=d["domain"], is_project=bool(d["is_project"]), cited=bool(d["cited"]),
                first_position=d["first_position"], mentioned=bool(d["mentioned"]),
            ))
    analyses = []
    for r in rows:
        missing = r["status"] != "ok"
        analyses.append(AnswerAnalysis(
            engine=r["engine"], prompt=r["prompt"], project_domain=project["domain"], missing=missing,
            error=r["error"], cited_url_count=0 if missing else len(json.loads(r["cited_urls"] or "[]")),
            results=() if missing else tuple(results.get(r["id"], ())),
        ))
    return analyses


# ---- citation changes (alerts) -------------------------------------------------------------


def citation_changes(conn: sqlite3.Connection, run_id: str) -> List[Dict[str, Any]]:
    """Prompts whose project citation flipped on an engine since the project's previous
    finished run. Missing answers on either side are not changes."""
    run = conn.execute("SELECT rowid, project_id, created_at FROM runs WHERE id = ?", (run_id,)).fetchone()
    if run is None:
        return []
    previous = conn.execute(  # ties on created_at fall back to insertion order, never to the random id
        """SELECT id FROM runs WHERE project_id = ? AND status = 'done' AND id != ?
             AND (created_at < ? OR (created_at = ? AND rowid < ?))
           ORDER BY created_at DESC, rowid DESC LIMIT 1""",
        (run["project_id"], run_id, run["created_at"], run["created_at"], run["rowid"]),
    ).fetchone()
    if previous is None:
        return []

    def cited_map(rid: str) -> Dict[Tuple[str, str], Tuple[bool, List[str]]]:
        out: Dict[Tuple[str, str], Tuple[bool, List[str]]] = {}
        for a in conn.execute(
            """SELECT a.id, a.prompt_id, a.engine, a.cited_urls,
                      COALESCE((SELECT d.cited FROM answer_domains d WHERE d.answer_id = a.id AND d.is_project = 1), 0) AS cited
               FROM answers a WHERE a.run_id = ? AND a.status = 'ok'""",
            (rid,),
        ):
            out[(a["prompt_id"], a["engine"])] = (bool(a["cited"]), json.loads(a["cited_urls"] or "[]"))
        return out

    before, after = cited_map(previous["id"]), cited_map(run_id)
    texts = {r["id"]: r["text"] for r in conn.execute(
        "SELECT id, text FROM prompts WHERE project_id = ?", (run["project_id"],))}
    changes = []
    for key in sorted(set(before) & set(after)):
        (was, _), (now_cited, urls) = before[key], after[key]
        if was != now_cited and key[0] in texts:
            changes.append({"prompt_id": key[0], "prompt": texts[key[0]], "engine": key[1],
                            "change": "gained" if now_cited else "lost", "cited_urls": urls[:5]})
    return changes


# ---- worker process ----------------------------------------------------------------------


def worker_kwargs(settings: Settings, clock: Clock = utcnow) -> Dict[str, Any]:
    from .engines import build_engines
    from .worker import Budget, pacing_from_env

    from . import fixes, notify
    from .mailer import build_mailer

    _, tracking_allowed = access_rules(settings, clock)
    mailer = build_mailer(settings)
    kwargs: Dict[str, Any] = {
        "engines": build_engines(settings.env),
        "budget": Budget.from_env(settings.env),
        "clock": clock,
        "tracking_allowed": tracking_allowed,
        "analyze": analyze_answer,
        "domain_rows": domain_rows,
        "pacing": pacing_from_env(settings.env),
        "after_run": lambda conn, run_id, status: notify.after_run(
            conn, run_id, status, mailer=mailer, settings=settings, now=clock()),
    }
    if fixes.fixes_available(settings.env):
        kwargs["process_fixes"] = lambda conn: fixes.process_pending(conn, env=settings.env, clock=clock)
    return kwargs


def serve_worker(settings: Optional[Settings] = None) -> None:
    from .worker import serve

    settings = settings or Settings.from_env()
    kwargs = worker_kwargs(settings)
    if not kwargs["engines"]:
        log.warning("no engine keys configured: every run will be skipped")
    log.info("engines: %s", ", ".join(kwargs["engines"]) or "none")
    serve(settings.db_path, **kwargs)
