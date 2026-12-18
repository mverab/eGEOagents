"""Tests for scripts/case_study_stats.py using minimal synthetic fixtures."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "case_study_stats.py"

_spec = importlib.util.spec_from_file_location("case_study_stats", SCRIPT)
stats = importlib.util.module_from_spec(_spec)
sys.modules["case_study_stats"] = stats
_spec.loader.exec_module(stats)

HEAD_QUERY = stats.DEFAULT_HEAD_QUERY
CANONICAL_QUERIES = (
    HEAD_QUERY,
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


def _write_snapshot(directory: Path, filename: str, payload: dict) -> Path:
    path = directory / filename
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_10q_results(overrides: dict[str, dict] | None = None) -> list[dict]:
    """Build a complete, valid 10-query results list with optional per-query overrides."""
    overrides = overrides or {}
    results: list[dict] = []
    for query in CANONICAL_QUERIES:
        row: dict = {
            "query": query,
            "egeo_mentioned": False,
            "source_domains": ["github.com"],
            "answer_chars": 900,
        }
        if query in overrides:
            row.update(overrides[query])
        results.append(row)
    return results


def _make_full_fixtures(tmp_path: Path) -> Path:
    """Create 6 synthetic snapshots: 4 valid across 3 ISO weeks + 2 invalid (start & end)."""
    # 1. Invalid at start (2026-W32): must be excluded from first_window and all_valid.
    _write_snapshot(
        tmp_path,
        "2026-08-03.json",
        {
            "date": "2026-08-03",
            "model": "sonar",
            "results": _make_10q_results(
                {q: {"egeo_mentioned": True, "source_domains": ["egeoagents.com"], "answer_chars": 0} for q in CANONICAL_QUERIES}
            ),
        },
    )

    # 2. Valid (2026-W32, Wed): 3/10 mentions (2B, 1G), 1/10 citations (1B, 0G).
    # Includes 'egeo-group.com' to verify substring domains are NOT counted as own-domain citations.
    _write_snapshot(
        tmp_path,
        "2026-08-05.json",
        {
            "date": "2026-08-05",
            "model": "sonar",
            "results": _make_10q_results(
                {
                    HEAD_QUERY: {
                        "egeo_mentioned": False,
                        "source_domains": ["github.com", "egeo-group.com"],
                    },
                    "open source AEO tools": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com", "libhunt.com"],
                    },
                    "eGEOagents": {
                        "egeo_mentioned": True,
                        "source_domains": ["www.egeoagents.com", "github.com"],
                    },
                    "eGEOagents GitHub": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com"],
                    },
                }
            ),
        },
    )

    # 3. Valid (2026-W32, Sun — same ISO week as 2026-08-05): 4/10 mentions (2B, 2G), 3/10 citations (2B, 1G).
    _write_snapshot(
        tmp_path,
        "2026-08-09.json",
        {
            "date": "2026-08-09",
            "model": "sonar",
            "results": _make_10q_results(
                {
                    "open source AEO tools": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com"],
                    },
                    "GEO evaluation harness open source": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com", "egeoagents.com"],
                    },
                    "eGEOagents": {
                        "egeo_mentioned": True,
                        "source_domains": ["egeoagents.com"],
                    },
                    "eGEOagents GitHub": {
                        "egeo_mentioned": True,
                        "source_domains": ["egeoagents.com", "github.com"],
                    },
                }
            ),
        },
    )

    # 4. Valid (2026-W34, Mon): 5/10 mentions (2B, 3G), 3/10 citations (1B, 2G).
    # Includes own-domain citation WITHOUT mention on 'best GEO tools 2026' and subdomain citation on HEAD_QUERY.
    _write_snapshot(
        tmp_path,
        "2026-08-17.json",
        {
            "date": "2026-08-17",
            "model": "sonar",
            "results": _make_10q_results(
                {
                    HEAD_QUERY: {
                        "egeo_mentioned": True,
                        "source_domains": ["docs.egeoagents.com", "github.com"],
                    },
                    "best GEO tools 2026": {
                        "egeo_mentioned": False,
                        "source_domains": ["egeoagents.com", "github.com"],
                    },
                    "open source AEO tools": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com"],
                    },
                    "GEO evaluation harness open source": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com"],
                    },
                    "eGEOagents": {
                        "egeo_mentioned": True,
                        "source_domains": ["egeoagents.com"],
                    },
                    "eGEOagents GitHub": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com"],
                    },
                }
            ),
        },
    )

    # 5. Valid (2026-W35, Mon): 3/10 mentions (2B, 1G), 2/10 citations (2B, 0G).
    _write_snapshot(
        tmp_path,
        "2026-08-24.json",
        {
            "date": "2026-08-24",
            "model": "sonar",
            "results": _make_10q_results(
                {
                    "GEO evaluation harness open source": {
                        "egeo_mentioned": True,
                        "source_domains": ["github.com"],
                    },
                    "eGEOagents": {
                        "egeo_mentioned": True,
                        "source_domains": ["egeoagents.com"],
                    },
                    "eGEOagents GitHub": {
                        "egeo_mentioned": True,
                        "source_domains": ["egeoagents.com"],
                    },
                }
            ),
        },
    )

    # 6. Invalid at end (2026-W35, Tue — after valid 2026-08-24 in same ISO week):
    # Must be excluded from last_window, all_valid, and must NOT supersede 2026-08-24 in iso-week mode.
    _write_snapshot(
        tmp_path,
        "2026-08-25.invalid.json",
        {
            "date": "2026-08-25",
            "model": "sonar",
            "invalid": True,
            "invalid_reason": "API timeout on all queries",
            "results": _make_10q_results(
                {q: {"egeo_mentioned": True, "source_domains": ["egeoagents.com"], "answer_chars": 0} for q in CANONICAL_QUERIES}
            ),
        },
    )
    return tmp_path


# --- Finding 8: Exact aggregate protection (all_valid, denominators, rounding, exclusion) ---


def test_exact_aggregates_denominators_rounding_and_exclusion_runs_mode(tmp_path: Path) -> None:
    fixtures = _make_full_fixtures(tmp_path)
    report = stats.analyze_directory(fixtures, window=2, mode="runs")

    summary = report["summary"]
    assert summary["mode"] == "runs"
    assert summary["total_files"] == 6
    assert summary["valid_snapshots"] == 4
    assert summary["included_snapshots"] == 4
    assert summary["invalid_snapshots"] == 2
    assert summary["calendar_weeks"] == 3
    assert summary["deduped_same_week"] == 0
    assert summary["start_date"] == "2026-08-05"
    assert summary["end_date"] == "2026-08-24"

    # Both invalid files (at start and end) are excluded
    assert [i["date"] for i in report["invalid"]] == ["2026-08-03", "2026-08-25"]

    comp = report["comparison"]
    assert comp["generic_mentions_ratio"] == 1.3

    # Exact assertions for first_window (2026-08-05, 2026-08-09; 1 ISO week)
    assert comp["first_window"] == {
        "snapshots": 2,
        "calendar_weeks": 1,
        "start_date": "2026-08-05",
        "end_date": "2026-08-09",
        "mentions_total": 7,
        "mentions_total_denom": 20,
        "mentions_total_avg": 3.5,
        "mentions_total_pct": 35.0,
        "mentions_branded": 4,
        "mentions_branded_denom": 4,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 2,
        "mentions_generic": 3,
        "mentions_generic_denom": 16,
        "mentions_generic_avg": 1.5,
        "mentions_generic_pct": 18.8,  # 18.75 -> 18.8 half-up
        "citations_total": 4,
        "citations_total_denom": 20,
        "citations_total_avg": 2.0,
        "citations_total_pct": 20.0,
        "citations_branded": 3,
        "citations_branded_denom": 4,
        "citations_branded_avg": 1.5,
        "citations_branded_pct": 75.0,
        "citations_generic": 1,
        "citations_generic_denom": 16,
        "citations_generic_avg": 0.5,
        "citations_generic_pct": 6.3,  # 6.25 -> 6.3 half-up
        "head_query_mentions": 0,
        "head_query_citations": 0,
        "head_query_denom": 2,
    }

    # Exact assertions for last_window (2026-08-17, 2026-08-24; 2 ISO weeks)
    assert comp["last_window"] == {
        "snapshots": 2,
        "calendar_weeks": 2,
        "start_date": "2026-08-17",
        "end_date": "2026-08-24",
        "mentions_total": 8,
        "mentions_total_denom": 20,
        "mentions_total_avg": 4.0,
        "mentions_total_pct": 40.0,
        "mentions_branded": 4,
        "mentions_branded_denom": 4,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 2,
        "mentions_generic": 4,
        "mentions_generic_denom": 16,
        "mentions_generic_avg": 2.0,
        "mentions_generic_pct": 25.0,
        "citations_total": 5,
        "citations_total_denom": 20,
        "citations_total_avg": 2.5,
        "citations_total_pct": 25.0,
        "citations_branded": 3,
        "citations_branded_denom": 4,
        "citations_branded_avg": 1.5,
        "citations_branded_pct": 75.0,
        "citations_generic": 2,
        "citations_generic_denom": 16,
        "citations_generic_avg": 1.0,
        "citations_generic_pct": 12.5,
        "head_query_mentions": 1,
        "head_query_citations": 1,
        "head_query_denom": 2,
    }

    # Exact assertions for all_valid (all 4 valid runs; 3 ISO weeks)
    assert comp["all_valid"] == {
        "snapshots": 4,
        "calendar_weeks": 3,
        "start_date": "2026-08-05",
        "end_date": "2026-08-24",
        "mentions_total": 15,
        "mentions_total_denom": 40,
        "mentions_total_avg": 3.75,
        "mentions_total_pct": 37.5,
        "mentions_branded": 8,
        "mentions_branded_denom": 8,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 4,
        "mentions_generic": 7,
        "mentions_generic_denom": 32,
        "mentions_generic_avg": 1.75,
        "mentions_generic_pct": 21.9,  # 21.875 -> 21.9 half-up
        "citations_total": 9,
        "citations_total_denom": 40,
        "citations_total_avg": 2.25,
        "citations_total_pct": 22.5,
        "citations_branded": 6,
        "citations_branded_denom": 8,
        "citations_branded_avg": 1.5,
        "citations_branded_pct": 75.0,
        "citations_generic": 3,
        "citations_generic_denom": 32,
        "citations_generic_avg": 0.75,
        "citations_generic_pct": 9.4,  # 9.375 -> 9.4 half-up
        "head_query_mentions": 1,
        "head_query_citations": 1,
        "head_query_denom": 4,
    }

    # Per-query breakdown exact checks (both last_window and all_valid)
    by_q_last = {row["query"]: row for row in report["per_query_last_window"]}
    assert by_q_last[HEAD_QUERY] == {
        "query": HEAD_QUERY,
        "type": "generic",
        "snapshots": 2,
        "mentions": 1,
        "mentions_pct": 50.0,
        "citations": 1,
        "citations_pct": 50.0,
    }
    assert by_q_last["best GEO tools 2026"] == {
        "query": "best GEO tools 2026",
        "type": "generic",
        "snapshots": 2,
        "mentions": 0,
        "mentions_pct": 0.0,
        "citations": 1,
        "citations_pct": 50.0,
    }
    by_q_all = {row["query"]: row for row in report["per_query_all_valid"]}
    assert by_q_all["eGEOagents"] == {
        "query": "eGEOagents",
        "type": "branded",
        "snapshots": 4,
        "mentions": 4,
        "mentions_pct": 100.0,
        "citations": 4,
        "citations_pct": 100.0,
    }
    assert by_q_all["open source AEO tools"] == {
        "query": "open source AEO tools",
        "type": "generic",
        "snapshots": 4,
        "mentions": 3,
        "mentions_pct": 75.0,
        "citations": 0,
        "citations_pct": 0.0,
    }

    # Co-occurrence for generic mentions without own-domain citation
    cooc = report["cooccurrence_generic_mention_no_own_citation"]
    assert cooc["last_window"]["total_responses"] == 3
    assert cooc["last_window"]["domains"] == [
        {"domain": "github.com", "responses": 3, "pct": 100.0}
    ]
    assert cooc["all_valid"]["total_responses"] == 5
    assert cooc["all_valid"]["domains"] == [
        {"domain": "github.com", "responses": 5, "pct": 100.0},
        {"domain": "libhunt.com", "responses": 1, "pct": 20.0},
    ]


# --- Finding 1: ISO-week sensitivity mode (latest valid snapshot per ISO week) ---


def test_iso_week_sensitivity_mode_keeps_latest_valid_per_week(tmp_path: Path) -> None:
    fixtures = _make_full_fixtures(tmp_path)
    report = stats.analyze_directory(fixtures, window=2, mode="iso-week")

    summary = report["summary"]
    assert summary["mode"] == "iso-week"
    assert summary["total_files"] == 6
    assert summary["valid_snapshots"] == 4
    assert summary["included_snapshots"] == 3
    assert summary["invalid_snapshots"] == 2
    assert summary["calendar_weeks"] == 3
    assert summary["deduped_same_week"] == 1
    assert summary["start_date"] == "2026-08-09"
    assert summary["end_date"] == "2026-08-24"

    # 2026-08-05 was superseded by 2026-08-09 in 2026-W32;
    # 2026-08-25 (invalid) did NOT supersede valid 2026-08-24 in 2026-W35.
    assert report["deduped_same_week"] == [
        {
            "file": "2026-08-05.json",
            "date": "2026-08-05",
            "iso_week": "2026-W32",
            "superseded_by_date": "2026-08-09",
            "superseded_by_file": "2026-08-09.json",
        }
    ]

    comp = report["comparison"]
    assert comp["generic_mentions_ratio"] == 0.8

    assert comp["first_window"] == {
        "snapshots": 2,
        "calendar_weeks": 2,
        "start_date": "2026-08-09",
        "end_date": "2026-08-17",
        "mentions_total": 9,
        "mentions_total_denom": 20,
        "mentions_total_avg": 4.5,
        "mentions_total_pct": 45.0,
        "mentions_branded": 4,
        "mentions_branded_denom": 4,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 2,
        "mentions_generic": 5,
        "mentions_generic_denom": 16,
        "mentions_generic_avg": 2.5,
        "mentions_generic_pct": 31.3,  # 31.25 -> 31.3 half-up
        "citations_total": 6,
        "citations_total_denom": 20,
        "citations_total_avg": 3.0,
        "citations_total_pct": 30.0,
        "citations_branded": 3,
        "citations_branded_denom": 4,
        "citations_branded_avg": 1.5,
        "citations_branded_pct": 75.0,
        "citations_generic": 3,
        "citations_generic_denom": 16,
        "citations_generic_avg": 1.5,
        "citations_generic_pct": 18.8,  # 18.75 -> 18.8 half-up
        "head_query_mentions": 1,
        "head_query_citations": 1,
        "head_query_denom": 2,
    }

    # Exact assertions for last_window in ISO-week mode (2026-08-17, 2026-08-24;
    # excludes 2026-08-25.invalid.json in the same ISO week 2026-W35).
    assert comp["last_window"] == {
        "snapshots": 2,
        "calendar_weeks": 2,
        "start_date": "2026-08-17",
        "end_date": "2026-08-24",
        "mentions_total": 8,
        "mentions_total_denom": 20,
        "mentions_total_avg": 4.0,
        "mentions_total_pct": 40.0,
        "mentions_branded": 4,
        "mentions_branded_denom": 4,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 2,
        "mentions_generic": 4,
        "mentions_generic_denom": 16,
        "mentions_generic_avg": 2.0,
        "mentions_generic_pct": 25.0,
        "citations_total": 5,
        "citations_total_denom": 20,
        "citations_total_avg": 2.5,
        "citations_total_pct": 25.0,
        "citations_branded": 3,
        "citations_branded_denom": 4,
        "citations_branded_avg": 1.5,
        "citations_branded_pct": 75.0,
        "citations_generic": 2,
        "citations_generic_denom": 16,
        "citations_generic_avg": 1.0,
        "citations_generic_pct": 12.5,
        "head_query_mentions": 1,
        "head_query_citations": 1,
        "head_query_denom": 2,
    }

    assert comp["all_valid"] == {
        "snapshots": 3,
        "calendar_weeks": 3,
        "start_date": "2026-08-09",
        "end_date": "2026-08-24",
        "mentions_total": 12,
        "mentions_total_denom": 30,
        "mentions_total_avg": 4.0,
        "mentions_total_pct": 40.0,
        "mentions_branded": 6,
        "mentions_branded_denom": 6,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 3,
        "mentions_generic": 6,
        "mentions_generic_denom": 24,
        "mentions_generic_avg": 2.0,
        "mentions_generic_pct": 25.0,
        "citations_total": 8,
        "citations_total_denom": 30,
        "citations_total_avg": 2.67,  # 2.666... -> 2.67
        "citations_total_pct": 26.7,  # 26.666... -> 26.7
        "citations_branded": 5,
        "citations_branded_denom": 6,
        "citations_branded_avg": 1.67,  # 1.666... -> 1.67
        "citations_branded_pct": 83.3,  # 83.333... -> 83.3
        "citations_generic": 3,
        "citations_generic_denom": 24,
        "citations_generic_avg": 1.0,
        "citations_generic_pct": 12.5,
        "head_query_mentions": 1,
        "head_query_citations": 1,
        "head_query_denom": 3,
    }

    # Verify per_query_last_window and cooccurrence_last_window in ISO-week mode
    by_q_last_iso = {row["query"]: row for row in report["per_query_last_window"]}
    assert by_q_last_iso[HEAD_QUERY] == {
        "query": HEAD_QUERY,
        "type": "generic",
        "snapshots": 2,
        "mentions": 1,
        "mentions_pct": 50.0,
        "citations": 1,
        "citations_pct": 50.0,
    }
    assert by_q_last_iso["GEO evaluation harness open source"] == {
        "query": "GEO evaluation harness open source",
        "type": "generic",
        "snapshots": 2,
        "mentions": 2,
        "mentions_pct": 100.0,
        "citations": 0,
        "citations_pct": 0.0,
    }
    assert report["cooccurrence_generic_mention_no_own_citation"]["last_window"] == {
        "total_responses": 3,
        "domains": [{"domain": "github.com", "responses": 3, "pct": 100.0}],
    }


# --- Strict YYYY-MM-DD date validation, ts recency in ISO mode, boolean invalid ---


def test_rejects_non_yyyy_mm_dd_date_and_sorts_by_normalized_date(tmp_path: Path) -> None:
    # ISO week-date '2026-W32-3' is 10 chars and accepted by Python's date.fromisoformat(),
    # which previously let it pass validation and sort after '2026-12-14'.
    _write_snapshot(
        tmp_path,
        "2026-08-05.json",
        {"date": "2026-W32-3", "model": "sonar", "results": _make_10q_results()},
    )
    _write_snapshot(
        tmp_path,
        "2026-08-06.json",
        {"date": "20260806", "model": "sonar", "results": _make_10q_results()},
    )
    _write_snapshot(
        tmp_path,
        "2026-08-07.json",
        {"date": "2026-02-30", "model": "sonar", "results": _make_10q_results()},
    )
    _write_snapshot(
        tmp_path,
        "2026-08-08.json",
        {"date": None, "model": "sonar", "results": _make_10q_results()},
    )
    # Valid YYYY-MM-DD snapshots (filenames intentionally out of chronological order)
    _write_snapshot(
        tmp_path,
        "z_early.json",
        {"date": "2026-08-09", "model": "sonar", "results": _make_10q_results()},
    )
    _write_snapshot(
        tmp_path,
        "a_late.json",
        {"date": "2026-12-14", "model": "sonar", "results": _make_10q_results()},
    )

    for mode in ("runs", "iso-week"):
        report = stats.analyze_directory(tmp_path, window=1, mode=mode)
        assert report["summary"]["valid_snapshots"] == 2
        assert report["summary"]["included_snapshots"] == 2
        assert report["summary"]["invalid_snapshots"] == 4
        assert report["summary"]["start_date"] == "2026-08-09"
        assert report["summary"]["end_date"] == "2026-12-14"
        invalid_files = {item["file"]: item["reason"] for item in report["invalid"]}
        assert set(invalid_files) == {
            "2026-08-05.json",
            "2026-08-06.json",
            "2026-08-07.json",
            "2026-08-08.json",
        }
        for reason in invalid_files.values():
            assert "date" in reason.lower()


def test_iso_week_picks_latest_by_ts_then_date_then_filename(tmp_path: Path) -> None:
    # Same day (2026-12-14): earlier ts has lexicographically LATER filename ('z' > 'a').
    # ISO mode must pick the 18:00 run ('a') over the 09:00 run ('z').
    _write_snapshot(
        tmp_path,
        "2026-12-14-z.json",
        {
            "date": "2026-12-14",
            "ts": "2026-12-14T09:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results(),  # 0 generic mentions
        },
    )
    _write_snapshot(
        tmp_path,
        "2026-12-14-a.json",
        {
            "date": "2026-12-14",
            "ts": "2026-12-14T18:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results(
                {
                    HEAD_QUERY: {"egeo_mentioned": True},
                    "open source AEO tools": {"egeo_mentioned": True},
                    "GEO evaluation harness open source": {"egeo_mentioned": True},
                }
            ),  # 3 generic mentions
        },
    )

    # Same day (2026-12-07) with different timezone offsets:
    # 10:00+02:00 == 08:00Z (older), 09:00Z == 09:00Z (newer, despite filename 'a' < 'z').
    _write_snapshot(
        tmp_path,
        "2026-12-07-z.json",
        {
            "date": "2026-12-07",
            "ts": "2026-12-07T10:00:00+02:00",
            "model": "sonar",
            "results": _make_10q_results(),  # 0 generic mentions
        },
    )
    _write_snapshot(
        tmp_path,
        "2026-12-07-a.json",
        {
            "date": "2026-12-07",
            "ts": "2026-12-07T09:00:00Z",
            "model": "sonar",
            "results": _make_10q_results({"open source AEO tools": {"egeo_mentioned": True}}),
        },
    )

    # Tie-breaker 1: identical ts in same ISO week (2026-W49) -> later date wins
    _write_snapshot(
        tmp_path,
        "2026-11-30-z.json",
        {
            "date": "2026-11-30",
            "ts": "2026-12-01T00:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results(),
        },
    )
    _write_snapshot(
        tmp_path,
        "2026-12-01-a.json",
        {
            "date": "2026-12-01",
            "ts": "2026-12-01T00:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results({"GEO evaluation harness open source": {"egeo_mentioned": True}}),
        },
    )

    # Tie-breaker 2: identical ts and date (2026-W48) -> later filename wins
    _write_snapshot(
        tmp_path,
        "2026-11-23-a.json",
        {
            "date": "2026-11-23",
            "ts": "2026-11-23T12:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results(),
        },
    )
    _write_snapshot(
        tmp_path,
        "2026-11-23-b.json",
        {
            "date": "2026-11-23",
            "ts": "2026-11-23T12:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results({HEAD_QUERY: {"egeo_mentioned": True}}),
        },
    )

    report = stats.analyze_directory(tmp_path, window=2, mode="iso-week")
    assert report["summary"]["valid_snapshots"] == 8
    assert report["summary"]["included_snapshots"] == 4
    assert report["summary"]["deduped_same_week"] == 4

    included_files = [row["file"] for row in report["weekly"] if row["included"]]
    assert included_files == [
        "2026-11-23-b.json",
        "2026-12-01-a.json",
        "2026-12-07-a.json",
        "2026-12-14-a.json",
    ]
    # Last 2 ISO weeks (2026-12-07-a + 2026-12-14-a) must have 1 + 3 = 4 generic mentions
    assert report["comparison"]["last_window"]["mentions_generic"] == 4
    assert report["comparison"]["last_window"]["mentions_generic_denom"] == 16
    assert report["comparison"]["last_window"]["mentions_generic_pct"] == 25.0
    assert report["comparison"]["last_window"]["mentions_generic_avg"] == 2.0


def test_rejects_null_or_non_boolean_invalid_field(tmp_path: Path) -> None:
    # Explicit invalid: False is valid
    _write_snapshot(
        tmp_path,
        "2026-12-07.json",
        {
            "date": "2026-12-07",
            "ts": "2026-12-07T13:00:00+00:00",
            "invalid": False,
            "model": "sonar",
            "results": _make_10q_results({HEAD_QUERY: {"egeo_mentioned": True}}),
        },
    )
    # Valid run on 2026-12-14 (2026-W51)
    _write_snapshot(
        tmp_path,
        "2026-12-14.json",
        {
            "date": "2026-12-14",
            "ts": "2026-12-14T13:00:00+00:00",
            "model": "sonar",
            "results": _make_10q_results(
                {
                    HEAD_QUERY: {"egeo_mentioned": True},
                    "open source AEO tools": {"egeo_mentioned": True},
                }
            ),
        },
    )
    # Next day in same ISO week with invalid: None (null) — must be rejected and NOT supersede 2026-12-14
    _write_snapshot(
        tmp_path,
        "2026-12-15.json",
        {
            "date": "2026-12-15",
            "ts": "2026-12-15T13:00:00+00:00",
            "invalid": None,
            "model": "sonar",
            "results": _make_10q_results(),
        },
    )
    # Non-boolean string and int invalid fields
    _write_snapshot(
        tmp_path,
        "2026-12-16.json",
        {
            "date": "2026-12-16",
            "invalid": "false",
            "model": "sonar",
            "results": _make_10q_results(),
        },
    )
    _write_snapshot(
        tmp_path,
        "2026-12-17.json",
        {
            "date": "2026-12-17",
            "invalid": 0,
            "model": "sonar",
            "results": _make_10q_results(),
        },
    )

    for mode in ("runs", "iso-week"):
        report = stats.analyze_directory(tmp_path, window=1, mode=mode)
        assert report["summary"]["valid_snapshots"] == 2
        assert report["summary"]["included_snapshots"] == 2
        assert report["summary"]["invalid_snapshots"] == 3
        assert report["summary"]["end_date"] == "2026-12-14"
        invalid_map = {item["file"]: item["reason"] for item in report["invalid"]}
        assert set(invalid_map) == {"2026-12-15.json", "2026-12-16.json", "2026-12-17.json"}
        for reason in invalid_map.values():
            assert "boolean" in reason.lower()
        assert report["comparison"]["last_window"]["mentions_generic"] == 2
        assert report["comparison"]["last_window"]["mentions_generic_denom"] == 8
        assert report["comparison"]["last_window"]["mentions_generic_pct"] == 25.0
        assert report["comparison"]["last_window"]["mentions_generic_avg"] == 2.0


# --- Finding 5: Fixed query set validation (missing, extra, duplicate queries) ---


def test_rejects_missing_query_from_fixed_set(tmp_path: Path) -> None:
    results = [r for r in _make_10q_results() if r["query"] != HEAD_QUERY]
    _write_snapshot(tmp_path, "2026-12-14.json", {"date": "2026-12-14", "model": "sonar", "results": results})

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 1
    assert "missing" in report["invalid"][0]["reason"].lower()


def test_rejects_unexpected_extra_query(tmp_path: Path) -> None:
    results = _make_10q_results()
    results.append(
        {
            "query": "some unexpected 11th query",
            "egeo_mentioned": False,
            "source_domains": ["github.com"],
            "answer_chars": 500,
        }
    )
    _write_snapshot(tmp_path, "2026-12-14.json", {"date": "2026-12-14", "model": "sonar", "results": results})

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 1
    assert "unexpected" in report["invalid"][0]["reason"].lower()


def test_rejects_duplicate_queries_even_when_count_is_ten(tmp_path: Path) -> None:
    # Duplicate one query (keeping total count == 10 by dropping head query)
    results_10 = [r for r in _make_10q_results() if r["query"] != HEAD_QUERY]
    results_10.append(dict(results_10[0]))
    _write_snapshot(tmp_path, "2026-12-07.json", {"date": "2026-12-07", "model": "sonar", "results": results_10})

    # Duplicate one query on top of all 10 canonical queries (11 items)
    results_11 = _make_10q_results()
    results_11.append(dict(results_11[0]))
    _write_snapshot(tmp_path, "2026-12-14.json", {"date": "2026-12-14", "model": "sonar", "results": results_11})

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 2
    for item in report["invalid"]:
        assert "duplicate" in item["reason"].lower()


# --- Finding 6: Strict field types & answer evidence (no silent coercion) ---


def test_rejects_non_boolean_or_missing_egeo_mentioned(tmp_path: Path) -> None:
    # String "false" (truthy in Python bool())
    _write_snapshot(
        tmp_path,
        "2026-12-07.json",
        {"date": "2026-12-07", "model": "sonar", "results": _make_10q_results({HEAD_QUERY: {"egeo_mentioned": "false"}})},
    )
    # Integer 1
    _write_snapshot(
        tmp_path,
        "2026-12-14.json",
        {"date": "2026-12-14", "model": "sonar", "results": _make_10q_results({HEAD_QUERY: {"egeo_mentioned": 1}})},
    )
    # Missing egeo_mentioned
    missing = _make_10q_results()
    del missing[0]["egeo_mentioned"]
    _write_snapshot(tmp_path, "2026-12-21.json", {"date": "2026-12-21", "model": "sonar", "results": missing})

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 3
    for item in report["invalid"]:
        assert "egeo_mentioned" in item["reason"]


def test_rejects_missing_or_non_list_source_domains(tmp_path: Path) -> None:
    # Missing source_domains
    results_missing = _make_10q_results()
    del results_missing[0]["source_domains"]
    _write_snapshot(tmp_path, "2026-12-07.json", {"date": "2026-12-07", "model": "sonar", "results": results_missing})

    # Non-list source_domains (string)
    results_str = _make_10q_results({HEAD_QUERY: {"source_domains": "egeoagents.com"}})
    _write_snapshot(tmp_path, "2026-12-14.json", {"date": "2026-12-14", "model": "sonar", "results": results_str})

    # List containing non-string element
    results_bad_elem = _make_10q_results({HEAD_QUERY: {"source_domains": ["github.com", 123]}})
    _write_snapshot(tmp_path, "2026-12-21.json", {"date": "2026-12-21", "model": "sonar", "results": results_bad_elem})

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 3
    for item in report["invalid"]:
        assert "source_domains" in item["reason"]


def test_rejects_missing_answer_evidence(tmp_path: Path) -> None:
    results = _make_10q_results()
    del results[0]["answer_chars"]
    _write_snapshot(tmp_path, "2026-12-14.json", {"date": "2026-12-14", "model": "sonar", "results": results})

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 1
    assert "answer evidence" in report["invalid"][0]["reason"].lower()


def test_invalidity_detects_unflagged_empty_and_errors(tmp_path: Path) -> None:
    # Unflagged empty answer
    _write_snapshot(
        tmp_path,
        "2026-09-01.json",
        {
            "date": "2026-09-01",
            "model": "sonar",
            "results": _make_10q_results({HEAD_QUERY: {"answer_chars": 0}}),
        },
    )
    # Query-level error
    _write_snapshot(
        tmp_path,
        "2026-09-08.json",
        {
            "date": "2026-09-08",
            "model": "sonar",
            "results": _make_10q_results({HEAD_QUERY: {"error": "HTTP 502"}}),
        },
    )
    # Malformed JSON
    (tmp_path / "2026-09-15.json").write_text("{not valid json", encoding="utf-8")

    report = stats.analyze_directory(tmp_path)
    assert report["summary"]["valid_snapshots"] == 0
    assert report["summary"]["invalid_snapshots"] == 3
    reasons = {item["date"]: item["reason"] for item in report["invalid"]}
    assert "empty answer" in reasons["2026-09-01"]
    assert "query error" in reasons["2026-09-08"]
    assert "malformed JSON" in reasons["2026-09-15"]


# --- Finding 7: Invalid UTF-8 encoding recorded as invalid without aborting ---


def test_unicode_decode_error_marks_snapshot_invalid_without_aborting(tmp_path: Path) -> None:
    # One valid snapshot + one invalid UTF-8 file
    _write_snapshot(
        tmp_path,
        "2026-08-05.json",
        {"date": "2026-08-05", "model": "sonar", "results": _make_10q_results()},
    )
    (tmp_path / "2026-08-12.json").write_bytes(b"\xff\xfe\x00\x80not-utf8")

    report = stats.analyze_directory(tmp_path, window=1)
    assert report["summary"]["total_files"] == 2
    assert report["summary"]["valid_snapshots"] == 1
    assert report["summary"]["invalid_snapshots"] == 1
    assert report["invalid"][0]["file"] == "2026-08-12.json"
    assert "utf-8" in report["invalid"][0]["reason"].lower()


# --- CLI integration tests with exact aggregate assertions (both modes) ---


def test_cli_markdown_and_json_output_both_modes(tmp_path: Path) -> None:
    fixtures = _make_full_fixtures(tmp_path)

    # Runs mode (markdown)
    md_runs = subprocess.run(
        [sys.executable, str(SCRIPT), str(fixtures), "--format", "markdown", "--window", "2", "--mode", "runs"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "3/16 (18.8%, avg 1.50/8)" in md_runs.stdout
    assert "4/16 (25.0%, avg 2.00/8)" in md_runs.stdout
    assert "7/32 (21.9%, avg 1.75/8)" in md_runs.stdout
    assert "3/32 (9.4%, avg 0.75/8)" in md_runs.stdout
    assert "discarded (invalid)" in md_runs.stdout

    # ISO-week mode (markdown)
    md_iso = subprocess.run(
        [sys.executable, str(SCRIPT), str(fixtures), "--format", "markdown", "--window", "2", "--mode", "iso-week"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "5/16 (31.3%, avg 2.50/8)" in md_iso.stdout
    assert "4/16 (25.0%, avg 2.00/8)" in md_iso.stdout
    assert "5/20 (25.0%, avg 2.50/10)" in md_iso.stdout
    assert "2/16 (12.5%, avg 1.00/8)" in md_iso.stdout
    assert "8/30 (26.7%, avg 2.67/10)" in md_iso.stdout
    assert "5/6 (83.3%, avg 1.67/2)" in md_iso.stdout

    # JSON mode (iso-week)
    json_iso = subprocess.run(
        [sys.executable, str(SCRIPT), str(fixtures), "--format", "json", "--window", "2", "--mode", "iso-week"],
        check=True,
        capture_output=True,
        text=True,
    )
    parsed = json.loads(json_iso.stdout)
    assert parsed["summary"]["mode"] == "iso-week"
    assert parsed["summary"]["valid_snapshots"] == 4
    assert parsed["summary"]["included_snapshots"] == 3
    assert parsed["summary"]["invalid_snapshots"] == 2
    assert parsed["comparison"]["last_window"] == {
        "snapshots": 2,
        "calendar_weeks": 2,
        "start_date": "2026-08-17",
        "end_date": "2026-08-24",
        "mentions_total": 8,
        "mentions_total_denom": 20,
        "mentions_total_avg": 4.0,
        "mentions_total_pct": 40.0,
        "mentions_branded": 4,
        "mentions_branded_denom": 4,
        "mentions_branded_avg": 2.0,
        "mentions_branded_pct": 100.0,
        "branded_all_mentioned_snapshots": 2,
        "mentions_generic": 4,
        "mentions_generic_denom": 16,
        "mentions_generic_avg": 2.0,
        "mentions_generic_pct": 25.0,
        "citations_total": 5,
        "citations_total_denom": 20,
        "citations_total_avg": 2.5,
        "citations_total_pct": 25.0,
        "citations_branded": 3,
        "citations_branded_denom": 4,
        "citations_branded_avg": 1.5,
        "citations_branded_pct": 75.0,
        "citations_generic": 2,
        "citations_generic_denom": 16,
        "citations_generic_avg": 1.0,
        "citations_generic_pct": 12.5,
        "head_query_mentions": 1,
        "head_query_citations": 1,
        "head_query_denom": 2,
    }
    assert parsed["comparison"]["all_valid"]["citations_total"] == 8
    assert parsed["comparison"]["all_valid"]["citations_total_denom"] == 30
    assert parsed["comparison"]["all_valid"]["citations_total_pct"] == 26.7
