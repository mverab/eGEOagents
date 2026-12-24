# Change: Treat a missing llms.txt as optional in the URL audit

## Why

`llms_txt` returns `fail` when a site has no `/llms.txt`. Google states the file is not required for its generative search experiences, and no major engine has committed to honoring it, so the audit reports a problem that the evidence does not support.

## What Changes

- A missing `/llms.txt` (HTTP 404, or HTTP 200 with HTML) is `pass`, with no `fix`, and `evidence` says the file is optional.
- `unverifiable` is unchanged. No new status value: the `pass` / `fail` / `unverifiable` contract stays.

## Impact

- Modified spec: `url-audit-api`, "llms.txt Check".
- Code: `egeo/url_audit.py`, tests, `site/src/content/docs/docs/url-audit.md`, `CHANGELOG.md`.
- There is no change to the API shape.
