## ADDED Requirements

### Requirement: Package Changes Carry A Changelog Entry

A pull request that changes the shipped package SHALL add an entry under `## [Unreleased]` in `CHANGELOG.md`, or carry the `no-changelog` label. The `Changelog` check SHALL fail otherwise.

#### Scenario: Collector fix without an entry

- **WHEN** a PR changes `collectors/serp.py` and adds nothing under `[Unreleased]`
- **THEN** the `Changelog` check fails and names `CHANGELOG.md`

#### Scenario: Test-only change

- **WHEN** a PR changes only files under `tests/`
- **THEN** the `Changelog` check passes without an entry

### Requirement: Merged Package Changes Are Released Automatically

On every push to `main`, when `[Unreleased]` has entries and package files changed since the last tag, the release workflow SHALL bump the version, patch by default, minor or major when the merged PR carries `release:minor` or `release:major`, none with `release:skip`. It SHALL run the test suite before releasing. When the version in `pyproject.toml` has no tag, it SHALL tag it, create the GitHub Release from the version's changelog section, and publish the package to PyPI.

#### Scenario: Patch on merge

- **WHEN** a PR with a changelog entry and a change under `egeo/` is merged while the latest version is 2.5.0
- **THEN** version 2.5.1 is committed, tagged `v2.5.1`, released on GitHub with that entry, and published to PyPI

#### Scenario: Minor step requested

- **WHEN** the merged PR carries the `release:minor` label
- **THEN** the next version is 2.6.0

#### Scenario: Documentation-only merge

- **WHEN** a merged PR changes only documentation
- **THEN** no version is bumped and nothing is published

#### Scenario: Version bumped by hand

- **WHEN** a `chore(release): 2.6.0` PR is merged and `v2.6.0` does not exist
- **THEN** 2.6.0 is tagged, released on GitHub and published to PyPI, with no further bump

#### Scenario: Manual run

- **WHEN** a maintainer dispatches the workflow or publishes a GitHub Release by hand
- **THEN** the package is built and uploaded to PyPI although the release job is skipped
