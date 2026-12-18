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


def _write_snapshot(directory: Path, filename: str, payload: dict) -> Path:
    path = directory / filename
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_minimal_fixtures(tmp_path: Path) -> Path:
    """Create 3 minimal invented snapshots: 2 valid + 1 invalid (empty answers)."""
    # Snapshot 1 (valid): branded mention with own-domain citation; generic mention WITHOUT own-domain citation;
    # and a generic query with an unrelated 'egeo-group.com' domain (must NOT count as own-domain citation).
    _write_snapshot(
        tmp_path,
        "2026-08-01.json",
        {
            "date": "2026-08-01",
            "model": "sonar",
            "results": [
                {
                    "query": HEAD_QUERY,
                    "egeo_mentioned": False,
                    "source_domains": ["github.com", "egeo-group.com"],
                    "answer_chars": 900,
                },
                {
                    "query": "open source AEO tools",
                    "egeo_mentioned": True,
                    "source_domains": ["github.com", "libhunt.com"],
                    "answer_chars": 850,
                },
                {
                    "query": "eGEOagents",
                    "egeo_mentioned": True,
                    "source_domains": ["www.egeoagents.com", "github.com"],
                    "answer_chars": 600,
                },
            ],
        },
    )

    # Snapshot 2 (invalid): empty answers (answer_chars == 0) + explicit invalid flag.
    _write_snapshot(
        tmp_path,
        "2026-08-08.invalid.json",
        {
            "date": "2026-08-08",
            "model": "sonar",
            "invalid": True,
            "invalid_reason": "all queries returned empty answers",
            "results": [
                {
                    "query": HEAD_QUERY,
                    "egeo_mentioned": False,
                    "source_domains": [],
                    "answer_chars": 0,
                },
                {
                    "query": "open source AEO tools",
                    "egeo_mentioned": False,
                    "source_domains": [],
                    "answer_chars": 0,
                },
                {
                    "query": "eGEOagents",
                    "egeo_mentioned": False,
                    "source_domains": [],
                    "answer_chars": 0,
                },
            ],
        },
    )

    # Snapshot 3 (valid): head query cited on own domain WITHOUT mention; generic AEO mentioned AND cited;
    # branded mentioned without own-domain citation.
    _write_snapshot(
        tmp_path,
        "2026-08-15.json",
        {
            "date": "2026-08-15",
            "model": "sonar",
            "results": [
                {
                    "query": HEAD_QUERY,
                    "egeo_mentioned": False,
                    "source_domains": ["docs.egeoagents.com", "github.com"],
                    "answer_chars": 1100,
                },
                {
                    "query": "open source AEO tools",
                    "egeo_mentioned": True,
                    "source_domains": ["egeoagents.com"],
                    "answer_chars": 950,
                },
                {
                    "query": "eGEOagents",
                    "egeo_mentioned": True,
                    "source_domains": ["github.com"],
                    "answer_chars": 500,
                },
            ],
        },
    )
    return tmp_path


def test_mentions_vs_citations_and_branded_vs_generic(tmp_path: Path) -> None:
    fixtures = _make_minimal_fixtures(tmp_path)
    report = stats.analyze_directory(fixtures, window=1)

    assert report["summary"]["total_files"] == 3
    assert report["summary"]["valid_snapshots"] == 2
    assert report["summary"]["invalid_snapshots"] == 1
    assert report["summary"]["start_date"] == "2026-08-01"
    assert report["summary"]["end_date"] == "2026-08-15"

    # Invalid snapshot recorded with its reason and excluded from aggregates
    assert len(report["invalid"]) == 1
    assert report["invalid"][0]["date"] == "2026-08-08"
    assert "empty answers" in report["invalid"][0]["reason"]

    # Weekly rows include all 3 files in chronological order
    weekly = report["weekly"]
    assert [w["date"] for w in weekly] == ["2026-08-01", "2026-08-08", "2026-08-15"]
    assert weekly[1]["valid"] is False

    # 2026-08-01: 2/3 mentions (1 branded, 1 generic); 1/3 own-domain citations (1 branded, 0 generic)
    w0 = weekly[0]
    assert w0["mentions_total"] == 2
    assert w0["mentions_branded"] == 1
    assert w0["mentions_generic"] == 1
    assert w0["citations_total"] == 1
    assert w0["citations_branded"] == 1
    assert w0["citations_generic"] == 0
    assert w0["head_query_mentioned"] is False
    assert w0["head_query_cited"] is False

    # 2026-08-15: 2/3 mentions (1 branded, 1 generic); 2/3 own-domain citations (0 branded, 2 generic)
    w2 = weekly[2]
    assert w2["mentions_total"] == 2
    assert w2["mentions_branded"] == 1
    assert w2["mentions_generic"] == 1
    assert w2["citations_total"] == 2
    assert w2["citations_branded"] == 0
    assert w2["citations_generic"] == 2
    assert w2["head_query_mentioned"] is False
    assert w2["head_query_cited"] is True

    # First-1 vs Last-1 comparison
    first = report["comparison"]["first_window"]
    last = report["comparison"]["last_window"]
    assert first["start_date"] == "2026-08-01"
    assert first["citations_generic"] == 0
    assert last["start_date"] == "2026-08-15"
    assert last["citations_generic"] == 2

    # Per-query breakdown for last window (2026-08-15 only)
    by_q = {row["query"]: row for row in report["per_query_last_window"]}
    assert by_q[HEAD_QUERY]["type"] == "generic"
    assert by_q[HEAD_QUERY]["mentions"] == 0
    assert by_q[HEAD_QUERY]["citations"] == 1
    assert by_q["eGEOagents"]["type"] == "branded"
    assert by_q["eGEOagents"]["mentions"] == 1
    assert by_q["eGEOagents"]["citations"] == 0


def test_invalidity_detects_unflagged_empty_and_errors(tmp_path: Path) -> None:
    # Unflagged empty answer
    _write_snapshot(
        tmp_path,
        "2026-09-01.json",
        {
            "date": "2026-09-01",
            "model": "sonar",
            "results": [
                {"query": "eGEOagents", "egeo_mentioned": False, "source_domains": [], "answer_chars": 0}
            ],
        },
    )
    # Query-level error
    _write_snapshot(
        tmp_path,
        "2026-09-08.json",
        {
            "date": "2026-09-08",
            "model": "sonar",
            "results": [
                {
                    "query": "eGEOagents",
                    "egeo_mentioned": False,
                    "source_domains": [],
                    "answer_chars": 120,
                    "error": "HTTP 502",
                }
            ],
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


def test_cli_markdown_and_json_output(tmp_path: Path) -> None:
    fixtures = _make_minimal_fixtures(tmp_path)

    md_proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(fixtures), "--format", "markdown", "--window", "1"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "## Weekly snapshots" in md_proc.stdout
    assert "discarded (invalid)" in md_proc.stdout
    assert "egeoagents.com" in md_proc.stdout

    json_proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(fixtures), "--format", "json", "--window", "1"],
        check=True,
        capture_output=True,
        text=True,
    )
    parsed = json.loads(json_proc.stdout)
    assert parsed["summary"]["valid_snapshots"] == 2
    assert parsed["summary"]["invalid_snapshots"] == 1
