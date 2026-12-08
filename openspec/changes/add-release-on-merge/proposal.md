# Change: Release every merged change as a small version

## Why

Releases were manual and rare. Each one meant bumping the version in two files, moving the changelog, pushing a tag, and often dispatching the PyPI workflow by hand: a release created by `release.yml` uses `GITHUB_TOKEN`, which does not trigger `publish-pypi.yml`, and 2.0.1, 2.1.0 and 2.4.0 were published that way. Changes piled up between versions. On 2026-12-08 PyPI still served 2.4.0 (2026-11-10) while `main` held a month of fixes. Every minor step then carried so much that it read as a big release, and users of `pip install egeo` ran code `main` had already fixed.

Owner decision (2026-12-08): ship patches automatically on merge, and keep minor versions for meaningful steps.

## What Changes

- `scripts/release.py` (stdlib): `plan`, `bump patch|minor|major`, `notes`, `current`, `check-pr`. `bump` moves `[Unreleased]` into a dated version section and writes the version to `pyproject.toml`, `egeo/__init__.py` and `site/public/llms-full.txt`.
- `.github/workflows/publish-pypi.yml` runs on every push to `main`:
  1. When `[Unreleased]` has entries and package files changed since the last tag, it bumps the version (patch by default; `release:minor` / `release:major` / `release:skip` labels on the merged PR), runs the test suite and pushes `chore(release): X.Y.Z`.
  2. When the version in `pyproject.toml` has no tag, it tags it, creates the GitHub Release from its changelog section, builds and publishes to PyPI.
  
  The file name and the `pypi` environment are unchanged, because PyPI trusted publishing is bound to them. The release and manual-dispatch triggers are kept.
- `.github/workflows/changelog-check.yml`: a PR that changes package files fails unless it adds an entry under `[Unreleased]`; the `no-changelog` label exempts it.
- `CONTRIBUTING.md`: a "Versioning and Releases" section with the patch / minor / major rules and the labels.

## Impact

- Affected spec: `quality-gates`.
- The two workflow files ship under `.github/workflows-to-install/`, because the GitHub App that wrote this change has no `workflows` permission. They take effect when a maintainer moves them into `.github/workflows/`. **That push publishes 2.5.0**: `main` is at 2.5.0 (#109) with no `v2.5.0` tag, so step 2 runs on it.
- Every later merge with a changelog entry and a package change publishes a patch to PyPI with no further action. `release:skip` holds one.
- The workflow pushes to `main` with `GITHUB_TOKEN`. That works while `main` has no branch protection (true on 2026-12-08); a protection rule would need an exception for it.
- Not verified before merge: the workflow cannot run from a branch (it reacts to pushes to `main`), and the `pypi` environment's protection rules could not be read from the session. If that environment requires a reviewer, each publish waits for an approval click.
