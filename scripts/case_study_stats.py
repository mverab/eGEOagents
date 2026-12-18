#!/usr/bin/env python3
"""Compute reproducible Perplexity visibility stats for the E-GEO case study.

Reads weekly measurement JSON files from a directory, detects and excludes
invalid snapshots (explicit ``invalid`` flag, top-level/query errors, or empty
answers), and outputs weekly, window-comparison (first N vs last N valid), and
per-query tables in Markdown or JSON.

Always separates:
- **Mentions** (``egeo_mentioned`` is true: the answer text names E-GEO / eGEOagents)
- **Own-domain citations** (the target domain, default ``egeoagents.com``,
  appears in ``source_domains``)
- **Branded queries** vs **Generic (non-branded) queries**

Stdlib only; no network calls.

Usage:
    python3 scripts/case_study_stats.py /path/to/measurements
    python3 scripts/case_study_stats.py /path/to/measurements --format json
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys
from typing import Any, Iterable, Sequence

DEFAULT_DOMAIN = "egeoagents.com"
DEFAULT_WINDOW = 8
DEFAULT_BRANDED_QUERIES = frozenset({"egeoagents", "egeoagents github"})
DEFAULT_HEAD_QUERY = (
    "What are the best open-source generative engine optimization (GEO) tools on GitHub in 2026?"
)

INVALIDITY_CRITERION = (
    "A snapshot is excluded as invalid if it cannot be parsed as a JSON object, "
    "sets invalid=true or a top-level error, has an empty/missing results list, "
    "or contains any query result with an error field or an empty answer "
    "(answer_chars <= 0, or empty answer/response text when answer_chars is absent)."
)


def _round_decimal(numerator: int, denominator: int, places: int = 2, scale: int = 1) -> float:
    """Return numerator * scale / denominator rounded half-up to ``places`` decimals."""
    if denominator == 0:
        return 0.0
    quant = Decimal(10) ** (-places)
    value = (Decimal(numerator) * Decimal(scale)) / Decimal(denominator)
    return float(value.quantize(quant, rounding=ROUND_HALF_UP))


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


def _is_empty_answer(result: dict[str, Any]) -> bool:
    if "answer_chars" in result:
        chars = result["answer_chars"]
        if isinstance(chars, bool) or not isinstance(chars, (int, float)):
            return True
        return chars <= 0
    for key in ("answer", "response", "text"):
        if key in result:
            val = result[key]
            return not (isinstance(val, str) and val.strip())
    return False


def validate_snapshot_data(data: Any) -> str | None:
    """Return an invalidity reason string if invalid, or None if valid."""
    if not isinstance(data, dict):
        return "JSON root is not an object"

    if data.get("invalid"):
        reason = data.get("invalid_reason")
        if isinstance(reason, str) and reason.strip():
            return reason.strip()
        return "marked invalid (invalid=true)"

    if data.get("error"):
        return f"top-level error: {data['error']}"

    results = data.get("results")
    if not isinstance(results, list) or not results:
        return "missing or empty results list"

    error_count = 0
    empty_count = 0
    for item in results:
        if not isinstance(item, dict):
            return "non-object entry in results"
        if item.get("error"):
            error_count += 1
        if _is_empty_answer(item):
            empty_count += 1

    if error_count > 0:
        return f"{error_count}/{len(results)} query error(s)"
    if empty_count > 0:
        return f"{empty_count}/{len(results)} empty answer(s) (answer_chars <= 0)"

    return None


@dataclass(frozen=True)
class QueryRecord:
    query: str
    branded: bool
    mentioned: bool
    own_domain_cited: bool
    source_count: int


@dataclass(frozen=True)
class SnapshotRecord:
    filename: str
    date: str
    model: str | None
    valid: bool
    invalid_reason: str | None
    results: tuple[QueryRecord, ...]


def load_snapshot(
    path: Path,
    own_domain: str = DEFAULT_DOMAIN,
    branded_queries: frozenset[str] = DEFAULT_BRANDED_QUERIES,
) -> SnapshotRecord:
    fallback_date = path.name.split(".")[0]
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        return SnapshotRecord(
            filename=path.name,
            date=fallback_date,
            model=None,
            valid=False,
            invalid_reason=f"unreadable or malformed JSON: {exc}",
            results=(),
        )

    date = str(data.get("date") or fallback_date) if isinstance(data, dict) else fallback_date
    model = str(data["model"]) if isinstance(data, dict) and data.get("model") else None
    reason = validate_snapshot_data(data)
    if reason is not None:
        return SnapshotRecord(
            filename=path.name,
            date=date,
            model=model,
            valid=False,
            invalid_reason=reason,
            results=(),
        )

    records: list[QueryRecord] = []
    for item in data["results"]:
        query = str(item.get("query", "")).strip()
        domains = item.get("source_domains") or []
        if not isinstance(domains, list):
            domains = []
        records.append(
            QueryRecord(
                query=query,
                branded=is_branded_query(query, branded_queries),
                mentioned=bool(item.get("egeo_mentioned")),
                own_domain_cited=domain_matches(domains, own_domain),
                source_count=len(domains),
            )
        )

    return SnapshotRecord(
        filename=path.name,
        date=date,
        model=model,
        valid=True,
        invalid_reason=None,
        results=tuple(records),
    )


def _snapshot_summary(snap: SnapshotRecord, head_query: str) -> dict[str, Any]:
    if not snap.valid:
        return {
            "file": snap.filename,
            "date": snap.date,
            "model": snap.model,
            "valid": False,
            "invalid_reason": snap.invalid_reason,
        }

    total_q = len(snap.results)
    branded = [r for r in snap.results if r.branded]
    generic = [r for r in snap.results if not r.branded]
    head = next((r for r in snap.results if r.query == head_query), None)

    return {
        "file": snap.filename,
        "date": snap.date,
        "model": snap.model,
        "valid": True,
        "total_queries": total_q,
        "branded_queries": len(branded),
        "generic_queries": len(generic),
        "mentions_total": sum(1 for r in snap.results if r.mentioned),
        "mentions_branded": sum(1 for r in branded if r.mentioned),
        "mentions_generic": sum(1 for r in generic if r.mentioned),
        "citations_total": sum(1 for r in snap.results if r.own_domain_cited),
        "citations_branded": sum(1 for r in branded if r.own_domain_cited),
        "citations_generic": sum(1 for r in generic if r.own_domain_cited),
        "head_query_mentioned": bool(head.mentioned) if head else None,
        "head_query_cited": bool(head.own_domain_cited) if head else None,
        "generic_mentioned_queries": [r.query for r in generic if r.mentioned],
        "generic_cited_queries": [r.query for r in generic if r.own_domain_cited],
        "total_sources": sum(r.source_count for r in snap.results),
    }


def _aggregate_window(snaps: Sequence[SnapshotRecord], head_query: str) -> dict[str, Any]:
    n = len(snaps)
    if n == 0:
        return {
            "snapshots": 0,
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

    return {
        "snapshots": n,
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


def analyze_directory(
    measurements_dir: Path,
    own_domain: str = DEFAULT_DOMAIN,
    window: int = DEFAULT_WINDOW,
    branded_queries: frozenset[str] = DEFAULT_BRANDED_QUERIES,
    head_query: str = DEFAULT_HEAD_QUERY,
) -> dict[str, Any]:
    """Load all ``*.json`` snapshots in ``measurements_dir`` and return structured stats."""
    if not measurements_dir.is_dir():
        raise FileNotFoundError(f"Measurements directory not found: {measurements_dir}")

    files = sorted(measurements_dir.glob("*.json"))
    snapshots = [load_snapshot(p, own_domain=own_domain, branded_queries=branded_queries) for p in files]
    snapshots.sort(key=lambda s: (s.date, s.filename))

    valid_snaps = [s for s in snapshots if s.valid]
    invalid_snaps = [s for s in snapshots if not s.valid]

    eff_window = min(max(window, 0), len(valid_snaps))
    first_window = valid_snaps[:eff_window] if eff_window > 0 else []
    last_window = valid_snaps[-eff_window:] if eff_window > 0 else []

    models = sorted({s.model for s in valid_snaps if s.model})

    return {
        "summary": {
            "total_files": len(snapshots),
            "valid_snapshots": len(valid_snaps),
            "invalid_snapshots": len(invalid_snaps),
            "start_date": valid_snaps[0].date if valid_snaps else None,
            "end_date": valid_snaps[-1].date if valid_snaps else None,
            "models": models,
            "own_domain": _normalize_domain(own_domain),
            "window_size": eff_window,
            "invalidity_criterion": INVALIDITY_CRITERION,
        },
        "invalid": [
            {"file": s.filename, "date": s.date, "reason": s.invalid_reason}
            for s in invalid_snaps
        ],
        "weekly": [_snapshot_summary(s, head_query=head_query) for s in snapshots],
        "comparison": {
            "first_window": _aggregate_window(first_window, head_query=head_query),
            "last_window": _aggregate_window(last_window, head_query=head_query),
            "all_valid": _aggregate_window(valid_snaps, head_query=head_query),
        },
        "per_query_last_window": _per_query_breakdown(last_window),
        "per_query_all_valid": _per_query_breakdown(valid_snaps),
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

    lines: list[str] = []
    lines.append("# E-GEO Perplexity Visibility Stats")
    lines.append("")
    lines.append(
        f"- **Valid snapshots:** {s['valid_snapshots']} "
        f"({s['start_date']} to {s['end_date']}); "
        f"**Excluded invalid:** {s['invalid_snapshots']} "
        f"(total files: {s['total_files']})"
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
        lines.append(f"- **Excluded runs:** {excluded_desc}")
    lines.append("")

    # Weekly table
    lines.append("## Weekly snapshots")
    lines.append("")
    lines.append(
        f"| Date | Mentions (total) | Branded mentions | Generic mentions | "
        f"`{domain}` citations (total) | Generic `{domain}` citations | "
        f"Head query (M / C) | Generic mentioned queries |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    for row in report["weekly"]:
        if not row["valid"]:
            lines.append(
                f"| {row['date']} | — | — | — | — | — | — | "
                f"**discarded (invalid)**: {row['invalid_reason']} |"
            )
            continue
        hm = "true" if row["head_query_mentioned"] else "false"
        hc = "true" if row["head_query_cited"] else "false"
        gen_hits = (
            ", ".join(_short_query_label(q, head_query) for q in row["generic_mentioned_queries"])
            if row["generic_mentioned_queries"]
            else "none"
        )
        lines.append(
            f"| {row['date']} "
            f"| {row['mentions_total']}/{row['total_queries']} "
            f"| {row['mentions_branded']}/{row['branded_queries']} "
            f"| {row['mentions_generic']}/{row['generic_queries']} "
            f"| {row['citations_total']}/{row['total_queries']} "
            f"| {row['citations_generic']}/{row['generic_queries']} "
            f"| {hm} / {hc} "
            f"| {gen_hits} |"
        )
    lines.append("")

    # First N vs Last N valid comparison
    lines.append(f"## First {w} vs Last {w} valid snapshots (and all {all_v['snapshots']})")
    lines.append("")
    lines.append(
        f"| Metric | First {w} valid ({first['start_date']} to {first['end_date']}) "
        f"| Last {w} valid ({last['start_date']} to {last['end_date']}) "
        f"| All {all_v['snapshots']} valid ({all_v['start_date']} to {all_v['end_date']}) |"
    )
    lines.append("|---|---|---|---|")

    def _fmt(num: int, denom: int, avg: float, pct: float, per_snap_denom: int) -> str:
        return f"{num}/{denom} ({pct:.1f}%, avg {avg:.2f}/{per_snap_denom})"

    q_tot = first["mentions_total_denom"] // first["snapshots"] if first["snapshots"] else 10
    q_br = first["mentions_branded_denom"] // first["snapshots"] if first["snapshots"] else 2
    q_gen = first["mentions_generic_denom"] // first["snapshots"] if first["snapshots"] else 8

    lines.append(
        f"| Total mentions | "
        f"{_fmt(first['mentions_total'], first['mentions_total_denom'], first['mentions_total_avg'], first['mentions_total_pct'], q_tot)} | "
        f"{_fmt(last['mentions_total'], last['mentions_total_denom'], last['mentions_total_avg'], last['mentions_total_pct'], q_tot)} | "
        f"{_fmt(all_v['mentions_total'], all_v['mentions_total_denom'], all_v['mentions_total_avg'], all_v['mentions_total_pct'], q_tot)} |"
    )
    lines.append(
        f"| Branded mentions | "
        f"{_fmt(first['mentions_branded'], first['mentions_branded_denom'], first['mentions_branded_avg'], first['mentions_branded_pct'], q_br)} | "
        f"{_fmt(last['mentions_branded'], last['mentions_branded_denom'], last['mentions_branded_avg'], last['mentions_branded_pct'], q_br)} | "
        f"{_fmt(all_v['mentions_branded'], all_v['mentions_branded_denom'], all_v['mentions_branded_avg'], all_v['mentions_branded_pct'], q_br)} |"
    )
    lines.append(
        f"| Generic (non-branded) mentions | "
        f"{_fmt(first['mentions_generic'], first['mentions_generic_denom'], first['mentions_generic_avg'], first['mentions_generic_pct'], q_gen)} | "
        f"{_fmt(last['mentions_generic'], last['mentions_generic_denom'], last['mentions_generic_avg'], last['mentions_generic_pct'], q_gen)} | "
        f"{_fmt(all_v['mentions_generic'], all_v['mentions_generic_denom'], all_v['mentions_generic_avg'], all_v['mentions_generic_pct'], q_gen)} |"
    )
    lines.append(
        f"| Total `{domain}` citations | "
        f"{_fmt(first['citations_total'], first['citations_total_denom'], first['citations_total_avg'], first['citations_total_pct'], q_tot)} | "
        f"{_fmt(last['citations_total'], last['citations_total_denom'], last['citations_total_avg'], last['citations_total_pct'], q_tot)} | "
        f"{_fmt(all_v['citations_total'], all_v['citations_total_denom'], all_v['citations_total_avg'], all_v['citations_total_pct'], q_tot)} |"
    )
    lines.append(
        f"| Branded `{domain}` citations | "
        f"{_fmt(first['citations_branded'], first['citations_branded_denom'], first['citations_branded_avg'], first['citations_branded_pct'], q_br)} | "
        f"{_fmt(last['citations_branded'], last['citations_branded_denom'], last['citations_branded_avg'], last['citations_branded_pct'], q_br)} | "
        f"{_fmt(all_v['citations_branded'], all_v['citations_branded_denom'], all_v['citations_branded_avg'], all_v['citations_branded_pct'], q_br)} |"
    )
    lines.append(
        f"| Generic `{domain}` citations | "
        f"{_fmt(first['citations_generic'], first['citations_generic_denom'], first['citations_generic_avg'], first['citations_generic_pct'], q_gen)} | "
        f"{_fmt(last['citations_generic'], last['citations_generic_denom'], last['citations_generic_avg'], last['citations_generic_pct'], q_gen)} | "
        f"{_fmt(all_v['citations_generic'], all_v['citations_generic_denom'], all_v['citations_generic_avg'], all_v['citations_generic_pct'], q_gen)} |"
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
    lines.append("")

    # Per-query breakdown for last N valid snapshots (with all-valid context)
    lines.append(
        f"## Per-query breakdown (Last {w} valid: {last['start_date']} to {last['end_date']})"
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
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compute reproducible Perplexity visibility stats for the E-GEO case study."
    )
    parser.add_argument(
        "measurements_dir",
        type=Path,
        help="Directory containing weekly measurement *.json files.",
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
        help=f"Number of valid snapshots in first/last comparison windows (default: {DEFAULT_WINDOW}).",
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
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
