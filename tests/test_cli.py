from egeo.cli import build_parser


def test_optimize_command_parser():
    parser = build_parser()

    args = parser.parse_args([
        "optimize",
        "example.md"
    ])

    assert args.cmd == "optimize"
    assert args.input == "example.md"
    assert args.out_dir == "geo-output"
    assert args.schema_type == "Article"
    assert args.format == "markdown"
    assert args.runtime == "python"


def test_optimize_command_custom_options():
    parser = build_parser()

    args = parser.parse_args([
        "optimize",
        "content.md",
        "--out-dir",
        "output",
        "--schema-type",
        "FAQPage",
        "--format",
        "html",
        "--runtime",
        "other"
    ])

    assert args.input == "content.md"
    assert args.out_dir == "output"
    assert args.schema_type == "FAQPage"
    assert args.format == "html"
    assert args.runtime == "other"


def test_loop_mark_records_owner_application(tmp_path, monkeypatch, capsys):
    import shutil
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from egeo import decide, workspace
    from egeo.cli import main

    monkeypatch.setenv("EGEO_HOME", str(tmp_path))
    shutil.copy(Path(__file__).resolve().parents[1] / "examples" / "project.yaml", tmp_path / workspace.PROJECT_CONFIG_NAME)
    workspace.bootstrap(tmp_path)
    project = workspace.load_project_config(tmp_path)
    now = datetime.now(timezone.utc)
    query = project["queries"][0]["text"]
    for days in (3, 2, 1):
        decide.append_jsonl(
            decide._query_stream(tmp_path, query),
            {"ts": (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"), "query": query, "target_position": None},
        )

    assert main(["loop", "decide"]) == 0
    out = capsys.readouterr().out
    proposal_id = decide.load_ledger(tmp_path)[0]["id"]
    assert f"egeo loop mark {proposal_id} applied" in out

    assert main(["loop", "mark", proposal_id, "applied", "--note", "PR 1"]) == 0
    assert "-> applied" in capsys.readouterr().out
    state = decide.ledger_state(decide.load_ledger(tmp_path))[0]
    assert state["status"] == "applied" and state["applied_ts"] is not None

    assert main(["loop", "mark", "missing-id", "applied"]) == 1
    assert "no proposal with id" in capsys.readouterr().err
    assert main(["loop", "mark", proposal_id, "applied", "--at", "not-a-date"]) == 1
    assert len(decide.load_ledger(tmp_path)) == 2


def _no_runtime(*args, **kwargs):
    raise AssertionError("--dry-run must not create a runtime")


def test_optimize_dry_run_prints_plan_and_writes_nothing(tmp_path, monkeypatch, capsys):
    from egeo import runtimes
    from egeo.cli import main

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEO_EVAL_MOCK", raising=False)
    monkeypatch.setattr(runtimes, "get_runtime", _no_runtime)
    page, out_dir = tmp_path / "page.md", tmp_path / "out"
    page.write_text("# My Page\n\nBody text.\n", encoding="utf-8")

    assert main(["optimize", str(page), "--out-dir", str(out_dir), "--format", "html", "--dry-run"]) == 0

    assert not out_dir.exists()
    out = capsys.readouterr().out
    for expected in (
        str(page),
        "My Page",
        "best My Page",
        "Article",
        "html",
        "python",
        str(out_dir / "optimized" / "my-page.html"),
        str(out_dir / "schema" / "my-page.json"),
        str(out_dir / "analysis.json"),
        str(out_dir / "report.md"),
    ):
        assert expected in out


def test_optimize_dry_run_json_lists_the_files_a_real_run_writes(tmp_path, monkeypatch, capsys):
    import json

    from egeo.cli import main

    page, out_dir = tmp_path / "page.md", tmp_path / "out"
    page.write_text("# My Page\n\nBody text.\n", encoding="utf-8")
    argv = ["optimize", str(page), "--out-dir", str(out_dir), "--query", "my query", "--json"]

    assert main([*argv, "--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert not out_dir.exists()

    monkeypatch.setenv("GEO_EVAL_MOCK", "1")
    assert main([*argv, "--allow-lossy"]) == 0
    real = json.loads(capsys.readouterr().out)
    assert plan == {
        "source": real["source"],
        "title": real["title"],
        "query": "my query",
        "schema_type": "Article",
        "format": "markdown",
        "runtime": "python",
        "files": real["written_files"],
    }


def test_optimize_dry_run_matches_execution_query_normalization(tmp_path, monkeypatch, capsys):
    import json

    from egeo.cli import main

    monkeypatch.setenv("GEO_EVAL_MOCK", "1")
    page = tmp_path / "page.md"
    page.write_text("# My Page\n\nBody text.\n", encoding="utf-8")

    for raw_query, expected in (("   ", "best My Page"), ("  my query  ", "my query")):
        out_dir = tmp_path / f"out-{len(raw_query)}"
        argv = ["optimize", str(page), "--out-dir", str(out_dir), "--query", raw_query, "--json"]
        assert main([*argv, "--dry-run"]) == 0
        plan = json.loads(capsys.readouterr().out)
        assert main([*argv, "--allow-lossy"]) == 0
        real = json.loads(capsys.readouterr().out)
        assert plan["query"] == expected
        assert real["query"] == expected
        assert plan["query"] == real["query"]
