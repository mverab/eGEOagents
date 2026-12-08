## 1. Implementation
- [x] 1.1 `scripts/release.py` with `plan`, `bump`, `notes`, `current`, `check-pr`.
- [ ] 1.2 `.github/workflows/publish-pypi.yml` (in `.github/workflows-to-install/`; the app cannot write workflows, a maintainer installs it): release on push to `main` (bump, test, tag, GitHub Release, PyPI).
- [ ] 1.3 `.github/workflows/changelog-check.yml` (same).
- [x] 1.4 `CONTRIBUTING.md`: "Versioning and Releases".
- [x] 1.5 Labels `release:minor`, `release:major`, `release:skip`, `no-changelog` in the repository.

## 2. Tests
- [x] 2.1 `tests/test_release.py`: version arithmetic, labels, changelog parsing, bump writes every version file, plan only releases package changes with entries, the PR check, version files in sync.

## 3. Verification
- [x] 3.1 Full suite; `openspec validate add-release-on-merge --strict`.
- [ ] 3.2 After merge: the run publishes 2.5.0 (tag, GitHub Release, PyPI).
- [ ] 3.3 After the next package PR: a 2.5.1 patch is published without manual steps.
