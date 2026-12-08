# Collectors — the data layer of loop mode

**Collectors write data. Agents write knowledge.** A collector observes the
world and records what it saw, verbatim and without opinion. Turning those
observations into signals and docs is the agent's job (`.claude/skills/geo-loop/`).
Keeping the two apart is what makes loop mode cheap, deterministic, and auditable.

## The contract

A collector in this directory MUST:

1. **Be deterministic and LLM-free.** No model calls, no prompts, no
   interpretation. Given the same input it produces the same record.
2. **Read configuration from the workspace, credentials from the environment.**
   When `$EGEO_HOME/project.yaml` exists and validates, project identity,
   queries, and tracked URLs come from that contract. Otherwise inputs come
   from `$EGEO_HOME/config.yaml` (`collectors.<name>.*`); secrets
   come from env vars (`BRAVE_API_KEY`). Nothing is read from the repo tree and
   secret values are never printed or logged.
3. **Append versioned JSONL.** One JSON object per observation, appended to
   `$EGEO_HOME/data/<collector>/<stream>.jsonl`. Every record carries:
   - `v` — integer schema version,
   - `ts` — ISO-8601 UTC timestamp,
   - a natural key (`query`, `url`, …) sufficient for read-side dedupe.
4. **Never rewrite history.** Append only. Existing lines are never modified,
   reordered, or deleted; the agent dedupes on read.
5. **Be idempotent to re-run.** Running twice is safe: it produces two
   observations with distinct `ts`, never a corrupted stream.
6. **Never write interpretive artifacts.** A collector must not touch
   `signals/`, `docs/`, or any domain `README.md` body.
7. **Log exactly one line per pass.** On success, append one `LOG.md` line
   ending in `outcome=<success|partial|failure|no-op>`.
8. **Fail loudly.** Exit non-zero on hard failure (auth, network, schema,
   budget) and write no record for the failed observation. A collector that
   quietly stops collecting is worse than one that crashes.
9. **Support fixture mode.** `--fixture <path>` replays recorded responses from
   disk so the contract is testable with no network and no API key.
10. **Expose `main(argv)`.** So `egeo loop collect <name>` can invoke the
    collector in-process, with the same behavior as running the file directly.

## Shipped collectors

| Collector | Stream | Record |
|---|---|---|
| `serp.py` | `data/serp/<query-slug>.jsonl` | `{v, ts, query, engine, results[≤10], target_domain, target_position}` |
| `page.py` | `data/page/<page-slug>.jsonl` | `{v, ts, url, status, content_hash, title, meta_description, jsonld_types, word_count}` |
| `ai_overview.py` | `data/ai_overview/<query-slug>.jsonl` | `{v, ts, query, engine, available, answer, citations[], target_domain, target_cited, target_position, cost_credits, remaining_credits}` |

### `serp.py` — position history from Brave, SerpBase, Serply, GoAnyAPI, or Monid

```bash
export BRAVE_API_KEY=...                  # never printed, never written to disk
python collectors/serp.py                 # all queries from config.yaml
python collectors/serp.py --query "best geo tool"
python collectors/serp.py --fixture collectors/fixtures/serp_brave_response.json
python -m egeo loop collect serp          # equivalent, in-process

# Google SERP instead of Brave: SerpBase Google Search API (organic + AI Overviews)
export SERPBASE_API_KEY=...
python collectors/serp.py --engine serpbase
python collectors/serp.py --engine serpbase --fixture collectors/fixtures/serp_serpbase_response.json

# Google SERP via Serply (GET API, key in the X-Api-Key header)
export SERPLY_API_KEY=...
python collectors/serp.py --engine serply
python collectors/serp.py --engine serply --fixture collectors/fixtures/serp_serply_response.json

# Google SERP via GoAnyAPI (GET API, Bearer key in the Authorization header)
export GOANYAPI_API_KEY=...
python collectors/serp.py --engine goanyapi
python collectors/serp.py --engine goanyapi --fixture collectors/fixtures/serp_goanyapi_response.json

# Baidu SERP via Search1API through Monid (POST API, Bearer key in the Authorization header)
export MONID_API_KEY=...
python collectors/serp.py --engine monid
python collectors/serp.py --engine monid --fixture collectors/fixtures/serp_monid_response.json
```

