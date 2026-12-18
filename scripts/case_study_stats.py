#!/usr/bin/env python3
"""Compute reproducible Perplexity visibility stats for the E-GEO case study.

Reads measurement JSON files from a directory, strictly validates each snapshot
(valid UTF-8 JSON object, ISO date, no explicit ``invalid`` flag or errors,
exact fixed query set without duplicates, real boolean ``egeo_mentioned``,
string-list ``source_domains``, and non-empty answer evidence), and outputs
snapshot, window-comparison (first N vs last N), per-query, and domain
co-occurrence tables in Markdown or JSON.

Supports two deterministic sampling modes:
- ``runs`` (default): all valid snapshots (e.g., 22 valid runs across 20 ISO weeks).
- ``iso-week``: sensitivity mode keeping one valid snapshot per ISO calendar week
  (deterministic rule: latest valid snapshot in each ISO week).

Always separates:
- **Mentions** (``egeo_mentioned`` is true: the answer text names E-GEO / eGEOagents)
- **Own-domain citations** (the target domain, default ``egeoagents.com``,
  appears in ``source_domains``)
- **Branded queries** vs **Generic (non-branded) queries**

Stdlib only; no network calls.

Usage:
    python3 scripts/case_study_stats.py /path/to/measurements
    python3 scripts/case_study_stats.py /path/to/measurements --mode iso-week
    python3 scripts/case_study_stats.py /path/to/measurements --format json
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import date as dt_date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Sequence

DEFAULT_DOMAIN = "egeoagents.com"
DEFAULT_WINDOW = 8
DEFAULT_BRANDED_QUERIES = frozenset({"egeoagents", "egeoagents github"})
DEFAULT_HEAD_QUERY = (
    "What are the best open-source generative engine optimization (GEO) tools on GitHub in 2026?"
)
DEFAULT_EXPECTED_QUERIES: tuple[str, ...] = (
    DEFAULT_HEAD_QUERY,
    "best GEO tools 2026",
    "open source AEO tools",
    "how to optimize content for Perplexity",
    "GEO tool with MCP server",
    "eGEOagents GitHub",
    "eGEOagents",
    "best answer engine optimization tools for developers",
    "open source tool to rank in ChatGPT and Perplexity",
    "GEO evaluation harness open source",
)
VALID_MODES = ("runs", "iso-week")

INVALIDITY_CRITERION = (
    "A snapshot is excluded as invalid if it cannot be decoded as UTF-8 or parsed as a JSON object, "
    "lacks a valid ISO date (YYYY-MM-DD), sets invalid=true (or a non-boolean invalid flag) or a "
    "top-level error, does not contain the exact fixed query set without duplicates, or contains any "
    "query result with an error field, a missing/non-boolean egeo_mentioned, a missing/non-list "
    "source_domains (or non-string domain entry), or missing/empty answer evidence "
    "(answer_chars must be an integer > 0, or a non-empty answer/response/text string when "
    "answer_chars is absent)."
)


def _round_decimal(numerator: int, denominator: int, places: int = 2, scale: int = 1) -> float:
    """Return numerator * scale / denominator rounded half-up to ``places`` decimals."""
    if denominator == 0:
        return 0.0
    quant = Decimal(10) ** (-places)
    value = (Decimal(numerator) * Decimal(scale)) / Decimal(denominator)
    return float(value.quantize(quant, rounding=ROUND_HALF_UP))


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_iso_date(value: Any) -> dt_date | None:
    if not isinstance(value, str):
        return None
    if not _ISO_DATE_RE.fullmatch(value):
        return None
    try:
        return dt_date.fromisoformat(value)
    except ValueError:
        return None


def _parse_iso_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or ("T" not in cleaned and "t" not in cleaned and " " not in cleaned):
        return None
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso_week_label(date_str: str) -> str | None:
    parsed = _parse_iso_date(date_str)
    if parsed is None:
        return None
    iso = parsed.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _normalize_domain(domain: str) -> str:
    cleaned = domain.strip().lower().rstrip(".")
    if cleaned.startswith("www."):
        cleaned = cleaned[4:]
    return cleaned


def domain_matches(source_domains: Iterable[Any], target_domain: str) -> bool:
    """Return True if ``target_domain`` (or any subdomain of it) appears in ``source_domains``."""
    target = _normalize_domain(target_domain)
    if not target:
        return False
    suffix = "." + target
    for entry in source_domains:
        if not isinstance(entry, str):
            continue
        dom = _normalize_domain(entry)
        if dom == target or dom.endswith(suffix):
            return True
    return False


def is_branded_query(query: str, branded_queries: frozenset[str] = DEFAULT_BRANDED_QUERIES) -> bool:
    return query.strip().lower() in branded_queries


def _check_answer_evidence(result: dict[str, Any]) -> str:
    """Return 'ok', 'empty', or 'missing' for a single query result's answer evidence."""
    if "answer_chars" in result:
        chars = result["answer_chars"]
        if isinstance(chars, bool) or not isinstance(chars, int):
            return "empty"
        return "ok" if chars > 0 else "empty"
    for key in ("answer", "response", "text"):
        if key in result:
            val = result[key]
            return "ok" if (isinstance(val, str) and bool(val.strip())) else "empty"
    return "missing"


