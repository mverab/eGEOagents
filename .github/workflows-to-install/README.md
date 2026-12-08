# Workflows to install by hand

The Claude GitHub App that prepared this change has no `workflows` permission, so it cannot write
to `.github/workflows/`. These two files are the release-on-merge workflows of
`openspec/changes/add-release-on-merge`. A maintainer installs them once:

1. **`changelog-check.yml`**: move it to `.github/workflows/changelog-check.yml`. On GitHub, open the
   file, edit it, and change its path in the name field.
2. **`publish-pypi.yml`**: replace the content of `.github/workflows/publish-pypi.yml` with this
   file, then delete this copy. Keep the file name: PyPI trusted publishing is bound to it.

Then delete this folder.

**The push that installs `publish-pypi.yml` on `main` publishes the version in `pyproject.toml`
when it has no tag yet** (2.5.0 on 2026-12-08).