The `monid` engine records positions on Baidu, which no other engine here
covers: Brave reports its own index, and SerpBase, Serply and GoAnyAPI report
Google. Each query is sent to Monid, a third-party intermediary, which runs it
on Search1API's `/search` endpoint pinned to Baidu web results
([Monid docs](https://docs.monid.ai)). Monid identifies the client by the
`MONID_API_KEY` sent as a Bearer token, and sees the collector's `User-Agent`;
Search1API receives the query from Monid, not from the collector. Results come
back in rank order with no rank field, so a position is the order of the
result among the organic ones: sponsored results (links through
`www.baidu.com/baidu.php`) are dropped, so a pass can hold fewer than ten.
Baidu's own boxes, such as its scholar results, stay in the list with a
`baidu.com` URL. Observations are recorded with `engine: monid`.

Brave, SerpBase, Serply, GoAnyAPI, and Monid are called over their **HTTP APIs directly**, not through an
MCP: collectors run under cron with no agent attached, so an MCP server is not
available to them. The MCP stays the path for interactive agent sessions. Live
passes are paced at ≤1 query/second and refuse to exceed
`budgets.queries_per_day`.

Config:

```yaml
collectors:
  serp:
    engine: brave          # optional: brave (default), serpbase, serply, goanyapi, or monid
    target_domain: example.com     # position is reported for this domain
    queries:
      - best geo optimization tool
      - how to rank in chatgpt
```

### `ai_overview.py` — the AI Overview block Google actually serves

`serp.py` records where you rank in the organic list. This one records the other
answer on the page: the AI Overview, verbatim — its text and the ordered
sources it cites. That is the unit GEO is judged on, and it is not derivable
from organic positions.

```bash
export GOANYAPI_API_KEY=...               # never printed, never written to disk
python collectors/ai_overview.py          # all queries from config.yaml
python collectors/ai_overview.py --query "best geo tool"
python collectors/ai_overview.py --fixture collectors/fixtures/ai_overview_goanyapi_response.json
python -m egeo loop collect ai_overview   # equivalent, in-process
```

`available: false` (Google served no Overview for that query) is a **successful
observation**, not a failure: the absence is part of the history, and it is what
tells you a query is not worth optimizing for AI citation yet. Each call bills
~3 credits upstream, so live passes are paced at ≤1 query/second and respect
`budgets.queries_per_day`.

Citations from `results[].links` and `serp_features[].links` overlap upstream;
they are merged, deduplicated (tracking params and `www.` ignored) and numbered
in first-seen order. `target_cited` / `target_position` describe the first
citation whose domain matches `target_domain`.

Config:

```yaml
collectors:
  ai_overview:
    target_domain: example.com
    queries:
      - best geo optimization tool
```

### `page.py` — content and schema drift on your own pages

```bash
python collectors/page.py
python collectors/page.py --url https://example.com/pricing
python collectors/page.py --fixture collectors/fixtures/pages/
python -m egeo loop collect page
```

`content_hash` is a SHA-256 of the canonical extraction (title, meta
description, JSON-LD @types, normalized visible text) — not of the raw body,
whose invisible churn (script nonces, dynamic attributes) changes on every
fetch. An unchanged page therefore produces an unchanged hash across passes,
which is how the agent detects drift. HTML is parsed with the standard
library only (`html.parser`); there is no `requests` or `beautifulsoup4`
dependency anywhere in loop mode.

Config:

```yaml
collectors:
  page:
    urls:
      - https://example.com/
      - https://example.com/pricing
```

## Fixtures

`fixtures/serp_brave_response.json` is a recorded Brave `/res/v1/web/search`
response body; `fixtures/serp_serpbase_response.json` is a recorded SerpBase
`POST /google/search` response body; `fixtures/serp_serply_response.json` is a
recorded Serply `GET /v1/search` response body; `fixtures/pages/*.html` are recorded page
bodies whose file names encode the URL slug. Fixture mode is what CI runs: no
network, no key, same code path, same schema.
`fixtures/serp_goanyapi_response.json` is a synthetic example of GoAnyAPI's
documented `GET /api/v1/serp` response shape.
`fixtures/serp_monid_response.json` is a recorded Monid `POST /v1/run` response
for Search1API's `/search` with Baidu (price, billing and hint fields removed).

## Adding a provider

A new engine or backend that calls an external commercial service must meet the
[third-party provider rules](https://github.com/mverab/eGEOagents/blob/main/CONTRIBUTING.md#third-party-provider-integrations)
before it is reviewed: it has to bring a capability the project lacks or answer
a real user request, name a maintainer below, and come with evidence of a live
call produced by the contributor.

### Provider maintainers

| Engine / backend | Maintainer | Added in |
|---|---|---|
| `brave`, `serpbase` | project maintainers | — |
| `serply` | contributed by `googio`; no maintainer named | #63, before these rules |
| `goanyapi` (SERP and `ai_overview`) | contributed by `shineforever`; no maintainer named | #79, #94, before these rules |
| `monid` | `ZqyDaoDao` | #95 |

When an integration breaks, the maintainers open an issue and mention the
maintainer listed here. With no fix in 30 days, the integration is removed.

## Adding a collector

1. Copy the shape of `page.py` (argparse, `main(argv)`, `--fixture`, stdlib only).
2. Write records through `egeo.workspace` helpers so `$EGEO_HOME` is resolved in
   exactly one place.
3. Add a fixture and a `--fixture` path that never touches the network.
4. Register it in `egeo/loop.py`'s collector table and document it above.
5. Re-read this contract before opening the PR — points 1, 3, 6, and 8 are the
   ones reviewers reject changes over.