def validate_snapshot_data(
    data: Any,
    expected_queries: Sequence[str] | frozenset[str] | None = DEFAULT_EXPECTED_QUERIES,
    fallback_date: str | None = None,
) -> str | None:
    """Return an invalidity reason string if invalid, or None if valid."""
    if not isinstance(data, dict):
        return "JSON root is not an object"

    if "invalid" in data:
        if not isinstance(data["invalid"], bool):
            return "invalid field is not a boolean"
        if data["invalid"] is True:
            reason = data.get("invalid_reason")
            if isinstance(reason, str) and reason.strip():
                return reason.strip()
            return "marked invalid (invalid=true)"

    if data.get("error"):
        return f"top-level error: {data['error']}"

    candidate_date = data["date"] if "date" in data else fallback_date
    if _parse_iso_date(candidate_date) is None:
        return f"invalid ISO date (expected YYYY-MM-DD): {candidate_date!r}"

    results = data.get("results")
    if not isinstance(results, list) or not results:
        return "missing or empty results list"

    error_count = 0
    empty_count = 0
    missing_evidence_count = 0
    type_errors: list[str] = []
    seen_queries: set[str] = set()
    duplicate_queries: list[str] = []

    for item in results:
        if not isinstance(item, dict):
            return "non-object entry in results"
        if item.get("error"):
            error_count += 1

        evidence = _check_answer_evidence(item)
        if evidence == "empty":
            empty_count += 1
        elif evidence == "missing":
            missing_evidence_count += 1

        raw_query = item.get("query")
        if not isinstance(raw_query, str) or not raw_query.strip():
            type_errors.append("missing or non-string query")
        else:
            q_norm = raw_query.strip()
            if q_norm in seen_queries:
                duplicate_queries.append(q_norm)
            else:
                seen_queries.add(q_norm)

        if "egeo_mentioned" not in item or not isinstance(item["egeo_mentioned"], bool):
            type_errors.append("missing or non-boolean egeo_mentioned")

        if "source_domains" not in item or not isinstance(item["source_domains"], list):
            type_errors.append("missing or non-list source_domains")
        elif any(not isinstance(d, str) or not d.strip() for d in item["source_domains"]):
            type_errors.append("non-string or empty entry in source_domains")

    if error_count > 0:
        return f"{error_count}/{len(results)} query error(s)"
    if empty_count > 0:
        return f"{empty_count}/{len(results)} empty answer(s) (answer_chars <= 0)"
    if missing_evidence_count > 0:
        return f"{missing_evidence_count}/{len(results)} query result(s) missing answer evidence"
    if type_errors:
        return type_errors[0]
    if duplicate_queries:
        dupes = ", ".join(sorted(set(duplicate_queries)))
        return f"duplicate query in results: {dupes}"

    if expected_queries is not None:
        expected_set = {q.strip() for q in expected_queries}
        missing = sorted(expected_set - seen_queries)
        unexpected = sorted(seen_queries - expected_set)
        if missing or unexpected:
            parts: list[str] = []
            if missing:
                parts.append(f"missing {len(missing)} ({', '.join(missing[:2])})")
            if unexpected:
                parts.append(f"unexpected {len(unexpected)} ({', '.join(unexpected[:2])})")
            return f"query set mismatch: {'; '.join(parts)}"

    return None


@dataclass(frozen=True)
class QueryRecord:
    query: str
    branded: bool
    mentioned: bool
    own_domain_cited: bool
    source_domains: tuple[str, ...]
    source_count: int


@dataclass(frozen=True)
class SnapshotRecord:
    filename: str
    date: str
    iso_week: str | None
    model: str | None
    valid: bool
    invalid_reason: str | None
    results: tuple[QueryRecord, ...]
    parsed_date: dt_date | None = None
    ts: str | None = None
    parsed_ts: datetime | None = None


def _snapshot_sort_key(snap: SnapshotRecord) -> tuple[int, dt_date, datetime, int, str, str]:
    """Sort chronologically by normalized YYYY-MM-DD date, then ts, then filename."""
    if snap.parsed_date is not None:
        d = snap.parsed_date
        if snap.parsed_ts is not None:
            return (0, d, snap.parsed_ts, 1, snap.date, snap.filename)
        fallback_ts = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        return (0, d, fallback_ts, 0, snap.date, snap.filename)
    return (1, dt_date.max, datetime.max.replace(tzinfo=timezone.utc), 0, snap.date, snap.filename)


def _iso_week_recency_key(snap: SnapshotRecord) -> tuple[datetime, int, dt_date, str]:
    """Rank valid snapshots within the same ISO week/day by ts, then date, then filename."""
    d = snap.parsed_date or dt_date.min
    if snap.parsed_ts is not None:
        return (snap.parsed_ts, 1, d, snap.filename)
    fallback_ts = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return (fallback_ts, 0, d, snap.filename)


