#!/usr/bin/env python3
"""Release bookkeeping for egeo: one patch release per merged change.

Used by `.github/workflows/publish-pypi.yml` (release on merge) and
`.github/workflows/changelog-check.yml` (PR gate). Stdlib only.

    python scripts/release.py plan --last-tag v2.5.0 [--labels "release:minor,..."]
    python scripts/release.py bump patch|minor|major [--date YYYY-MM-DD]
    python scripts/release.py current
    python scripts/release.py notes 2.5.1
    python scripts/release.py check-pr --base <sha> [--labels "no-changelog"]

Rules (see CONTRIBUTING.md, "Versioning and releases"):
- A change to the shipped package needs an entry under `## [Unreleased]` in CHANGELOG.md.
- Every merge to main that leaves entries under `## [Unreleased]` and changes the package since
  the last tag is released: patch by default, `release:minor` / `release:major` label on the PR
  for a bigger step, `release:skip` to hold it for the next merge.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]

# Files whose change alters what `pip install egeo` delivers.
PACKAGE_PATHS = (
    "egeo/",
    "collectors/",
    "prompts/",
    "geo-output/schema/",
    "geo_eval.py",
    "llm_client.py",
    "pyproject.toml",
    "MANIFEST.in",
    "SUBSTRATE.md",
    "examples/project.yaml",
    "requirements.txt",
)
LEVELS = ("patch", "minor", "major")
_UNRELEASED = "## [Unreleased]"
_SECTION = re.compile(r"(?m)^## \[")
_VERSION_LINE = re.compile(r'(?m)^version = "(\d+)\.(\d+)\.(\d+)"$')


class ReleaseError(RuntimeError):
    pass


# --------------------------------------------------------------------------- changelog
def unreleased_block(changelog: str) -> str:
    """Text between `## [Unreleased]` and the next `## [` heading."""
    start = changelog.find(_UNRELEASED)
    if start < 0:
        raise ReleaseError("CHANGELOG.md has no '## [Unreleased]' section")
    body_start = start + len(_UNRELEASED)
    nxt = _SECTION.search(changelog, body_start)
    return changelog[body_start: nxt.start() if nxt else len(changelog)]


def entries(block: str) -> List[str]:
    """Top-level bullet entries of a changelog block, whitespace-normalized."""
    out, current = [], None
    for line in block.splitlines():
        if line.startswith("- "):
            if current is not None:
                out.append(" ".join(current.split()))
            current = line[2:]
        elif current is not None and line.strip() and not line.startswith("#"):
            current += " " + line.strip()
        elif line.startswith("#") and current is not None:
            out.append(" ".join(current.split()))
            current = None
    if current is not None:
        out.append(" ".join(current.split()))
    return out


def section_notes(changelog: str, version: str) -> str:
    head = f"## [{version}]"
    start = changelog.find(head)
    if start < 0:
        raise ReleaseError(f"CHANGELOG.md has no '{head}' section")
    body_start = changelog.index("\n", start) + 1
    nxt = _SECTION.search(changelog, body_start)
    return changelog[body_start: nxt.start() if nxt else len(changelog)].strip() + "\n"


# --------------------------------------------------------------------------- versions
def current_version(root: Path = ROOT) -> Tuple[int, int, int]:
    m = _VERSION_LINE.search((root / "pyproject.toml").read_text(encoding="utf-8"))
    if not m:
        raise ReleaseError("pyproject.toml has no 'version = \"X.Y.Z\"' line")
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def next_version(version: Tuple[int, int, int], level: str) -> Tuple[int, int, int]:
    major, minor, patch = version
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    if level == "patch":
        return (major, minor, patch + 1)
    raise ReleaseError(f"unknown level {level!r}: use one of {', '.join(LEVELS)}")


def _fmt(v: Sequence[int]) -> str:
    return ".".join(str(x) for x in v)


def _replace_once(path: Path, pattern: str, repl: str) -> None:
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, repl, text, count=1, flags=re.M)
    if n != 1:
        raise ReleaseError(f"{path.name}: version line not found")
    path.write_text(new, encoding="utf-8")


def bump(level: str, root: Path = ROOT, date: Optional[str] = None) -> str:
    """Move Unreleased into a new version section and write the version everywhere."""
    changelog_path = root / "CHANGELOG.md"
    changelog = changelog_path.read_text(encoding="utf-8")
    if not entries(unreleased_block(changelog)):
        raise ReleaseError("nothing to release: '## [Unreleased]' has no entries")
    old = current_version(root)
    new = _fmt(next_version(old, level))
    date = date or _dt.date.today().isoformat()
    changelog_path.write_text(
        changelog.replace(_UNRELEASED, f"{_UNRELEASED}\n\n## [{new}] - {date}", 1), encoding="utf-8"
    )
    _replace_once(root / "pyproject.toml", r'^version = "\d+\.\d+\.\d+"$', f'version = "{new}"')
    _replace_once(root / "egeo" / "__init__.py", r'^__version__ = "\d+\.\d+\.\d+"$', f'__version__ = "{new}"')
    llms = root / "site" / "public" / "llms-full.txt"
    if llms.is_file():
        _replace_once(llms, r"^## CLI \(egeo, v\d+\.\d+\.\d+\)$", f"## CLI (egeo, v{new})")
    return new


# --------------------------------------------------------------------------- decisions
def parse_labels(raw: str) -> List[str]:
    return [x.strip() for x in (raw or "").split(",") if x.strip()]


def level_from_labels(labels: Iterable[str]) -> Optional[str]:
    """`release:major` > `release:minor` > patch; `release:skip` means no release (None)."""
    labels = set(labels)
    if "release:skip" in labels:
        return None
    if "release:major" in labels:
        return "major"
    if "release:minor" in labels:
        return "minor"
    return "patch"


def touches_package(paths: Iterable[str]) -> bool:
    return any(p == pkg or p.startswith(pkg) for p in paths for pkg in PACKAGE_PATHS)


def _git(*args: str, root: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def plan(last_tag: str, labels: Iterable[str], root: Path = ROOT) -> dict:
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    pending = entries(unreleased_block(changelog))
    changed = [p for p in _git("diff", "--name-only", f"{last_tag}..HEAD", root=root).splitlines() if p]
    level = level_from_labels(labels)
    if not pending:
        reason = "no entries under [Unreleased]"
    elif not touches_package(changed):
        reason = f"no package change since {last_tag}"
    elif level is None:
        reason = "release:skip label"
    else:
        reason = ""
    release = not reason
    return {
        "release": release,
        "level": level if release else None,
        "version": _fmt(next_version(current_version(root), level)) if release else None,
        "reason": reason or f"{len(pending)} unreleased entr{'y' if len(pending) == 1 else 'ies'}",
    }


def check_pr(base: str, labels: Iterable[str], root: Path = ROOT) -> Tuple[bool, str]:
    """A PR that changes the package must add an entry under [Unreleased]."""
    labels = set(labels)
    changed = [p for p in _git("diff", "--name-only", f"{base}...HEAD", root=root).splitlines() if p]
    pkg = sorted(p for p in changed if touches_package([p]))
    if not pkg:
        return True, "no package files changed"
    if "no-changelog" in labels:
        return True, "no-changelog label"
    try:
        before = (_git("show", f"{base}:CHANGELOG.md", root=root))
    except subprocess.CalledProcessError:
        before = ""
    after = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    added = set(entries(unreleased_block(after))) - set(entries(unreleased_block(before)) if before else [])
    if added:
        return True, f"{len(added)} new entr{'y' if len(added) == 1 else 'ies'} under [Unreleased]"
    listed = ", ".join(pkg[:5]) + (" …" if len(pkg) > 5 else "")
    return False, (
        f"This PR changes the package ({listed}) but adds no entry under '## [Unreleased]' in "
        "CHANGELOG.md. Add one line saying what changes for users (it becomes the release note). "
        "If nothing user-visible changes, a maintainer can add the 'no-changelog' label."
    )


# --------------------------------------------------------------------------- cli
def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="release.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--last-tag", required=True)
    p.add_argument("--labels", default="")
    b = sub.add_parser("bump")
    b.add_argument("level", choices=LEVELS)
    b.add_argument("--date")
    sub.add_parser("current")
    n = sub.add_parser("notes")
    n.add_argument("version")
    c = sub.add_parser("check-pr")
    c.add_argument("--base", required=True)
    c.add_argument("--labels", default="")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "plan":
            print(json.dumps(plan(args.last_tag, parse_labels(args.labels))))
        elif args.cmd == "bump":
            print(bump(args.level, date=args.date))
        elif args.cmd == "current":
            print(_fmt(current_version()))
        elif args.cmd == "notes":
            sys.stdout.write(section_notes((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), args.version))
        else:
            ok, message = check_pr(args.base, parse_labels(args.labels))
            print(message)
            return 0 if ok else 1
    except ReleaseError as exc:
        print(f"release.py: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
