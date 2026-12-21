## 1. Implementation
- [x] 1.1 `scripts/release.py` with `plan`, `bump`, `notes`, `current`, `check-pr`.
- [x] 1.2 `.github/workflows/publish-pypi.yml`: release on push to `main` (bump, test, tag, GitHub Release, PyPI).
- [x] 1.3 `.github/workflows/changelog-check.yml`.
- [x] 1.4 `CONTRIBUTING.md`: "Versioning and Releases".
- [x] 1.5 Labels `release:minor`, `release:major`, `release:skip`, `no-changelog` in the repository.

## 2. Tests
- [x] 2.1 `tests/test_release.py`: version arithmetic, labels, changelog parsing, bump writes every version file, plan only releases package changes with entries, the PR check, version files in sync, manual and hand-bumped runs of the workflow.

## 3. Verification
- [x] 3.1 Full suite; `openspec validate add-release-on-merge --strict`.
- [x] 3.2 2.5.0 published (tag, GitHub Release, PyPI); done by hand on 2026-12-08, before the workflow was installed.
- [x] 3.3 After the next package PR: a 2.5.1 patch is published without manual steps. → 2.5.1 (`d0af415`, after #101) and 2.5.2 (`fc2664e`, after #114) were bumped by `github-actions[bot]`; PyPI served 2.5.2 on 2026-12-21.
