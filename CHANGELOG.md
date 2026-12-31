# Changelog

All notable changes to E-GEO are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- Perplexity cloud engine (`cloud/engines/perplexity.py`): send `X-Pplx-Integration: egeoagents` attribution header on requests to `https://api.perplexity.ai/chat/completions`.

## [2.5.5] - 2026-12-24

### Changed
- URL audit (`egeo/url_audit.py`): a missing `/llms.txt` (HTTP 404 or HTML soft 404) is now `pass` with no `fix` and a note in `evidence` that the file is optional, instead of `fail`. Google states it is not required for its generative search experiences (openspec `update-audit-llms-txt-optional`).
- README is shorter and drops the "Rank #1" banner, the links to the disabled GitHub Discussions and the unbacked "Research-backed / Production-ready" claims. The command table, glossary and repository layout moved to `docs/`. The landing page's fallback star and fork counts are current.

## [2.5.4] - 2026-12-21

### Changed
- Fidelity gate (`egeo optimize`, both modes of `egeo fix-gaps`, the URL audit): invented urgency and scarcity is now a `claim_added` violation. A rewrite that adds "limited time", "act now", "hurry", "while supplies last", "last chance", "ends soon", "today only", "don't miss out" and similar phrases, or in Spanish "por tiempo limitado", "plazas limitadas", "últimas unidades", "solo hoy", "date prisa", "hasta agotar existencias" and similar, gets the repair attempt, then goes to `rejected/` or is withheld. A deadline the original already states may stay. Calls to action ("Start today", "Get started now") and bare "now", "today" or "limited" are not flagged. Before, `Acme syncs 3 calendars. Limited time offer!` passed as a faithful rewrite of `Acme syncs 3 calendars.` (openspec `update-fidelity-flag-added-urgency`).
- The repair instruction explains that `claim_added` covers urgency, and the fidelity rules listed in the CLI and URL audit docs, the README, `USAGE.md` and the `--allow-lossy` help now name added claims and urgency. The URL audit docs also gain the claim rule that 2.5.0 added.

## [2.5.3] - 2026-12-21

