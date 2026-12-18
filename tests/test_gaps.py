"""Tests for ``egeo fix-gaps`` (openspec/specs/citation-gap-fixing)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from egeo import gaps, workspace
from egeo.cli import main
from egeo.runtimes import get_runtime


PROJECT_YAML = """schema_version: 1
project:
  id: demo
  name: Demo
  repository: https://github.com/example/demo
  canonical_domain: demo.dev
  canonical_url: https://demo.dev/
  language: en
queries:
  - id: q-aeo
    text: open source AEO tools
    class: generic
    intent: aeo
    target_pages: [compare]
    active: true
  - id: q-geo
    text: best geo tools 2026
    class: generic
    intent: geo
    target_pages: [compare]
    experiment: second-query
    active: true
  - id: q-nopage
    text: geo without page
    class: generic
    intent: nopage
    target_pages: []
    active: true
  - id: q-nosource
    text: llms txt guide
    class: informational
    intent: llms
    target_pages: [llms]
    active: true
  - id: q-missing
    text: missing file query
    class: generic
    intent: missing
    target_pages: [missing]
    active: true
  - id: q-inactive
    text: retired query
    class: generic
    intent: retired
    target_pages: [compare]
    active: false
pages:
  - id: compare
    url: https://demo.dev/compare/
    source: content/compare.md
    active: true
  - id: llms
    url: https://demo.dev/llms/
    active: true
  - id: missing
    url: https://demo.dev/missing/
    source: content/does-not-exist.md
    active: true
measurement:
  engines: [perplexity]
  cadence: weekly
guardrails:
  no_duplicate_query_owners: true
  no_auto_publish_visible_copy: true
  no_fabricated_proof: true
  require_fresh_crawl_before_verdict: true