def load_snapshot(
    path: Path,
    own_domain: str = DEFAULT_DOMAIN,
    branded_queries: frozenset[str] = DEFAULT_BRANDED_QUERIES,
    expected_queries: Sequence[str] | frozenset[str] | None = DEFAULT_EXPECTED_QUERIES,
) -> SnapshotRecord:
    fallback_date = path.name.split(".")[0]
    fallback_parsed_date = _parse_iso_date(fallback_date)
    fallback_week = _iso_week_label(fallback_date)
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except UnicodeDecodeError as exc:
        return SnapshotRecord(
            filename=path.name,
            date=fallback_date,
            iso_week=fallback_week,
            model=None,
            valid=False,
            invalid_reason=f"invalid UTF-8 encoding: {exc}",
            results=(),
            parsed_date=fallback_parsed_date,
        )
    except (OSError, json.JSONDecodeError) as exc:
        return SnapshotRecord(
            filename=path.name,
            date=fallback_date,
            iso_week=fallback_week,
            model=None,
            valid=False,
            invalid_reason=f"unreadable or malformed JSON: {exc}",
            results=(),
            parsed_date=fallback_parsed_date,
        )

    if isinstance(data, dict):
        raw_date = data["date"] if "date" in data else fallback_date
        parsed_date = _parse_iso_date(raw_date)
        date = parsed_date.isoformat() if parsed_date is not None else (str(raw_date) if raw_date is not None else fallback_date)
        raw_ts = data.get("ts")
        ts = raw_ts if isinstance(raw_ts, str) else None
        parsed_ts = _parse_iso_timestamp(raw_ts)
    else:
        parsed_date = fallback_parsed_date
        date = fallback_date
        ts = None
        parsed_ts = None

    iso_week = _iso_week_label(date)
    model = str(data["model"]) if isinstance(data, dict) and data.get("model") else None
    reason = validate_snapshot_data(
        data,
        expected_queries=expected_queries,
        fallback_date=fallback_date,
    )
    if reason is not None:
        return SnapshotRecord(
            filename=path.name,
            date=date,
            iso_week=iso_week,
            model=model,
            valid=False,
            invalid_reason=reason,
            results=(),
            parsed_date=parsed_date,
            ts=ts,
            parsed_ts=parsed_ts,
        )

    records: list[QueryRecord] = []
    for item in data["results"]:
        query = item["query"].strip()
        raw_domains: list[str] = item["source_domains"]
        norm_domains = tuple(_normalize_domain(d) for d in raw_domains)
        records.append(
            QueryRecord(
                query=query,
                branded=is_branded_query(query, branded_queries),
                mentioned=item["egeo_mentioned"],
                own_domain_cited=domain_matches(raw_domains, own_domain),
                source_domains=norm_domains,
                source_count=len(raw_domains),
            )
        )

    return SnapshotRecord(
        filename=path.name,
        date=date,
        iso_week=iso_week,
        model=model,
        valid=True,
        invalid_reason=None,
        results=tuple(records),
        parsed_date=parsed_date,
        ts=ts,
        parsed_ts=parsed_ts,
    )


def deduplicate_by_iso_week(
    valid_snaps: Sequence[SnapshotRecord],
) -> tuple[list[SnapshotRecord], list[dict[str, Any]]]:
    """Keep one valid snapshot per ISO calendar week (deterministic: latest valid snapshot by ts, date, filename)."""
    grouped: dict[str, list[SnapshotRecord]] = {}
    for snap in valid_snaps:
        week_key = snap.iso_week or snap.date
        grouped.setdefault(week_key, []).append(snap)

    kept: list[SnapshotRecord] = []
    dropped: list[dict[str, Any]] = []
    for week_key in sorted(grouped):
        winner = max(grouped[week_key], key=_iso_week_recency_key)
        kept.append(winner)
        for snap in grouped[week_key]:
            if snap is not winner:
                dropped.append(
                    {
                        "file": snap.filename,
                        "date": snap.date,
                        "iso_week": snap.iso_week,
                        "superseded_by_date": winner.date,
                        "superseded_by_file": winner.filename,
                    }
                )
    kept.sort(key=_snapshot_sort_key)
    return kept, dropped