### Changed
- Analyzer advice (`egeo optimize` report, `analysis.json`, the URL audit's feature recommendations) now asks only for what the fidelity rules accept. `ranking_emphasis` asks who the page is best for instead of "Frame the content as a top/leading choice"; `competitive_diff` asks to make stated differences explicit, not to invent advantages; `narrative` and `authority` ask for a clear flow and verifiable specifics instead of "persuasive" and "confident" phrasing; `urgency` asks only for real dates already on the page and says never to invent scarcity. `urgency` is no longer one of the three priority actions. Feature ids, scores and output fields are unchanged (openspec `update-align-agent-instructions-with-fidelity`).
- Claude Code workflow (`.claude/`): the `geo-rewriter` agent follows the CLI's fidelity rules (no link, number, table row or code block lost or added; no claim term such as "best", "#1", "leading" added; no invented features or urgency) and lists missing evidence instead of inserting placeholders. `/geo` and `/geo:optimize` run `egeo.fidelity.check_fidelity` on the rewrite, allow one repair attempt and save a rewrite that still fails to `geo-output/rejected/`; without `egeo` installed the report says "Fidelity: not checked". The analyzer agent, `content-scoring` skill, `geo-optimizer` output style and the `/geo:audit`, `/geo:report` and `/geo:batch` commands no longer show an aggregate score out of 100, a ranking-potential percentage or point estimates, and no longer recommend urgency or "best/top" framing.

## [2.5.2] - 2026-12-18

### Fixed
- `egeo fix-gaps`: tracker rows missing an explicit `cited`/`domain_cited` value or carrying an error/timeout signal are now skipped and reported in `skipped` instead of being treated as citation gaps and triggering rewrites.
- `egeo loop decide`: intervention verification (`escalate_uncited` and `escalate_absent`) now matches against the intervened page URL instead of any page on the domain, and requires at least `VERIFIED_MIN_OBSERVATIONS` (2) consecutive trailing positive observations.
- `egeo optimize` and page-mode `egeo fix-gaps`: when a target query is supplied, it is now passed to the full-page rewriter (including the fidelity repair attempt) and included in the prompt.

## [2.5.1] - 2026-12-08

### Fixed
- Fidelity gate (`egeo optimize`, both modes of `egeo fix-gaps`, the URL audit): numbers written next to a non-Latin letter are now checked. Before, changing `增长35%` to `增长53%` passed, as did the same change in Japanese, Korean or Arabic text. Rewriting a number in another script (`٢٥٪` or `３５％` as ASCII digits) no longer counts as a change. Reported by mlubbad in #101.
- Word counts no longer split a word at each combining mark (Arabic and Hebrew vowel marks, Devanagari vowel signs, decomposed accents). The inflated counts could trip the gate's length rule and pick the article prompt for a short page (#101).

## [2.5.0] - 2026-12-08

### Added
- Optional monid engine for the loop-mode SERP collector (`MONID_API_KEY`): Baidu web results from Search1API through Monid, a third-party intermediary, with a recorded fixture and a doctor check. Selected only with `--engine monid` or `collectors.serp.engine: monid`; the `brave` engine is unchanged.
- `egeo loop decide` reads the AI Overview stream. New proposal `escalate_uncited`: Google showed an AI Overview in the last 3 observations that had one and never cited your domain. The proposal lists the domains cited instead. It is graded from later AI Overview observations, with a new grade `unobservable` when no overview was shown. Passes without an AI Overview are not counted as uncited, and workspaces without the optional `ai_overview` collector behave as before (openspec `add-decide-ai-overview-citations`).
- Optional goanyapi engine for the loop-mode SERP collector (`GOANYAPI_API_KEY`), with an offline fixture and a provider-aware doctor check.
- Loop-mode AI Overview collector (`collectors/ai_overview.py`) that records Google's AI Overview answer and citation list via the configured provider (`GOANYAPI_API_KEY`), with offline fixtures and loop-run deltas/signals.
- `egeo loop mark <ledger-id> applied|withdrawn [--at TS] [--note TEXT]`: the owner records that a ledger proposal was applied or withdrawn. Grading windows count from the applied time (openspec `update-loop-ledger-lifecycle`).
- `egeo optimize --content-type auto|product|article` and new prompts `rewriter_article_system.txt` / `rewriter_article_user.txt` for guides, concept pages and docs: answer first, no "Best for" line, no superlatives, keep sources, dates and caveats. `auto` (default) picks `article` for a body of at least 150 words or 3 headings (openspec `update-optimize-page-fidelity`).
- `egeo optimize --dry-run`: print the input, title, query, schema type, format, runtime and the files it would write, then exit. Writes nothing, calls no model and needs no API key. With `--json` it prints the plan as JSON (#66).
- `egeo optimize --allow-lossy`: write a rewrite that fails the fidelity rules to `optimized/` anyway.

### Changed
- Fidelity gate (`egeo optimize`, both modes of `egeo fix-gaps`, the URL audit): a new rule, `claim_added:<term>`, flags a promotional or absolute claim the original never made. It covers English and Spanish terms such as "comprehensive", "industry-leading", "#1", "guaranteed", "state-of-the-art", "la mejor", "líder" and "garantizado". "Best for …" is not a claim, and a term already in the original is allowed. Rewrites that add one get the repair attempt, then go to `rejected/` or are withheld. Suggested in #62 by LuisMiSan (openspec `update-fidelity-added-claims`).
- Product rewriter prompt (`prompts/rewriter_user.txt`, also used by `egeo evaluate` and `egeo optimize-prompts`): it no longer asks for "differentiation vs typical alternatives", and it forbids invented features ("real-time", "scalable"), a "Why choose us" section and promotional claims, with "Best for …" as the only exception. In the 2026-11-26 live run the old prompt added all of these; in three runs on 2026-12-07 with `gpt-4o` the new one added none.
- **Breaking (JSON output of `egeo optimize`):** the aggregate GEO score is gone. `analysis.json` no longer has `analysis.total_score`, and the `--json` summary replaces `geo_score` with `signals` (the ten per-signal values). The CLI prints how many of the ten signals were detected and which were not found, and `report.md` drops the "GEO Score: N/100" line. The total was a sum of keyword counts and read as a ranking score; in the recorded runs it rose from 60 to 61 after a rewrite removed the page's definition and source links (openspec `update-optimize-remove-aggregate-score`).
- **`egeo optimize` and page-mode `egeo fix-gaps` now gate every rewrite with the deterministic fidelity rules** that section mode already used: no link or number removed or added, no table row lost, code blocks unchanged, at least 80% of the original length. A failing rewrite gets one repair attempt. If it still fails, it is written to `rejected/` instead of `optimized/`, the report lists the violations, and the simulated rank is reported unchanged. Before, the rewrite was always written; the recorded runs in `docs/examples.md` lost dates, source links and a third of the text this way. `analysis.json`, `report.md`, `--json` and each page of `fix-gaps.json` gain `content_type` and `fidelity`.
- Long pages are rewritten with the article prompt by default (see Added). The product prompts, `egeo evaluate` and `egeo optimize-prompts` are unchanged.
- `egeo loop decide`: an open proposal waiting for its grading window no longer blocks different proposals. Before, one open proposal held back every other one for 7 days, and for 7 more after it was marked applied. A due grade still goes first, and the same kind + query/page is never proposed twice while open.
- `egeo loop decide` grades `verified` only for a change the owner recorded with `egeo loop mark`, or one the collectors observe directly (JSON-LD on the page, a target page in `project.yaml`). A query that reappears with no recorded application is graded `resolved_unattributed`. Grade lines now carry `window`; the ledger stays `v: 1` and existing ledgers load unchanged.

### Fixed
- Rewriter: when the model escapes the newlines of its answer twice (seen with `gpt-4o`), they are turned back into newlines. Before, the optimized page was written on one line with literal `\n` sequences. Only applied when the answer has no real newline.
- Fidelity gate (`egeo optimize`, page and section mode of `egeo fix-gaps`, the URL audit): numbers are compared by value, sign and percent instead of by their digits with commas stripped. Two rewrites that changed a figure used to pass as faithful: a decimal comma (`8,7` → `87`) and a dropped minus sign (`-8.7%` → `8.7%`). `1.234,50` is now one number instead of two, and reformatting without a value change (`1,185` → `1185`, `10.000.000` → `10000000`, `8,7` → `8.7`, Indian `1,00,000` → `100000`) no longer counts as a violation. A single dot group (`1.185` → `1185`) is still a violation, because in English it is a corrupted decimal. Hyphens in ranges and dates (`8-10`, `2026-08-11`) are not read as minus signs. Known limit: a comma followed by exactly three digits is read as a thousands separator. Reported by LuisMiSan in #62.
- Loop mode: a query or URL whose letters are not Latin (Chinese, Japanese, Cyrillic, Arabic, …) now gets its own collector stream. Before, every such query was written to the same `data/<collector>/untitled.jsonl`, and a mixed query such as `GEO 优化` shared the stream of `GEO`, so one stream mixed several queries and `egeo loop decide` read them as one. These values now get a short hash suffix (`q-1a2b3c4d.jsonl`, `geo-1a2b3c4d.jsonl`). Names of existing streams for ASCII and accented Latin queries are unchanged. The collectors and `decide` now share one definition (`workspace.stream_slug`). Existing records in `untitled.jsonl` are not moved; each still carries its `query`.
- `egeo optimize` and page-mode `egeo fix-gaps` no longer drop the first line of the body when the title comes from frontmatter. Before, an opening paragraph (or a first `##` heading) was removed before the rewriter and the fidelity gate saw it, so it was missing from `optimized/` whatever the model did. This is what removed the "Last verified" line and the opening definition in the runs recorded in `docs/examples.md`.
- `egeo loop decide` no longer sticks on the first graded proposal. In 2.4.0 the proposal never closed, so every run appended another grade for the same window and no further action was ranked. Each window is now graded once, and a proposal closes on `verified`, `resolved_unattributed`, `withdrawn` or its 28-day grade. Duplicate grade lines already in a ledger are folded when read.
- `egeo loop decide`: `propose_page_owner` proposals are graded from `project.yaml`. Before, they returned `wait_for_window` forever from day 7 and blocked every other action.
- URL audit: `ai_crawler_access` now fails only when an AI search crawler (OAI-SearchBot, ChatGPT-User, Claude-SearchBot, Claude-User, PerplexityBot, Perplexity-User) is blocked. Blocked training crawlers (GPTBot, ClaudeBot, Google-Extended), as in Cloudflare's default Bot Preference Sync, are noted in the evidence instead of failing the check.
- URL audit: bot challenges returned with HTTP 200, 403, 429 or 503 now produce a challenged report with unverifiable page checks and no LLM rewrite, instead of auditing challenge text or returning `fetch_failed`. The landing page explains the challenge and its implications for AI crawlers.
- URL audit: derived queries strip a first or last title segment that names the site, such as ` - Wikipedia` or ` | BBC`; visitor queries remain unchanged.
- Deployment: a local systemd user timer checks the audit API every 5 minutes and sends alerts on state changes, distinguishing tunnel/Cloudflare failures from app failures. The GitHub health workflow is now an hourly best-effort backstop.

## [2.4.0] - 2026-11-09

### Added
- `.github/workflows/audit-health.yml`: probes the public audit API every 15 minutes, retries 3 times before failing, and GitHub emails on failure.
- **Free URL audit on egeoagents.com** (openspec `add-public-url-audit`). A visitor pastes a URL and gets a report:
  - seven deterministic checks (AI-crawler access in `robots.txt`, `/llms.txt`, JSON-LD, title, meta description, one `h1`, text visible without JavaScript), each `pass` / `fail` / `unverifiable` with evidence and a fix;
  - the 10 GEO features from the offline Analyzer, labeled as a heuristic, with no aggregate score;
  - one section rewritten by the LLM, shown only if it passes the deterministic fidelity rules.

  No account or email is needed, and the report link (`/#audit=<id>`) expires after 24 h.

  The form, the docs page `/docs/url-audit/`, its sidebar entry and its `llms.txt` line stay out until the API is live. The site build flag `PUBLIC_AUDIT_ENABLED` turns them on (see `docs/audit-service.md`).
- `egeo/url_audit.py` (stdlib only): the audit core, with an SSRF-guarded fetcher. Every hop is re-validated, only public addresses are allowed, and the connection is pinned to the vetted address. The module also adds an HTML→Markdown converter.
- `egeo/audit_service.py` and the optional extra `egeo[audit-service]` (FastAPI, uvicorn). It provides `POST /api/audit` and `GET /api/audit/{id}`, plus:
  - a per-IP daily limit (stores a salted hash, never the raw IP) and a 1 h cache;
  - a global daily cap on LLM rewrites (degrades to `skipped_budget`) and a 30 s deadline;
  - a 24 h SQLite report store.

  The `egeo-audit-service` command starts the service.
- `deploy/audit-service/` (Dockerfile; compose with a Cloudflare Tunnel and no published ports) and the `docs/audit-service.md` runbook.
- Site: the audit form in the hero, an in-page report view, and the `/docs/url-audit/` page explaining what the audit measures and what it does not.


### Fixed
- URL audit: a rewrite that comes back unchanged is now reported as `no_change` ("nothing to improve for this query"), not as a before/after with identical sides. Site headers (a heading that is only a link) and link-list sections (navigation, footers, tables of contents, CTA blocks) are no longer picked for rewriting (openspec `update-audit-rewrite-quality`).
- URL audit: the rewrite call can now use providers that need specific request settings. `REWRITER_TEMPERATURE` overrides the temperature, and `REWRITER_EXTRA_BODY` adds JSON fields to the request body (for example, Moonshot Kimi with `{"thinking": {"type": "disabled"}}` and temperature 0.6). `llm_client.chat_text` gains an `extra_body` argument that cannot replace `model` or `messages`.
- URL audit: when `robots.txt` comes back as an HTML page (a bot challenge or a soft 404), the AI-crawler check now reports `unverifiable` instead of `pass`. Seen live on theguardian.com during the smoke test.
- `egeo-audit-service --help` now prints usage and exits. Before, it started the server.

### Security
- Site: security update for the documentation site's npm dependencies (9 non-major bumps, #78).

### Known limitations
- Deployment: the user-systemd deployment is verified in production. The Dockerfile and Compose files are included, but the Docker image build has not been verified in the current environment.
- Site tooling: `npm audit` on the release commit reports 2 remaining dependency advisories (`sharp`: high; `postcss-selector-parser`: moderate). They belong to the site build toolchain, not the Python wheel; remediation is left for a dedicated dependency update.

## [2.3.0] - 2026-10-16

### Changed
- **Breaking (experimental section-mode JSON only):** `already_best` is now a warning, not a verdict (owner decision 2026-10-16, openspec `update-fix-gaps-already-best-warning`). When Jev scores your best section above every cited source, section mode still rewrites that section through the same fidelity rules, fidelity judge and re-check, and the page gets its real outcome status. `diagnosis.warning` is `"own_text_already_competitive"`, `diagnosis.status` is `"own_leads"` (was `"already_best"`), and `offpage` still lists the cited sources (reason `own_text_already_competitive`). The page status `already_best` and its CLI line are gone. Page mode, the default, is unchanged.
- **Breaking (experimental section-mode JSON only):** section mode now scores each candidate with an independent Jev Noul question instead of one Choice question (owner decision D2, openspec `update-jev-blind-validation`). In `fix-gaps.json` the page `diagnosis` reports `scorer: "noul"` and `scores` in place of `probabilities` / `confidence`; `verification` reports `score_before` / `score_after` in place of `p_before` / `p_after`. `own_leads` (formerly `already_best`) and `won` require the best own section to score strictly above every source (ties count as losing). Page mode, the default, is unchanged.
- Jev now sees neutral candidate ids (`c01`, `c02`, …) in an order derived from the query and the texts, so it cannot tell your sections from the cited sources. Diagnosis and verification use the same ids.
- `jev_validation` reports the pre-registered v4 validation of the configuration section mode runs (`protocol: "v4"`, `scorer: "noul"`, `ids: "blind"`, `unit: "sections"`): mean AUC 0.559 (95% CI 0.489–0.637, 30 queries, 2026-10-15), below the 0.65 gate, so `status` stays `"experimental"` and every Jev diagnosis and verification keeps `"experimental": true`. The 2.2.0 figures move to `jev_validation.previous`, labeled `choice, leaky ids, page excerpts`.
- `eval/jev_selection` scores with the product function on sections (`own_source`), adds `--ids {blind,leaky}`, `--prereg-sha` (required for live runs) and `--repo-root`, and drops `--scorer`.
- The offline mock answers Noul questions by query-word overlap instead of a constant 0.9.

### Added
- `eval/jev_selection/PREREG-v4.md` (registered 2026-10-08, commit `56ef2db`) and `queries-v3.json`: the v4 validation protocol, the query list and its hash, the gate and the consequences of passing and failing. The leak diagnostic and the v4 result are in `eval/jev_selection/README.md`.
- Loop-mode SERP collector: `--engine serply` (Google results via the Serply API, `SERPLY_API_KEY`), next to `brave` and `serpbase`, with an offline fixture for contract tests (`collectors/fixtures/serp_serply_response.json`).
- `/geo:batch` reports progress as it goes: `Processing batch (N files)...`, then one `[i/N] <file> ✓` (or `✗ <reason>`) line per file.
- `docs/examples.md`: three real before/after runs of `egeo optimize`, including where the rewriter removed dates, source links and data points that matter for citation.

### Known limitations
- Jev diagnosis and verification in section mode **failed** their pre-registered validation (mean AUC 0.56 against a 0.65 gate). When Jev judged the own section best, Perplexity cited the page in 1 of 6 queries. The `own_text_already_competitive` warning is a weak signal; confirm with `remeasure`. Section mode stays experimental and opt-in; page mode, the default, does not use Jev.

## [2.2.0] - 2026-09-26

### Known limitations
- Jev validation is **provisional**: the candidate ids Jev sees (`own_sXX` / `src_N`) reveal which candidates are the user's own sections, so the reported AUC (0.62) and own-page accuracy (0.17) may be biased. Neutral ids and a re-run of the validation are planned (openspec `update-fix-gaps-section-rewrite`, task 4.1). Page mode, the default, does not use Jev.

### Changed
- `egeo fix-gaps` page mode now pre-checks `OPENAI_API_KEY` (outside `GEO_EVAL_MOCK`) and exits 2 before any work instead of failing mid-run.

### Added
- `fix-gaps` **section mode available via `--mode sections`** (experimental); page mode remains the default until `remeasure` evidence shows section mode helps. Section mode: per-section rewrite with deterministic **fidelity gates** (heading, links, numbers, table rows, code blocks, length), a Jev fidelity judge and a Jev before/after re-check. Rejections (`rejected_fidelity_rules`, `rejected_fidelity_judge`, `rejected_worse`) keep the original text untouched; a rewriter LLM failure marks the page `rewriter_error` and the run continues. Section mode pre-checks `TYPESAFE_API_KEY` and `OPENAI_API_KEY`.
- Jev diagnosis/verification marked **experimental** (`"experimental": true`) with the validation numbers in every report's `jev_validation` block: text-competitiveness only; the same single-choice comparison scored mean AUC 0.62 (95% CI 0.56–0.67, 30 queries, 2026-09-25, full-page excerpts), below the 0.65 bar, with own-page accuracy 0.17. Not a prediction of citation. The Jev fidelity judge is not validated directly.
- `already_best` off-page recommendation: the sources the engine cited, so you can get mentioned or linked by them.
- `eval/jev_selection`: the validation harness (noul + choice scorers, bootstrap CI) and README with the pre-registered method and results.

## [2.1.0] - 2026-09-25

### Added
- `egeo fix-gaps`: reads an AI-visibility tracker's report (geo-optimizer-skill `geo citations --format json`, or a generic `query`/`cited` JSON/CSV), maps each uncited query to its local page through `project.yaml`, and rewrites each losing page once with the `optimize` pipeline. Writes `fix-gaps.json` with unmatched/skipped reasons and a re-measure list. Source files are never modified.
- `project.yaml`: optional `pages[].source` (path to the page's local file).

## [2.0.1] - 2026-09-14

First release where the published PyPI package actually runs the full CLI
outside the repository tree. Includes the loop capabilities merged since
v2.0.0, which the broken 2.0.0 wheel never delivered in working form.

### Fixed

- **Wheel packaging:** the PyPI wheel now ships the runtime resources
  (`prompts/`, `collectors/` incl. fixtures, `SUBSTRATE.md`,
  `examples/project.yaml`) under `egeo/resources/`, and resource resolution
  falls back to the packaged copies when the repository tree is absent
  (`egeo.resource_root()`). The 2.0.0 wheel could not run `optimize`,
  `evaluate`, `loop collect`, `loop decide` or a clean `loop doctor` outside
  the repo (see `docs/baseline-evidence-loop-2026-09-11.md`). A CI wheel
  install smoke test now guards the packaged workflow, and
  `tests/test_resources.py` fails if the packaged copies drift from the
  repo-root canonical files.
- An explicit `PythonRuntime(root=...)` keeps full control of prompt/schema
  locations; `resource_root()` is only the default.

### Added

- **Loop mode** (opt-in): eGEOagents can now run as a continuous loop instead of
  a one-shot pipeline. One-shot behavior is unchanged and never requires a
  workspace.
  - **Workspace** (`egeo/workspace.py`): all loop state resolves from
    `$EGEO_HOME` (default `~/.egeo/`) — `LOG.md`, `config.yaml`, `signals/`,
    `docs/`, `data/`, `domains/`, `prompts/`. Bootstrap is idempotent and never
    overwrites an existing file. The repo tree is never written to by a loop run,
    a collector pass, or a prompt optimization.
  - **`SUBSTRATE.md`** vendored from `loopstack` — the artifact/layout contract —
    plus `egeo/substrate_lint.py` to enforce the mechanically checkable parts
    (frontmatter, domain charters, `LOG.md` grammar).
  - **`egeo loop` command group** (`egeo/loop.py`): `doctor` (bootstrap +
    health check), `collect <serp|page>` (collector pass), `run <domain>`
    (resolve and print the run plan; `--dry-run` writes nothing), and
    `decide` (deterministic next-action ranking over collector data, the
    portable `project.yaml` contract and the append-only outcome ledger).
    LLM-free by design — the interpretive work is performed by the agent.
  - **Portable project contract** (`$EGEO_HOME/project.yaml`, example in
    `examples/project.yaml`): project identity, tracked pages and query
    records move out of the machinery `config.yaml`, validated on load.
  - **Collectors** (`collectors/`): deterministic, budget-aware, append-only
    JSONL senses — `serp` (Brave API, top-10 + target position) and `page`
    (content hash, title, meta description, JSON-LD types, word count), both with
    offline `--fixture` support and a documented 10-point contract.
  - **`geo-loop` skill and `/geo:loop` command**: the run contract — one bounded
    unit of work, exactly one Timeline entry ending in an `Outcome:` class, and
    exactly one `LOG.md` line, verified before exit.
  - **OpenSpec change** `add-geo-loop` with the `geo-loop-runtime` and
    `loop-collectors` specs.

### Changed

- `geo_eval.py` now resolves prompts workspace-first: a file in
  `$EGEO_HOME/prompts/` overrides its repo `prompts/` counterpart, and
  `optimize` writes its result there, so the repo `prompts/` stay pristine in
  loop mode. With no workspace, behavior is identical to before.

## [2.0.0] - 2026-06-30

Runtime-agnostic execution: a standalone `egeo` CLI and a pluggable runtime
adapter layer, so the same GEO engine runs outside Claude Code without
duplicating any optimization logic.

### Added

- **Runtime adapter layer** (`egeo/runtimes.py`): a `RuntimeAdapter` interface
  with a `python` (aliases `cli`, `local`) in-process adapter and a
  `claude-code` (alias `claude`) host-executed descriptor, plus a small registry
  (`get_runtime`, `list_runtimes`, `runtime_status`). New `egeo runtimes`
  command prints live adapter status.
- **Standalone `egeo` CLI** (`egeo/cli.py`, `python -m egeo`) exposing:
  - `optimize <file>` — full pipeline (analyze → rank → rewrite → schema) that
    writes `report.md`, `optimized/*.md`, `schema/*.json`, and `analysis.json`.
  - `evaluate` — the evaluation harness, delegating to `geo_eval.py` with
    byte-identical output.
  - `optimize-prompts` — meta-optimizes the rewriter prompt (non-destructive by
    default, mirroring `geo_eval.py optimize`).
  - `runtimes` — list available runtime adapters.
- **Agent wrappers** (`egeo/agents.py`) and **pipeline** (`egeo/pipeline.py`)
  that reuse `geo_eval.py` (`_rank_candidates`, `_rewrite_description`) and
  `llm_client.py` — **no duplicated optimization logic**. The whole CLI honors
  `GEO_EVAL_MOCK=1` for deterministic, offline runs (no API key).
- **Packaging** (`pyproject.toml`): installs the `egeo` package alongside the
  existing `geo_eval`/`llm_client` modules and registers the `egeo` console
  script (`pip install -e .`).
- **Release automation** (`.github/workflows/release.yml`): on `v*` tags (or
  manual `workflow_dispatch`), extracts the matching `CHANGELOG.md` section and
  publishes a GitHub Release via `gh`, using the GitHub-injected token (no PAT).
- **OpenSpec change** `add-runtime-adapters` with proposal, tasks, design, and a
  new `runtime-adapters` capability spec.

### Changed

- **CI** (`.github/workflows/ci.yml`): added a CLI smoke test that runs
  `egeo runtimes`, `egeo evaluate`, and a full `egeo optimize` under
  `GEO_EVAL_MOCK=1`, then validates the emitted JSON-LD. Existing quality gates
  are unchanged.
- **README.md**: new "Standalone CLI (`egeo`)" and "Supported Runtimes" sections
  documenting installation, commands, offline mode, and the runtime matrix.

## [1.1.0] - 2026-06-29

Quality hardening and a transparent, reproducible evaluation harness.

### Added

- **Deterministic MOCK LLM client** (`llm_client.py`) gated by `GEO_EVAL_MOCK=1`,
  enabling the evaluation harness to run offline in CI with no API key.
- **Smoke dataset** `eval/datasets/geo_smoke.jsonl` (7 query/candidate examples).
- **Python validators** under `scripts/`:
  - `validate_skills.py` — validates `SKILL.md` frontmatter (`name`,
    `description`), kebab-case names, and global name uniqueness.
  - `validate_jsonld.py` — structural JSON-LD validation via `jsonschema`.
- **JSON-LD schema templates** in `geo-output/schema/`: `Organization.json`,
  `Product.json`, `Service.json`, `Article.json`, `FAQPage.json` — all pass
  `validate_jsonld.py`.
- **Continuous Integration** (`.github/workflows/ci.yml`): SKILL.md frontmatter
  validation, JSON-LD validation, deprecated-slug link check, a non-blocking
  skills.sh parser smoke test, and `evaluate --limit 5` with the MOCK client.
- **Monthly QA workflow** (`.github/workflows/qa-monthly.yml`): parser
  validation, dead-link scan, metadata completeness, and release/tag freshness.
- **Evaluation documentation** (`docs/evaluation.md`): dataset format, commands,
  metric definitions (`avg_rank_improvement`, `win_rate`,
  `stderr_rank_improvement`), and an explicit proxy-vs-real-measurement
  limitation. Linked from the README with a CI badge and a "Reproducible
  results" section.
- **OpenSpec change** `harden-quality-and-expose-eval` with proposal, tasks,
  design, and the new `quality-gates` capability spec.
- **CHANGELOG.md** (this file).

### Changed

- **`optimize` is now non-destructive by default.** It writes the optimized
  prompt to `prompts/rewriter_user.candidate.txt` instead of overwriting
  `prompts/rewriter_user.txt`. Use the new `--apply` flag to overwrite the
  working prompt in place.
- `README.md` gained a CI badge, an Evaluation Harness docs link, and a
  "Reproducible Results" section.

### Notes

- Evaluation metrics are an **LLM-ranker proxy**, not a measurement of real
  AI-search engine rankings. See `docs/evaluation.md`.

[Unreleased]: https://github.com/mverab/eGEOagents/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/mverab/eGEOagents/releases/tag/v1.1.0