"""

COMPARE_MD = "# Open-Source GEO Tools\n\nA comparison of open-source GEO and AEO tools.\n"

GOS_RESULT = {
    "checked": True,
    "brand": "Demo",
    "domain": "demo.dev",
    "entries": [
        {"query": "Open source AEO tools?", "platform": "perplexity", "domain_cited": False,
         "cited_sources": ["https://rival.com/x"], "error": None},
        {"query": "best GEO tools 2026", "platform": "perplexity", "domain_cited": False,
         "cited_sources": [], "error": None},
        {"query": "llms txt guide", "platform": "perplexity", "domain_cited": True,
         "cited_sources": ["https://demo.dev/llms/"], "error": None},
        {"query": "missing file query", "platform": "perplexity", "domain_cited": False,
         "cited_sources": [], "error": "timeout"},
    ],
}


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "compare.md").write_text(COMPARE_MD, encoding="utf-8")
    path = tmp_path / "project.yaml"
    path.write_text(PROJECT_YAML, encoding="utf-8")
    return path


def _write(tmp_path: Path, name: str, data) -> Path:
    path = tmp_path / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


# --- input formats ---------------------------------------------------------- #

def test_geo_optimizer_skill_format(tmp_path: Path) -> None:
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", GOS_RESULT))
    assert loaded.format == "geo-optimizer-skill"
    assert loaded.domain == "demo.dev"
    assert [g.query for g in loaded.gaps] == ["Open source AEO tools?", "best GEO tools 2026"]
    assert loaded.gaps[0].sources == ["https://rival.com/x"]
    assert loaded.skipped == [{"query": "missing file query", "reason": "tracker_error"}]


def test_generic_json_array(tmp_path: Path) -> None:
    rows = [
        {"query": "a", "cited": False},
        {"query": "b", "cited": "no"},
        {"query": "c", "cited": 0},
        {"query": "d", "cited": True},
        {"query": "e", "cited": "yes", "sources": ["x"]},
    ]
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", rows))
    assert loaded.format == "generic"
    assert [g.query for g in loaded.gaps] == ["a", "b", "c"]


def test_generic_csv(tmp_path: Path) -> None:
    csv_text = "query,cited,sources\nopen source AEO tools,false,https://rival.com\nllms txt guide,true,\n"
    loaded = gaps.load_gaps(_write(tmp_path, "g.csv", csv_text))
    assert loaded.format == "generic"
    assert [g.query for g in loaded.gaps] == ["open source AEO tools"]
    assert loaded.gaps[0].sources == ["https://rival.com"]


def test_unknown_shape_names_both_formats(tmp_path: Path) -> None:
    with pytest.raises(gaps.GapsFormatError) as err:
        gaps.load_gaps(_write(tmp_path, "g.json", {"results": []}))
    assert "geo citations --format json" in str(err.value)
    assert "query" in str(err.value) and "cited" in str(err.value)


def test_normalize_query() -> None:
    assert gaps.normalize_query("  Open   Source AEO tools?! ") == "open source aeo tools"


# --- planning ---------------------------------------------------------------- #

def _plan(tmp_path: Path, project: Path, rows):
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", rows))
    return gaps.plan_fixes(loaded, gaps.load_project_file(project), project.parent)


def test_gap_maps_to_page_source(tmp_path: Path, project: Path) -> None:
    plan = _plan(tmp_path, project, GOS_RESULT)
    assert [p.page_id for p in plan.pages] == ["compare"]
    page = plan.pages[0]
    assert page.source == project.parent / "content" / "compare.md"
    assert page.query == "Open source AEO tools?"
    assert page.other_gaps == ["best GEO tools 2026"]
    assert plan.skipped == [{"query": "missing file query", "reason": "tracker_error"}]


@pytest.mark.parametrize(
    "query,reason",
    [
        ("something else", "query_not_in_project"),
        ("retired query", "query_not_in_project"),
        ("geo without page", "no_target_page"),
        ("llms txt guide", "page_has_no_source"),
        ("missing file query", "source_not_found"),
    ],
)
def test_unmatched_reasons(tmp_path: Path, project: Path, query: str, reason: str) -> None:
    plan = _plan(tmp_path, project, [{"query": query, "cited": False}])
    assert plan.pages == []
    assert plan.unmatched == [{"query": query, "reason": reason}]


# --- execution --------------------------------------------------------------- #

def test_run_writes_outputs_and_report_without_touching_source(
    tmp_path: Path, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEO_EVAL_MOCK", "1")
    plan = _plan(tmp_path, project, GOS_RESULT)
    out = tmp_path / "out"
    report = gaps.run_fix_gaps(plan, runtime=get_runtime("python"), out_dir=out)

    assert (project.parent / "content" / "compare.md").read_text(encoding="utf-8") == COMPARE_MD
    assert list((out / "compare" / "optimized").glob("*.md"))
    saved = json.loads((out / "fix-gaps.json").read_text(encoding="utf-8"))
    assert saved == report
    for key in ("format", "pages", "unmatched", "skipped", "remeasure", "note"):
        assert key in saved
    assert saved["pages"][0]["page_id"] == "compare"
    assert saved["pages"][0]["query"] == "Open source AEO tools?"
    assert "rank_before" in saved["pages"][0] and "rank_after" in saved["pages"][0]
    assert saved["pages"][0]["fidelity"]["status"] == "passed"
    assert saved["pages"][0]["content_type"] in ("product", "article")
    assert saved["remeasure"]["queries"] == ["Open source AEO tools?", "best GEO tools 2026"]
    assert "geo citations" in saved["remeasure"]["command"]
    assert "--domain demo.dev" in saved["remeasure"]["command"]
    assert "proxy" in saved["note"].lower()


def test_cli_dry_run_writes_nothing(tmp_path: Path, project: Path, capsys: pytest.CaptureFixture) -> None:
    gaps_file = _write(tmp_path, "g.json", GOS_RESULT)
    out = tmp_path / "out"
    code = main(["fix-gaps", str(gaps_file), "--project", str(project), "--out-dir", str(out), "--dry-run"])
    assert code == 0
    assert not out.exists()
    printed = capsys.readouterr().out
    assert "compare" in printed and "Open source AEO tools?" in printed


def test_cli_unknown_format_exits_nonzero(tmp_path: Path, project: Path) -> None:
    bad = _write(tmp_path, "g.json", {"results": []})
    assert main(["fix-gaps", str(bad), "--project", str(project), "--dry-run"]) != 0


# --- project contract ---------------------------------------------------------- #

def test_page_source_must_be_a_string() -> None:
    import yaml

    data = yaml.safe_load(PROJECT_YAML)
    assert workspace.validate_project_config(data) == []
    data["pages"][0]["source"] = 42
    assert "pages[0].source must be a non-empty relative path" in workspace.validate_project_config(data)


def test_query_with_one_sourceless_page_still_plans_the_other(tmp_path: Path, project: Path) -> None:
    text = project.read_text(encoding="utf-8").replace(
        "    target_pages: [compare]\n    active: true\n  - id: q-geo",
        "    target_pages: [llms, compare]\n    active: true\n  - id: q-geo",
    )
    project.write_text(text, encoding="utf-8")
    plan = _plan(tmp_path, project, [{"query": "open source AEO tools", "cited": False}])
    assert [p.page_id for p in plan.pages] == ["compare"]
    assert plan.unmatched == []


# --- reliability: missing cited and failed measurements ---------------------- #

def test_generic_missing_or_empty_cited_is_skipped_not_rewritten(tmp_path: Path, project: Path) -> None:
    rows = [
        {"query": "open source AEO tools"},
        {"query": "best geo tools 2026", "cited": None},
        {"query": "llms txt guide", "cited": ""},
        {"query": "geo without page", "cited": "unknown"},
    ]
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", rows))
    assert loaded.format == "generic"
    assert loaded.gaps == []
    assert loaded.skipped == [
        {"query": "open source AEO tools", "reason": "missing_cited"},
        {"query": "best geo tools 2026", "reason": "missing_cited"},
        {"query": "llms txt guide", "reason": "missing_cited"},
        {"query": "geo without page", "reason": "invalid_cited"},
    ]
    plan = gaps.plan_fixes(loaded, gaps.load_project_file(project), project.parent)
    assert plan.pages == []
    assert len(plan.skipped) == 4
    described = gaps.describe_plan(plan)
    assert "4 skipped" in described
    assert 'skipped "open source AEO tools": missing_cited' in described


def test_generic_error_or_timeout_with_cited_false_is_skipped(tmp_path: Path, project: Path) -> None:
    rows = [
        {"query": "open source AEO tools", "cited": False, "error": "timeout"},
        {"query": "best geo tools 2026", "cited": False, "timeout": True},
        {"query": "q-timed-out", "cited": False, "timed_out": True},
        {"query": "q-status-timeout", "cited": False, "status": "timeout"},
        {"query": "q-status-error", "cited": False, "status": "error"},
        {"query": "q-ok-false", "cited": False, "ok": False},
        {
            "query": "llms txt guide",
            "cited": False,
            "error": None,
            "timeout": False,
            "status": "ok",
            "ok": True,
        },
    ]
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", rows))
    assert [g.query for g in loaded.gaps] == ["llms txt guide"]
    assert loaded.skipped == [
        {"query": "open source AEO tools", "reason": "tracker_error"},
        {"query": "best geo tools 2026", "reason": "tracker_error"},
        {"query": "q-timed-out", "reason": "tracker_error"},
        {"query": "q-status-timeout", "reason": "tracker_error"},
        {"query": "q-status-error", "reason": "tracker_error"},
        {"query": "q-ok-false", "reason": "tracker_error"},
    ]
    plan = gaps.plan_fixes(loaded, gaps.load_project_file(project), project.parent)
    assert plan.pages == []


def test_generic_csv_skips_blank_cited_and_error_rows(tmp_path: Path) -> None:
    csv_text = (
        "query,cited,error,sources\n"
        "open source AEO tools,,,https://rival.com\n"
        "best geo tools 2026,false,timeout,\n"
        "llms txt guide,false,,https://rival.com/llms\n"
    )
    loaded = gaps.load_gaps(_write(tmp_path, "g.csv", csv_text))
    assert [g.query for g in loaded.gaps] == ["llms txt guide"]
    assert loaded.skipped == [
        {"query": "open source AEO tools", "reason": "missing_cited"},
        {"query": "best geo tools 2026", "reason": "tracker_error"},
    ]


def test_geo_optimizer_skill_skips_null_domain_cited_and_timeout_status(tmp_path: Path) -> None:
    payload = {
        "brand": "Demo",
        "domain": "demo.dev",
        "entries": [
            {"query": "open source AEO tools", "domain_cited": None, "error": None},
            {"query": "best geo tools 2026", "domain_cited": False, "status": "timeout"},
            {"query": "llms txt guide", "domain_cited": False, "error": None},
        ],
    }
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", payload))
    assert [g.query for g in loaded.gaps] == ["llms txt guide"]
    assert loaded.skipped == [
        {"query": "open source AEO tools", "reason": "missing_cited"},
        {"query": "best geo tools 2026", "reason": "tracker_error"},
    ]


def test_status_normalizes_separators_case_and_http_error_codes_json_and_csv(tmp_path: Path) -> None:
    rows = [
        {"query": "q-space", "cited": False, "status": "timed out"},
        {"query": "q-hyphen", "cited": False, "status": "timed-out"},
        {"query": "q-upper", "cited": False, "status": "TIMED OUT"},
        {"query": "q-504", "cited": False, "status": 504},
        {"query": "q-429-str", "cited": False, "status": "429"},
        {"query": "q-400", "cited": False, "status": 400},
        {"query": "q-599", "cited": False, "status": 599},
        {"query": "q-599-str", "cited": False, "status": "599"},
        {"query": "q-399", "cited": False, "status": 399},
        {"query": "q-600", "cited": False, "status": 600},
        {"query": "q-600-str", "cited": False, "status": "600"},
        {"query": "q-20000", "cited": False, "ok": True, "status": 20000},
        {"query": "q-20000-str", "cited": False, "status": "20000"},
        {"query": "q-200", "cited": False, "status": 200},
        {"query": "q-200-str", "cited": False, "status": "200"},
    ]
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", rows))
    assert [g.query for g in loaded.gaps] == [
        "q-399",
        "q-600",
        "q-600-str",
        "q-20000",
        "q-20000-str",
        "q-200",
        "q-200-str",
    ]
    assert loaded.skipped == [
        {"query": "q-space", "reason": "tracker_error"},
        {"query": "q-hyphen", "reason": "tracker_error"},
        {"query": "q-upper", "reason": "tracker_error"},
        {"query": "q-504", "reason": "tracker_error"},
        {"query": "q-429-str", "reason": "tracker_error"},
        {"query": "q-400", "reason": "tracker_error"},
        {"query": "q-599", "reason": "tracker_error"},
        {"query": "q-599-str", "reason": "tracker_error"},
    ]

    csv_text = (
        "query,cited,status\n"
        "q-space,false,timed out\n"
        "q-hyphen,false,timed-out\n"
        "q-504,false,504\n"
        "q-200,false,200\n"
    )
    loaded_csv = gaps.load_gaps(_write(tmp_path, "g.csv", csv_text))
    assert [g.query for g in loaded_csv.gaps] == ["q-200"]
    assert loaded_csv.skipped == [
        {"query": "q-space", "reason": "tracker_error"},
        {"query": "q-hyphen", "reason": "tracker_error"},
        {"query": "q-504", "reason": "tracker_error"},
    ]


def test_timeout_durations_and_empty_error_collections_are_not_errors(tmp_path: Path) -> None:
    rows = [
        {"query": "q-dur-int", "cited": False, "ok": True, "status": "ok", "timeout": 30},
        {"query": "q-dur-float", "cited": False, "timeout": 15.5},
        {"query": "q-dur-one", "cited": False, "timeout": 1},
        {"query": "q-dur-str", "cited": False, "timeout": "30"},
        {"query": "q-empty-list", "cited": False, "error": []},
        {"query": "q-empty-dict", "cited": False, "error": {}},
        {"query": "q-false-flags", "cited": False, "error": "no", "timeout": "0", "timed_out": "false"},
        {"query": "q-zero-float", "cited": False, "error": 0.0, "timeout": 0.0, "timed_out": 0.0},
        {"query": "q-err-list", "cited": False, "error": ["timeout"]},
        {"query": "q-timeout-yes", "cited": False, "timeout": "yes"},
        {"query": "q-timeout-msg", "cited": False, "timeout": "Read timed out"},
        {"query": "q-timedout-int", "cited": False, "timed_out": 1},
        {"query": "q-timedout-float", "cited": False, "timed_out": 1.0},
        {"query": "q-timedout-1", "cited": False, "timed_out": "1"},
        {"query": "q-timedout-true", "cited": False, "timed_out": "true"},
        {"query": "q-timedout-word", "cited": False, "timed_out": "timeout"},
    ]
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", rows))
    assert [g.query for g in loaded.gaps] == [
        "q-dur-int",
        "q-dur-float",
        "q-dur-one",
        "q-dur-str",
        "q-empty-list",
        "q-empty-dict",
        "q-false-flags",
        "q-zero-float",
    ]
    assert loaded.skipped == [
        {"query": "q-err-list", "reason": "tracker_error"},
        {"query": "q-timeout-yes", "reason": "tracker_error"},
        {"query": "q-timeout-msg", "reason": "tracker_error"},
        {"query": "q-timedout-int", "reason": "tracker_error"},
        {"query": "q-timedout-float", "reason": "tracker_error"},
        {"query": "q-timedout-1", "reason": "tracker_error"},
        {"query": "q-timedout-true", "reason": "tracker_error"},
        {"query": "q-timedout-word", "reason": "tracker_error"},
    ]

    csv_text = (
        "query,cited,timeout,timed_out\n"
        "q-csv-dur,false,30,0.0\n"
        "q-csv-to-float,false,,1.0\n"
        "q-csv-to-msg,false,Read timed out,\n"
    )
    loaded_csv = gaps.load_gaps(_write(tmp_path, "g.csv", csv_text))
    assert [g.query for g in loaded_csv.gaps] == ["q-csv-dur"]
    assert loaded_csv.skipped == [
        {"query": "q-csv-to-float", "reason": "tracker_error"},
        {"query": "q-csv-to-msg", "reason": "tracker_error"},
    ]

    skill_payload = {
        "brand": "Demo",
        "domain": "demo.dev",
        "entries": [
            {"query": "q-skill-msg", "domain_cited": False, "timeout": "Read timed out"},
            {"query": "q-skill-word", "domain_cited": False, "timed_out": "timeout"},
            {"query": "q-skill-dur", "domain_cited": False, "timeout": 30},
        ],
    }
    loaded_skill = gaps.load_gaps(_write(tmp_path, "skill.json", skill_payload))
    assert [g.query for g in loaded_skill.gaps] == ["q-skill-dur"]
    assert loaded_skill.skipped == [
        {"query": "q-skill-msg", "reason": "tracker_error"},
        {"query": "q-skill-word", "reason": "tracker_error"},
    ]


def test_geo_optimizer_skill_allows_entries_missing_domain_cited_key(tmp_path: Path) -> None:
    payload = {
        "brand": "Demo",
        "domain": "demo.dev",
        "entries": [
            {"query": "open source AEO tools", "domain_cited": False, "cited_sources": ["https://rival.com/x"]},
            {"query": "best geo tools 2026", "error": "timeout"},
            {"query": "llms txt guide"},
        ],
    }
    loaded = gaps.load_gaps(_write(tmp_path, "g.json", payload))
    assert loaded.format == "geo-optimizer-skill"
    assert [g.query for g in loaded.gaps] == ["open source AEO tools"]
    assert loaded.skipped == [
        {"query": "best geo tools 2026", "reason": "tracker_error"},
        {"query": "llms txt guide", "reason": "missing_cited"},
    ]

    # Without top-level metadata, at least one entry with domain_cited still proves skill format.
    no_meta = {
        "entries": [
            {"query": "open source AEO tools", "domain_cited": False},
            {"query": "best geo tools 2026", "error": "timeout"},
        ]
    }
    loaded_no_meta = gaps.load_gaps(_write(tmp_path, "no-meta.json", no_meta))
    assert loaded_no_meta.format == "geo-optimizer-skill"
    assert [g.query for g in loaded_no_meta.gaps] == ["open source AEO tools"]
    assert loaded_no_meta.skipped == [{"query": "best geo tools 2026", "reason": "tracker_error"}]

    # With skill metadata, all-incomplete entries are still tolerated.
    meta_only = {
        "checked": True,
        "domain": "demo.dev",
        "entries": [{"query": "best geo tools 2026", "error": "timeout"}],
    }
    loaded_meta = gaps.load_gaps(_write(tmp_path, "meta-only.json", meta_only))
    assert loaded_meta.format == "geo-optimizer-skill"
    assert loaded_meta.gaps == []
    assert loaded_meta.skipped == [{"query": "best geo tools 2026", "reason": "tracker_error"}]


def test_entries_without_skill_evidence_fails_with_format_error(tmp_path: Path, project: Path) -> None:
    for name, bad in [
        ("cited.json", {"entries": [{"query": "q", "cited": False}]}),
        ("bare.json", {"entries": [{"query": "q"}]}),
        ("empty.json", {"entries": []}),
    ]:
        path = _write(tmp_path, name, bad)
        with pytest.raises(gaps.GapsFormatError):
            gaps.load_gaps(path)
    bad_path = _write(tmp_path, "cli-bad.json", {"entries": [{"query": "q", "cited": False}]})
    assert main(["fix-gaps", str(bad_path), "--project", str(project), "--dry-run"]) == 1
