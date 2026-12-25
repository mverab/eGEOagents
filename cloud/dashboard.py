"""Data for the project dashboard and the prompt detail page."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .clock import iso, parse_iso
from .extract import AnswerAnalysis
from .metrics import Rate, citation_rate, share_of_voice, window_metrics
from .runtime import load_analyses

WINDOW_DAYS = 28
TREND_WEEKS = 12
ENGINE_LABELS = {
    "openai": "ChatGPT (OpenAI web search)",
    "perplexity": "Perplexity",
    "gemini": "Gemini",
    "ai_overview": "Google AI Overviews",
}


def engine_label(name: str) -> str:
    return ENGINE_LABELS.get(name, name)


def engine_order(name: str) -> Tuple[int, str]:
    """Sort key: the order of ENGINE_LABELS, unknown engines last."""
    order = list(ENGINE_LABELS)
    return (order.index(name) if name in order else len(order), name)


def format_rate(rate: Rate) -> str:
    """``37% (3/8; 95% interval 14–69%)``; ``no data`` when nothing was measured."""
    if rate.n == 0 or rate.value is None:
        return "no data"
    low, high = rate.interval
    return f"{rate.value:.0%} ({rate.k}/{rate.n}; 95% interval {low:.0%}–{high:.0%})"


def rate_cell(rate: Rate) -> "Markup":
    """Table cell: the rate in bold, then its sample and interval in small type."""
    from markupsafe import Markup

    if rate.n == 0 or rate.value is None:
        return Markup('<span class="muted">no data</span>')
    low, high = rate.interval
    return Markup(
        f"<strong>{rate.value:.0%}</strong> <span class=\"detail\">{rate.k}/{rate.n} · 95%: {low:.0%}–{high:.0%}</span>"
    )


def when(value: Optional[str]) -> str:
    """``2026-12-03T09:00:00Z`` → ``2026-12-03 09:00 UTC``."""
    if not value:
        return ""
    return value.replace("T", " ")[:16] + " UTC" if value.endswith("Z") else value


def overview(conn: sqlite3.Connection, project: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    since = iso(now - timedelta(days=WINDOW_DAYS))
    window = load_analyses(conn, project["id"], since=since)
    engines = sorted({a.engine for a in window}, key=lambda e: list(ENGINE_LABELS).index(e) if e in ENGINE_LABELS else 99)
    rows = [{"engine": engine_label(e), "metrics": window_metrics([a for a in window if a.engine == e])}
            for e in engines]
    total = window_metrics(window) if window else None
    competitors = []
    for c in project.get("competitors", []):
        competitors.append({
            "domain": c["domain"],
            "citation": citation_rate(window, c["domain"]),
            "share": share_of_voice(window, c["domain"]),
        })
    runs = [dict(r) for r in conn.execute(
        """SELECT r.*, (SELECT COUNT(*) FROM answers a WHERE a.run_id = r.id) AS answers,
                  (SELECT COUNT(*) FROM answers a WHERE a.run_id = r.id AND a.status != 'ok') AS missing
           FROM runs r WHERE r.project_id = ? ORDER BY r.created_at DESC, r.rowid DESC LIMIT 10""",
        (project["id"],),
    )]
    return {
        "window_days": WINDOW_DAYS,
        "rows": rows,
        "total": total,
        "competitors": competitors,
        "runs": runs,
        "trend": trend(conn, project["id"], now),
    }


def trend(conn: sqlite3.Connection, project_id: str, now: datetime) -> Dict[str, Any]:
    """Weekly citation rate of the project over the last TREND_WEEKS weeks, as SVG points."""
    start = now - timedelta(weeks=TREND_WEEKS)
    analyses_by_week: List[List[AnswerAnalysis]] = [[] for _ in range(TREND_WEEKS)]
    stamps = conn.execute(
        """SELECT a.created_at FROM answers a JOIN runs r ON r.id = a.run_id
           WHERE r.project_id = ? AND r.status = 'done' AND a.created_at >= ? ORDER BY a.created_at, a.rowid""",
        (project_id, iso(start)),
    ).fetchall()
    analyses = load_analyses(conn, project_id, since=iso(start))
    for stamp, analysis in zip(stamps, analyses):
        week = min(int((parse_iso(stamp[0]) - start).total_seconds() // (7 * 86400)), TREND_WEEKS - 1)
        analyses_by_week[week].append(analysis)
    width, height, pad = 600, 180, 28
    points = []
    for i, items in enumerate(analyses_by_week):
        rate = citation_rate(items)
        if rate.n and rate.value is not None:
            x = pad + i * (width - 2 * pad) / (TREND_WEEKS - 1)
            y = height - pad - rate.value * (height - 2 * pad)
            low, high = rate.interval
            points.append({
                "x": round(x, 1), "y": round(y, 1),
                "y_low": round(height - pad - low * (height - 2 * pad), 1),
                "y_high": round(height - pad - high * (height - 2 * pad), 1),
                "label": f"week {i + 1}: {format_rate(rate)}",
            })
    grid = [{"y": round(height - pad - level * (height - 2 * pad), 1), "label": f"{level:.0%}"}
            for level in (0.0, 0.5, 1.0)]
    return {"width": width, "height": height, "pad": pad, "points": points, "grid": grid,
            "polyline": " ".join(f"{p['x']},{p['y']}" for p in points)}


def prompt_detail(conn: sqlite3.Connection, project: Dict[str, Any], prompt_id: str) -> Optional[Dict[str, Any]]:
    prompt = conn.execute(
        "SELECT id, text, created_at FROM prompts WHERE id = ? AND project_id = ?", (prompt_id, project["id"])
    ).fetchone()
    if prompt is None:
        return None
    latest = conn.execute(
        """SELECT r.id, r.finished_at FROM runs r WHERE r.project_id = ? AND r.status = 'done'
             AND EXISTS (SELECT 1 FROM answers a WHERE a.run_id = r.id AND a.prompt_id = ?)
           ORDER BY r.created_at DESC, r.rowid DESC LIMIT 1""",
        (project["id"], prompt_id),
    ).fetchone()
    answers = []
    if latest is not None:
        rows = conn.execute("SELECT * FROM answers WHERE run_id = ? AND prompt_id = ?", (latest["id"], prompt_id))
        for a in sorted(rows, key=lambda r: engine_order(r["engine"])):
            domains = [dict(d) for d in conn.execute(
                "SELECT * FROM answer_domains WHERE answer_id = ? ORDER BY is_project DESC, domain", (a["id"],))]
            answers.append({
                "engine": engine_label(a["engine"]), "status": a["status"], "error": a["error"],
                "text": a["text"], "cited_urls": json.loads(a["cited_urls"] or "[]"), "domains": domains,
            })
    history = []
    for engine in sorted({r[0] for r in conn.execute(
            "SELECT DISTINCT a.engine FROM answers a WHERE a.prompt_id = ?", (prompt_id,))}, key=engine_order):
        rate = citation_rate(load_analyses(conn, project["id"], prompt_id=prompt_id, engine=engine))
        history.append({"engine": engine_label(engine), "rate": rate})
    return {"prompt": dict(prompt), "run": dict(latest) if latest else None, "answers": answers, "history": history}
