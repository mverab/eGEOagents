# Change: Add Monid as a SERP collector provider

## Why

The loop-mode SERP collector reports positions on Brave's own index (`brave`) and on Google (`serpbase`, `serply`, `goanyapi`). No engine reports positions on Baidu, the main search engine in China. Search1API's `/search` returns Baidu web results, and Monid serves it with one `MONID_API_KEY`, so a `monid` engine adds a Baidu position history without changing the collector's append-only observation contract.

## What Changes

- Add `monid` to the SERP collector's `--engine` and workspace configuration choices, with its own entry in `ENGINES` and `API_KEY_ENVS` and its own `fetch_monid` / `parse_monid_response` pair.
- Authenticate with `MONID_API_KEY` from the environment and run Search1API's `/search` endpoint, pinned to Baidu web results, through Monid's `POST /v1/run`; read an unfinished run from `GET /v1/runs/<runId>` until it ends.
- Name Monid, Search1API and `MONID_API_KEY` in every error the provider raises.
- Add a recorded fixture, contract tests, packaged-resource mirror, and setup documentation that says queries are sent to a third-party intermediary and how it identifies the client.

## Impact

- Affected spec: `loop-collectors`.
- Affected code: `collectors/serp.py`, mirrored packaged collector, fixture, collector docs, and tests.
- The `brave` engine, the other providers, the default engine and the JSONL record shape remain unchanged.