def _snapshot_summary(
    snap: SnapshotRecord,
    head_query: str,
    superseded_by: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not snap.valid:
        return {
            "file": snap.filename,
            "date": snap.date,
            "iso_week": snap.iso_week,
            "model": snap.model,
            "valid": False,
            "included": False,
            "invalid_reason": snap.invalid_reason,
        }

    total_q = len(snap.results)
    branded = [r for r in snap.results if r.branded]
    generic = [r for r in snap.results if not r.branded]
    head = next((r for r in snap.results if r.query == head_query), None)
    drop_info = (superseded_by or {}).get(snap.filename)

    summary: dict[str, Any] = {
        "file": snap.filename,
        "date": snap.date,
        "iso_week": snap.iso_week,
        "model": snap.model,
        "valid": True,
        "included": drop_info is None,
        "total_queries": total_q,
        "branded_queries": len(branded),
        "generic_queries": len(generic),
        "mentions_total": sum(1 for r in snap.results if r.mentioned),
        "mentions_branded": sum(1 for r in branded if r.mentioned),
        "mentions_generic": sum(1 for r in generic if r.mentioned),
        "citations_total": sum(1 for r in snap.results if r.own_domain_cited),
        "citations_branded": sum(1 for r in branded if r.own_domain_cited),
        "citations_generic": sum(1 for r in generic if r.own_domain_cited),
        "head_query_mentioned": bool(head.mentioned) if head is not None else None,
        "head_query_cited": bool(head.own_domain_cited) if head is not None else None,
        "generic_mentioned_queries": [r.query for r in generic if r.mentioned],
        "generic_cited_queries": [r.query for r in generic if r.own_domain_cited],
        "total_sources": sum(r.source_count for r in snap.results),
    }
    if drop_info is not None:
        summary["superseded_by_date"] = drop_info["superseded_by_date"]
        summary["superseded_by_file"] = drop_info["superseded_by_file"]
    return summary


def _aggregate_window(snaps: Sequence[SnapshotRecord], head_query: str) -> dict[str, Any]:
    n = len(snaps)
    if n == 0:
        return {
            "snapshots": 0,
            "calendar_weeks": 0,
            "start_date": None,
            "end_date": None,
            "mentions_total": 0,
            "mentions_total_denom": 0,
            "mentions_total_avg": 0.0,
            "mentions_total_pct": 0.0,
            "mentions_branded": 0,
            "mentions_branded_denom": 0,
            "mentions_branded_avg": 0.0,
            "mentions_branded_pct": 0.0,
            "branded_all_mentioned_snapshots": 0,
            "mentions_generic": 0,
            "mentions_generic_denom": 0,
            "mentions_generic_avg": 0.0,
            "mentions_generic_pct": 0.0,
            "citations_total": 0,
            "citations_total_denom": 0,
            "citations_total_avg": 0.0,
            "citations_total_pct": 0.0,
            "citations_branded": 0,
            "citations_branded_denom": 0,
            "citations_branded_avg": 0.0,
            "citations_branded_pct": 0.0,
            "citations_generic": 0,
            "citations_generic_denom": 0,
            "citations_generic_avg": 0.0,
            "citations_generic_pct": 0.0,
            "head_query_mentions": 0,
            "head_query_citations": 0,
            "head_query_denom": 0,
        }

    all_r = [r for s in snaps for r in s.results]
    br_r = [r for r in all_r if r.branded]
    gen_r = [r for r in all_r if not r.branded]
    head_r = [r for r in all_r if r.query == head_query]

    m_tot = sum(1 for r in all_r if r.mentioned)
    m_br = sum(1 for r in br_r if r.mentioned)
    m_gen = sum(1 for r in gen_r if r.mentioned)

    c_tot = sum(1 for r in all_r if r.own_domain_cited)
    c_br = sum(1 for r in br_r if r.own_domain_cited)
    c_gen = sum(1 for r in gen_r if r.own_domain_cited)

    cal_weeks = len({s.iso_week for s in snaps if s.iso_week})
    branded_all_snaps = sum(
        1
        for s in snaps
        if any(r.branded for r in s.results) and all(r.mentioned for r in s.results if r.branded)
    )

    return {
        "snapshots": n,
        "calendar_weeks": cal_weeks,
        "start_date": snaps[0].date,
        "end_date": snaps[-1].date,
        "mentions_total": m_tot,
        "mentions_total_denom": len(all_r),
        "mentions_total_avg": _round_decimal(m_tot, n, places=2),
        "mentions_total_pct": _round_decimal(m_tot, len(all_r), places=1, scale=100),
        "mentions_branded": m_br,
        "mentions_branded_denom": len(br_r),
        "mentions_branded_avg": _round_decimal(m_br, n, places=2),
        "mentions_branded_pct": _round_decimal(m_br, len(br_r), places=1, scale=100),
        "branded_all_mentioned_snapshots": branded_all_snaps,
        "mentions_generic": m_gen,
        "mentions_generic_denom": len(gen_r),
        "mentions_generic_avg": _round_decimal(m_gen, n, places=2),
        "mentions_generic_pct": _round_decimal(m_gen, len(gen_r), places=1, scale=100),
        "citations_total": c_tot,
        "citations_total_denom": len(all_r),
        "citations_total_avg": _round_decimal(c_tot, n, places=2),
        "citations_total_pct": _round_decimal(c_tot, len(all_r), places=1, scale=100),
        "citations_branded": c_br,
        "citations_branded_denom": len(br_r),
        "citations_branded_avg": _round_decimal(c_br, n, places=2),
        "citations_branded_pct": _round_decimal(c_br, len(br_r), places=1, scale=100),
        "citations_generic": c_gen,
        "citations_generic_denom": len(gen_r),
        "citations_generic_avg": _round_decimal(c_gen, n, places=2),
        "citations_generic_pct": _round_decimal(c_gen, len(gen_r), places=1, scale=100),
        "head_query_mentions": sum(1 for r in head_r if r.mentioned),
        "head_query_citations": sum(1 for r in head_r if r.own_domain_cited),
        "head_query_denom": len(head_r),
    }


def _per_query_breakdown(snaps: Sequence[SnapshotRecord]) -> list[dict[str, Any]]:
    order: list[str] = []
    branded_map: dict[str, bool] = {}
    counts: dict[str, dict[str, int]] = {}

    for snap in snaps:
        for r in snap.results:
            if r.query not in counts:
                order.append(r.query)
                branded_map[r.query] = r.branded
                counts[r.query] = {"snapshots": 0, "mentions": 0, "citations": 0}
            counts[r.query]["snapshots"] += 1
            if r.mentioned:
                counts[r.query]["mentions"] += 1
            if r.own_domain_cited:
                counts[r.query]["citations"] += 1

    rows: list[dict[str, Any]] = []
    for query in order:
        c = counts[query]
        rows.append(
            {
                "query": query,
                "type": "branded" if branded_map[query] else "generic",
                "snapshots": c["snapshots"],
                "mentions": c["mentions"],
                "mentions_pct": _round_decimal(c["mentions"], c["snapshots"], places=1, scale=100),
                "citations": c["citations"],
                "citations_pct": _round_decimal(c["citations"], c["snapshots"], places=1, scale=100),
            }
        )
    return rows


def _generic_mention_without_own_citation_cooccurrence(
    snaps: Sequence[SnapshotRecord],
) -> dict[str, Any]:
    """Count source_domains co-occurring on generic responses where E-GEO is mentioned without own-domain citation."""
    matching = [
        r
        for s in snaps
        for r in s.results
        if (not r.branded) and r.mentioned and (not r.own_domain_cited)
    ]
    total = len(matching)
    counts: Counter[str] = Counter()
    for r in matching:
        for dom in set(r.source_domains):
            counts[dom] += 1

    sorted_domains = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return {
        "total_responses": total,
        "domains": [
            {
                "domain": dom,
                "responses": cnt,
                "pct": _round_decimal(cnt, total, places=1, scale=100),
            }
            for dom, cnt in sorted_domains
        ],
    }


def analyze_directory(
    measurements_dir: Path,
    own_domain: str = DEFAULT_DOMAIN,
    window: int = DEFAULT_WINDOW,
    branded_queries: frozenset[str] = DEFAULT_BRANDED_QUERIES,
    head_query: str = DEFAULT_HEAD_QUERY,
    expected_queries: Sequence[str] | frozenset[str] | None = DEFAULT_EXPECTED_QUERIES,
    mode: str = "runs",
) -> dict[str, Any]:
    """Load all ``*.json`` snapshots in ``measurements_dir`` and return structured stats."""
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {VALID_MODES}")
    if not measurements_dir.is_dir():
        raise FileNotFoundError(f"Measurements directory not found: {measurements_dir}")

    files = sorted(measurements_dir.glob("*.json"))
    snapshots = [
        load_snapshot(
            p,
            own_domain=own_domain,
            branded_queries=branded_queries,
            expected_queries=expected_queries,
        )
        for p in files
    ]
    snapshots.sort(key=_snapshot_sort_key)

    valid_snaps = [s for s in snapshots if s.valid]
    invalid_snaps = [s for s in snapshots if not s.valid]
    calendar_weeks = len({s.iso_week for s in valid_snaps if s.iso_week})

    if mode == "iso-week":
        active_snaps, dropped_same_week = deduplicate_by_iso_week(valid_snaps)
    else:
        active_snaps, dropped_same_week = valid_snaps, []

    superseded_by = {item["file"]: item for item in dropped_same_week}

    eff_window = min(max(window, 0), len(active_snaps))
    first_window = active_snaps[:eff_window] if eff_window > 0 else []
    last_window = active_snaps[-eff_window:] if eff_window > 0 else []

    first_agg = _aggregate_window(first_window, head_query=head_query)
    last_agg = _aggregate_window(last_window, head_query=head_query)
    all_agg = _aggregate_window(active_snaps, head_query=head_query)
    gen_ratio = (
        _round_decimal(last_agg["mentions_generic"], first_agg["mentions_generic"], places=1)
        if first_agg["mentions_generic"] > 0
        else None
    )

    models = sorted({s.model for s in active_snaps if s.model})

    return {
        "summary": {
            "mode": mode,
            "dedup_rule": "latest valid snapshot per ISO calendar week" if mode == "iso-week" else "none (all valid runs)",
            "total_files": len(snapshots),
            "valid_snapshots": len(valid_snaps),
            "included_snapshots": len(active_snaps),
            "invalid_snapshots": len(invalid_snaps),
            "calendar_weeks": calendar_weeks,
            "deduped_same_week": len(dropped_same_week),
            "start_date": active_snaps[0].date if active_snaps else None,
            "end_date": active_snaps[-1].date if active_snaps else None,
            "models": models,
            "own_domain": _normalize_domain(own_domain),
            "window_size": eff_window,
            "invalidity_criterion": INVALIDITY_CRITERION,
        },
        "invalid": [
            {"file": s.filename, "date": s.date, "reason": s.invalid_reason}
            for s in invalid_snaps
        ],
        "deduped_same_week": dropped_same_week,
        "weekly": [
            _snapshot_summary(s, head_query=head_query, superseded_by=superseded_by)
            for s in snapshots
        ],
        "comparison": {
            "first_window": first_agg,
            "last_window": last_agg,
            "all_valid": all_agg,
            "generic_mentions_ratio": gen_ratio,
        },
        "per_query_last_window": _per_query_breakdown(last_window),
        "per_query_all_valid": _per_query_breakdown(active_snaps),
        "cooccurrence_generic_mention_no_own_citation": {
            "last_window": _generic_mention_without_own_citation_cooccurrence(last_window),
            "all_valid": _generic_mention_without_own_citation_cooccurrence(active_snaps),
        },
    }


def _short_query_label(query: str, head_query: str) -> str:
    if query == head_query:
        return "head query"
    return f"`{query}`"


def render_markdown(report: dict[str, Any], head_query: str = DEFAULT_HEAD_QUERY) -> str:
    """Render the analysis report as Markdown tables."""
    s = report["summary"]
    comp = report["comparison"]
    first = comp["first_window"]
    last = comp["last_window"]
    all_v = comp["all_valid"]
    w = s["window_size"]
    domain = s["own_domain"]
    mode = s["mode"]

    lines: list[str] = []
    lines.append("# E-GEO Perplexity Visibility Stats")
    lines.append("")
    lines.append(f"- **Sampling mode:** `{mode}` ({s['dedup_rule']})")
    lines.append(
        f"- **Valid snapshots:** {s['valid_snapshots']} across {s['calendar_weeks']} ISO calendar weeks; "
        f"**Included in aggregates:** {s['included_snapshots']} ({s['start_date']} to {s['end_date']}); "
        f"**Excluded invalid:** {s['invalid_snapshots']} (total files: {s['total_files']})"
    )
    if s["models"]:
        lines.append(f"- **Model:** {', '.join(f'`{m}`' for m in s['models'])}")
    lines.append(
        f"- **Metric definitions:** **Mention** = answer text names E-GEO (`egeo_mentioned=true`). "
        f"**Own-domain citation** = `{domain}` appears in `source_domains`."
    )
    lines.append(f"- **Invalidity criterion:** {s['invalidity_criterion']}")
    if report["invalid"]:
        excluded_desc = "; ".join(
            f"`{item['date']}` (`{item['file']}`): {item['reason']}" for item in report["invalid"]
        )
        lines.append(f"- **Excluded invalid runs:** {excluded_desc}")
    if report["deduped_same_week"]:
        dedup_desc = "; ".join(
            f"`{item['date']}` (`{item['iso_week']}`, superseded by `{item['superseded_by_date']}`)"
            for item in report["deduped_same_week"]
        )
        lines.append(f"- **Excluded same-week runs (`iso-week` mode):** {dedup_desc}")
    lines.append("")

    # Snapshot log table
    lines.append("## Weekly snapshots")
    lines.append("")
    lines.append(
        f"| Date | ISO week | Mentions (total) | Branded mentions | Generic mentions | "
        f"`{domain}` citations (total) | Generic `{domain}` citations | "
        f"Head query (M / C) | Generic mentioned queries |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for row in report["weekly"]:
        iso_wk = row.get("iso_week") or "—"
        if not row["valid"]:
            lines.append(
                f"| {row['date']} | {iso_wk} | — | — | — | — | — | — | "
                f"**discarded (invalid)**: {row['invalid_reason']} |"
            )
            continue
        hm = "—" if row["head_query_mentioned"] is None else ("true" if row["head_query_mentioned"] else "false")
        hc = "—" if row["head_query_cited"] is None else ("true" if row["head_query_cited"] else "false")
        gen_hits = (
            ", ".join(_short_query_label(q, head_query) for q in row["generic_mentioned_queries"])
            if row["generic_mentioned_queries"]
            else "none"
        )
        if not row["included"]:
            gen_hits = f"{gen_hits} *(excluded in iso-week mode; superseded by `{row['superseded_by_date']}`)*"
        lines.append(
            f"| {row['date']} "
            f"| {iso_wk} "
            f"| {row['mentions_total']}/{row['total_queries']} "
            f"| {row['mentions_branded']}/{row['branded_queries']} "
            f"| {row['mentions_generic']}/{row['generic_queries']} "
            f"| {row['citations_total']}/{row['total_queries']} "
            f"| {row['citations_generic']}/{row['generic_queries']} "
            f"| {hm} / {hc} "
            f"| {gen_hits} |"
        )
    lines.append("")

    # Window comparison table
    if mode == "iso-week":
        lines.append(
            f"## First {w} vs Last {w} ISO weeks (and all {all_v['snapshots']} ISO weeks; latest valid run per week)"
        )
        col_first = f"First {w} ISO weeks ({first['start_date']} to {first['end_date']})"
        col_last = f"Last {w} ISO weeks ({last['start_date']} to {last['end_date']})"
        col_all = f"All {all_v['snapshots']} ISO weeks ({all_v['start_date']} to {all_v['end_date']})"
    else:
        lines.append(
            f"## First {w} vs Last {w} valid runs (and all {all_v['snapshots']} valid runs across {all_v['calendar_weeks']} ISO weeks)"
        )
        col_first = f"First {w} valid runs ({first['start_date']} to {first['end_date']}; {first['calendar_weeks']} ISO weeks)"
        col_last = f"Last {w} valid runs ({last['start_date']} to {last['end_date']}; {last['calendar_weeks']} ISO weeks)"
        col_all = f"All {all_v['snapshots']} valid runs ({all_v['start_date']} to {all_v['end_date']}; {all_v['calendar_weeks']} ISO weeks)"

    lines.append("")
    lines.append(f"| Metric | {col_first} | {col_last} | {col_all} |")
    lines.append("|---|---|---|---|")

    def _per_snap_denom(agg: dict[str, Any], denom_key: str, default: int) -> int:
        return agg[denom_key] // agg["snapshots"] if agg["snapshots"] else default

    def _fmt(agg: dict[str, Any], num_key: str, denom_key: str, avg_key: str, pct_key: str, default_q: int) -> str:
        per_snap = _per_snap_denom(agg, denom_key, default_q)
        return f"{agg[num_key]}/{agg[denom_key]} ({agg[pct_key]:.1f}%, avg {agg[avg_key]:.2f}/{per_snap})"

    lines.append(
        f"| Total mentions | "
        f"{_fmt(first, 'mentions_total', 'mentions_total_denom', 'mentions_total_avg', 'mentions_total_pct', 10)} | "
        f"{_fmt(last, 'mentions_total', 'mentions_total_denom', 'mentions_total_avg', 'mentions_total_pct', 10)} | "
        f"{_fmt(all_v, 'mentions_total', 'mentions_total_denom', 'mentions_total_avg', 'mentions_total_pct', 10)} |"
    )
    lines.append(
        f"| Branded mentions | "
        f"{_fmt(first, 'mentions_branded', 'mentions_branded_denom', 'mentions_branded_avg', 'mentions_branded_pct', 2)} | "
        f"{_fmt(last, 'mentions_branded', 'mentions_branded_denom', 'mentions_branded_avg', 'mentions_branded_pct', 2)} | "
        f"{_fmt(all_v, 'mentions_branded', 'mentions_branded_denom', 'mentions_branded_avg', 'mentions_branded_pct', 2)} |"
    )
    lines.append(
        f"| Generic (non-branded) mentions | "
        f"{_fmt(first, 'mentions_generic', 'mentions_generic_denom', 'mentions_generic_avg', 'mentions_generic_pct', 8)} | "
        f"{_fmt(last, 'mentions_generic', 'mentions_generic_denom', 'mentions_generic_avg', 'mentions_generic_pct', 8)} | "
        f"{_fmt(all_v, 'mentions_generic', 'mentions_generic_denom', 'mentions_generic_avg', 'mentions_generic_pct', 8)} |"
    )
    lines.append(
        f"| Total `{domain}` citations | "
        f"{_fmt(first, 'citations_total', 'citations_total_denom', 'citations_total_avg', 'citations_total_pct', 10)} | "
        f"{_fmt(last, 'citations_total', 'citations_total_denom', 'citations_total_avg', 'citations_total_pct', 10)} | "
        f"{_fmt(all_v, 'citations_total', 'citations_total_denom', 'citations_total_avg', 'citations_total_pct', 10)} |"
    )
    lines.append(
        f"| Branded `{domain}` citations | "
        f"{_fmt(first, 'citations_branded', 'citations_branded_denom', 'citations_branded_avg', 'citations_branded_pct', 2)} | "
        f"{_fmt(last, 'citations_branded', 'citations_branded_denom', 'citations_branded_avg', 'citations_branded_pct', 2)} | "
        f"{_fmt(all_v, 'citations_branded', 'citations_branded_denom', 'citations_branded_avg', 'citations_branded_pct', 2)} |"
    )
    lines.append(
        f"| Generic `{domain}` citations | "
        f"{_fmt(first, 'citations_generic', 'citations_generic_denom', 'citations_generic_avg', 'citations_generic_pct', 8)} | "
        f"{_fmt(last, 'citations_generic', 'citations_generic_denom', 'citations_generic_avg', 'citations_generic_pct', 8)} | "
        f"{_fmt(all_v, 'citations_generic', 'citations_generic_denom', 'citations_generic_avg', 'citations_generic_pct', 8)} |"
    )
    lines.append(
        f"| Head query mentions | "
        f"{first['head_query_mentions']}/{first['head_query_denom']} | "
        f"{last['head_query_mentions']}/{last['head_query_denom']} | "
        f"{all_v['head_query_mentions']}/{all_v['head_query_denom']} |"
    )
    lines.append(
        f"| Head query `{domain}` citations | "
        f"{first['head_query_citations']}/{first['head_query_denom']} | "
        f"{last['head_query_citations']}/{last['head_query_denom']} | "
        f"{all_v['head_query_citations']}/{all_v['head_query_denom']} |"
    )
    ratio_str = f"{comp['generic_mentions_ratio']:.1f}x" if comp["generic_mentions_ratio"] is not None else "n/a"
    lines.append(f"| Generic mentions ratio (last / first) | — | {ratio_str} | — |")
    lines.append("")

    # Per-query breakdown
    unit_label = "ISO weeks" if mode == "iso-week" else "valid runs"
    lines.append(
        f"## Per-query breakdown (Last {w} {unit_label}: {last['start_date']} to {last['end_date']})"
    )
    lines.append("")
    all_by_q = {r["query"]: r for r in report["per_query_all_valid"]}
    lines.append(
        f"| Query | Type | Mentions (last {w}) | `{domain}` citations (last {w}) "
        f"| Mentions (all {all_v['snapshots']}) | `{domain}` citations (all {all_v['snapshots']}) |"
    )
    lines.append("|---|---|---|---|---|---|")
    for row in report["per_query_last_window"]:
        all_row = all_by_q[row["query"]]
        lines.append(
            f"| {row['query']} | {row['type']} "
            f"| {row['mentions']}/{row['snapshots']} "
            f"| {row['citations']}/{row['snapshots']} "
            f"| {all_row['mentions']}/{all_row['snapshots']} "
            f"| {all_row['citations']}/{all_row['snapshots']} |"
        )
    lines.append("")

    # Domain co-occurrence on generic mentions without own-domain citation
    cooc = report["cooccurrence_generic_mention_no_own_citation"]
    last_cooc = cooc["last_window"]
    all_cooc = cooc["all_valid"]
    lines.append(
        f"## Co-occurring `source_domains` on generic mentions without `{domain}` citation"
    )
    lines.append("")
    lines.append(
        f"- **Last {w} {unit_label}:** {last_cooc['total_responses']} generic responses mentioned E-GEO without `{domain}` in `source_domains`."
    )
    lines.append(
        f"- **All {all_v['snapshots']} {unit_label}:** {all_cooc['total_responses']} generic responses mentioned E-GEO without `{domain}` in `source_domains`."
    )
    lines.append("")
    if last_cooc["domains"] or all_cooc["domains"]:
        all_dom_map = {d["domain"]: d for d in all_cooc["domains"]}
        last_dom_map = {d["domain"]: d for d in last_cooc["domains"]}
        top_domains = [d["domain"] for d in last_cooc["domains"][:5]]
        for d in all_cooc["domains"][:5]:
            if d["domain"] not in top_domains:
                top_domains.append(d["domain"])
        lines.append(
            f"| Co-occurring domain | Last {w} {unit_label} (of {last_cooc['total_responses']}) | All {all_v['snapshots']} {unit_label} (of {all_cooc['total_responses']}) |"
        )
        lines.append("|---|---|---|")
        for dom in top_domains:
            ld = last_dom_map.get(dom)
            ad = all_dom_map.get(dom)
            l_cell = f"{ld['responses']}/{last_cooc['total_responses']} ({ld['pct']:.1f}%)" if ld else f"0/{last_cooc['total_responses']} (0.0%)"
            a_cell = f"{ad['responses']}/{all_cooc['total_responses']} ({ad['pct']:.1f}%)" if ad else f"0/{all_cooc['total_responses']} (0.0%)"
            lines.append(f"| `{dom}` | {l_cell} | {a_cell} |")
        lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compute reproducible Perplexity visibility stats for the E-GEO case study."
    )
    parser.add_argument(
        "measurements_dir",
        type=Path,
        help="Directory containing measurement *.json files.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--domain",
        default=DEFAULT_DOMAIN,
        help=f"Own domain counted as a citation in source_domains (default: {DEFAULT_DOMAIN}).",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=DEFAULT_WINDOW,
        help=f"Number of included snapshots in first/last comparison windows (default: {DEFAULT_WINDOW}).",
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="runs",
        help=(
            "Sampling mode: 'runs' uses all valid snapshots; "
            "'iso-week' keeps the latest valid snapshot per ISO calendar week (default: runs)."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = analyze_directory(
            args.measurements_dir,
            own_domain=args.domain,
            window=args.window,
            mode=args.mode,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
