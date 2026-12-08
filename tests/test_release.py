"""scripts/release.py: one patch release per merged change (CONTRIBUTING.md, Versioning and releases)."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)

CHANGELOG = """# Changelog

## [Unreleased]
{unreleased}
## [2.5.0] - 2026-12-08

### Added
- Something old.
"""


def _repo(tmp_path: Path, unreleased: str = "") -> Path:
    (tmp_path / "egeo").mkdir()
    (tmp_path / "site" / "public").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "egeo"\nversion = "2.5.0"\n', encoding="utf-8")
    (tmp_path / "egeo" / "__init__.py").write_text('"""egeo."""\n__version__ = "2.5.0"\n', encoding="utf-8")
    (tmp_path / "site" / "public" / "llms-full.txt").write_text("## CLI (egeo, v2.5.0)\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG.format(unreleased=unreleased), encoding="utf-8")
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)  # noqa: E731
    run("init", "-q", "-b", "main")
    run("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    run("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    run("tag", "v2.5.0")
    return tmp_path


def _commit(root: Path, path: str, text: str, msg: str = "change") -> None:
    f = root / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", msg], cwd=root, check=True)


@pytest.mark.parametrize("level,expected", [("patch", (2, 5, 1)), ("minor", (2, 6, 0)), ("major", (3, 0, 0))])
def test_next_version(level, expected):
    assert release.next_version((2, 5, 0), level) == expected


def test_level_from_labels():
    assert release.level_from_labels([]) == "patch"
    assert release.level_from_labels(["enhancement", "release:minor"]) == "minor"
    assert release.level_from_labels(["release:minor", "release:major"]) == "major"
    assert release.level_from_labels(["release:minor", "release:skip"]) is None


def test_entries_reads_multiline_bullets():
    block = "\n### Added\n- One line.\n- Two\n  lines.\n\n### Fixed\n- Three.\n"
    assert release.entries(block) == ["One line.", "Two lines.", "Three."]
    assert release.entries("\n### Added\n\n") == []


def test_bump_moves_unreleased_and_writes_version_everywhere(tmp_path):
    root = _repo(tmp_path, "\n### Fixed\n- A fix.\n")
    assert release.bump("patch", root=root, date="2026-12-09") == "2.5.1"
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [Unreleased]\n\n## [2.5.1] - 2026-12-09\n\n### Fixed\n- A fix.\n" in changelog
    assert release.entries(release.unreleased_block(changelog)) == []
    assert 'version = "2.5.1"' in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert '__version__ = "2.5.1"' in (root / "egeo" / "__init__.py").read_text(encoding="utf-8")
    assert "## CLI (egeo, v2.5.1)" in (root / "site" / "public" / "llms-full.txt").read_text(encoding="utf-8")
    assert release.section_notes(changelog, "2.5.1") == "### Fixed\n- A fix.\n"


def test_bump_refuses_empty_unreleased(tmp_path):
    root = _repo(tmp_path)
    with pytest.raises(release.ReleaseError, match="nothing to release"):
        release.bump("patch", root=root)


def test_plan_releases_only_package_changes_with_entries(tmp_path):
    root = _repo(tmp_path)
    _commit(root, "docs/x.md", "docs only")
    assert release.plan("v2.5.0", [], root=root)["release"] is False  # no entries

    _commit(root, "CHANGELOG.md", CHANGELOG.format(unreleased="\n### Changed\n- Site copy.\n"))
    out = release.plan("v2.5.0", [], root=root)
    assert (out["release"], out["reason"]) == (False, "no package change since v2.5.0")

    _commit(root, "egeo/cli.py", "print('x')\n")
    out = release.plan("v2.5.0", [], root=root)
    assert (out["release"], out["level"], out["version"]) == (True, "patch", "2.5.1")
    assert release.plan("v2.5.0", ["release:minor"], root=root)["version"] == "2.6.0"
    assert release.plan("v2.5.0", ["release:skip"], root=root)["release"] is False


def test_check_pr_requires_an_unreleased_entry_for_package_changes(tmp_path):
    root = _repo(tmp_path)
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()

    _commit(root, "tests/test_x.py", "x = 1\n")
    assert release.check_pr(base, [], root=root)[0] is True  # tests are not the package

    _commit(root, "collectors/serp.py", "x = 1\n")
    ok, message = release.check_pr(base, [], root=root)
    assert not ok and "CHANGELOG.md" in message and "collectors/serp.py" in message
    assert release.check_pr(base, ["no-changelog"], root=root)[0] is True

    _commit(root, "CHANGELOG.md", CHANGELOG.format(unreleased="\n### Fixed\n- Serp fix.\n"))
    assert release.check_pr(base, [], root=root) == (True, "1 new entry under [Unreleased]")


def test_repository_version_files_agree():
    """The bump touches these files; they must start out in sync."""
    version = release._fmt(release.current_version())
    assert f'__version__ = "{version}"' in (ROOT / "egeo" / "__init__.py").read_text(encoding="utf-8")
    assert f"## CLI (egeo, v{version})" in (ROOT / "site" / "public" / "llms-full.txt").read_text(encoding="utf-8")
    assert f"## [{version}] - " in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def _release_jobs() -> dict:
    path = ROOT / ".github" / "workflows" / "publish-pypi.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]


def test_manual_publish_is_not_skipped_with_the_release_job():
    """On `release` and `workflow_dispatch` the release job is skipped. GitHub skips every job
    downstream of a skipped one unless its own `if` calls a status function."""
    jobs = _release_jobs()
    assert "event_name == 'push'" in jobs["release"]["if"]
    for name in ("build", "publish"):
        condition = jobs[name].get("if", "")
        assert "always()" in condition or "!cancelled()" in condition, f"{name} is skipped on manual runs"
    assert "needs.build.result == 'success'" in jobs["publish"]["if"]  # never upload a failed build


def test_a_hand_made_release_commit_is_published():
    """A merged `chore(release): X.Y.Z` PR has no tag yet, so the release job must run on it."""
    assert "head_commit" not in _release_jobs()["release"]["if"]
