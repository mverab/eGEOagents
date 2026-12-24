"""Emails after a run: the weekly digest (scheduled runs) and citation alerts.

Spec "Citation Alerts": one email per run at most. A scheduled run sends the digest
(which lists any changes); a manual run sends an alert only when a prompt gained or
lost a citation on an engine. Each account can turn either email off.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from .clock import iso
from .dashboard import ENGINE_LABELS, engine_label, format_rate
from .mailer import Email, Mailer
from .metrics import citation_rate
from .runtime import citation_changes, load_analyses
from .settings import Settings

log = logging.getLogger("egeo.cloud.notify")


def _changes_text(changes: List[Dict[str, Any]]) -> List[str]:
    lines = []
    for c in changes:
        verb = "Now cited" if c["change"] == "gained" else "No longer cited"
        lines.append(f"- {verb} on {engine_label(c['engine'])}: \"{c['prompt']}\"")
        if c["change"] == "lost" and c["cited_urls"]:
            lines.append("  Cited instead: " + ", ".join(c["cited_urls"][:3]))
    return lines


def compose(conn: sqlite3.Connection, run_id: str, settings: Settings) -> Optional[Email]:
    """The email for a finished run, or None when nothing should be sent."""
    run = conn.execute(
        """SELECT r.id, r.kind, r.status, r.created_at, r.project_id, p.name, p.domain, a.email,
                  a.digest_emails, a.alert_emails
           FROM runs r JOIN projects p ON p.id = r.project_id JOIN accounts a ON a.id = p.account_id
           WHERE r.id = ?""",
        (run_id,),
    ).fetchone()
    if run is None or run["status"] != "done":
        return None
    changes = citation_changes(conn, run_id)
    digest = run["kind"] == "scheduled" and bool(run["digest_emails"])
    alert = bool(changes) and bool(run["alert_emails"])
    if not digest and not alert:
        return None
    link = settings.url(f"/projects/{run['project_id']}")
    lines: List[str] = []
    if digest:
        subject = f"Weekly AI-search citations for {run['domain']}"
        recent = load_analyses(conn, run["project_id"], run_id=run_id)
        lines.append(f"{run['name']} ({run['domain']}), run of {run['created_at']}:")
        lines.append("")
        order = list(ENGINE_LABELS)
        for engine in sorted({a.engine for a in recent}, key=lambda e: (order.index(e) if e in order else 99, e)):
            rate = citation_rate([a for a in recent if a.engine == engine])
            if rate.n:
                lines.append(f"- {engine_label(engine)}: cited in {format_rate(rate)}")
            else:
                lines.append(f"- {engine_label(engine)}: no answers this run")
        missing = sum(1 for a in recent if a.missing)
        if missing:
            lines.append(f"- {missing} answers were missing (failed calls) and are not counted.")
        lines.append("")
        if changes:
            lines.append("Changes since the previous run:")
            lines.extend(_changes_text(changes))
        else:
            lines.append("No prompt gained or lost a citation since the previous run.")
    else:
        subject = f"Citation changes for {run['domain']}"
        lines.append(f"{run['name']} ({run['domain']}), run of {run['created_at']}:")
        lines.append("")
        lines.extend(_changes_text(changes))
    lines += [
        "",
        "Answers come from each engine's API and can differ from what people see in the apps.",
        f"Dashboard: {link}",
        f"Email settings: {settings.url('/account')}",
    ]
    return Email(to=run["email"], subject=subject, text="\n".join(lines) + "\n")


def after_run(conn: sqlite3.Connection, run_id: str, status: str, *, mailer: Mailer, settings: Settings,
              now: datetime) -> bool:
    """Send the run's email once. Returns True when an email was sent."""
    claimed = conn.execute(
        "UPDATE runs SET notified_at = ? WHERE id = ? AND notified_at IS NULL", (iso(now), run_id)
    ).rowcount
    if not claimed or status != "done":
        return False
    message = compose(conn, run_id, settings)
    if message is None:
        return False
    try:
        mailer.send(message)
    except Exception:  # noqa: BLE001 - email is best effort; the dashboard has the data
        log.exception("run email for %s failed", run_id)
        return False
    return True
