# runtime-adapters Specification

## Purpose

The runtime-agnostic four-agent contract and the standalone `egeo` CLI, including the `egeo optimize` pipeline: content-type prompt selection and the deterministic fidelity gate that keeps lossy rewrites out of `optimized/`.

## Requirements

### Requirement: Runtime-Agnostic Agent Contract
The system SHALL define the four GEO agents (Analyzer, Ranker, Rewriter, Indexer) as a runtime-agnostic contract that is independent of any specific host runtime.

#### Scenario: Agents are defined once and shared across runtimes
- **WHEN** a runtime adapter is asked to construct the Analyzer, Ranker, Rewriter, or Indexer
- **THEN** every adapter returns an object implementing the same agent contract
- **AND** the Ranker and Rewriter agents delegate to the existing `geo_eval` ranking and rewriting functions rather than re-implementing them

#### Scenario: Ranker and Rewriter reuse the shared prompts and harness
- **WHEN** the Ranker ranks candidates or the Rewriter rewrites a description
- **THEN** it uses the templates in `prompts/` and the client returned by `llm_client.get_client()`
- **AND** no ranking or rewriting logic is duplicated outside `geo_eval.py`

### Requirement: Pluggable Runtime Adapters
The system SHALL provide a runtime adapter layer with a registry so that multiple runtimes can supply implementations of the four-agent contract.

#### Scenario: Python runtime executes the agents in-process
- **WHEN** the `python` (alias `cli`) runtime is selected
- **THEN** the agents execute in-process using `llm_client` and the `prompts/` templates
- **AND** the runtime reports itself as available

#### Scenario: Claude Code runtime is a host-executed descriptor
- **WHEN** the `claude-code` runtime is selected
- **THEN** it maps each agent to its `.claude/agents/*.md` definition and slash command
- **AND** it reports itself available only when a `.claude/` directory is present
- **AND** attempting to execute one of its agents in-process raises a clear error directing the user to run it via Claude Code

#### Scenario: Runtimes are discoverable through a registry
- **WHEN** `list_runtimes()` is called or `egeo runtimes` is run
- **THEN** the known runtimes are returned with their names and availability status

### Requirement: Standalone `egeo` CLI
The project SHALL provide a standalone `egeo` command, runnable as `egeo` or `python -m egeo`, exposing the GEO pipeline outside Claude Code.

#### Scenario: Optimize a local file end-to-end
- **WHEN** a user runs `egeo optimize <file>`
- **THEN** the analyze → rank → rewrite → index pipeline runs against the file
- **AND** `report.md`, `analysis.json`, an optimized content file, and a JSON-LD schema file are written to the output directory

#### Scenario: Evaluate mirrors the harness
- **WHEN** a user runs `egeo evaluate --dataset <path> [--limit N]`
- **THEN** the command delegates to `geo_eval.evaluate`
- **AND** prints a summary containing `avg_rank_improvement`, `win_rate`, and `stderr_rank_improvement`

#### Scenario: Optimize-prompts mirrors the meta-optimizer
- **WHEN** a user runs `egeo optimize-prompts --train <path> --val <path>`
- **THEN** the command delegates to `geo_eval.optimize`
- **AND** it is non-destructive by default, writing to `prompts/rewriter_user.candidate.txt` unless `--apply` is passed

#### Scenario: List runtimes
- **WHEN** a user runs `egeo runtimes`
- **THEN** the CLI lists `python` and `claude-code` with their availability

### Requirement: Offline Deterministic CLI Execution
The `egeo` CLI SHALL run end-to-end without network access or API keys when the mock client is enabled, so it can execute in CI.

#### Scenario: Optimize runs offline under the mock client
- **WHEN** `GEO_EVAL_MOCK=1 egeo optimize <file>` is run
- **THEN** no outbound network request is made
- **AND** the pipeline completes and writes its artifacts

#### Scenario: Evaluate runs offline under the mock client
- **WHEN** `GEO_EVAL_MOCK=1 egeo evaluate --dataset eval/datasets/geo_smoke.jsonl --limit 3` is run
- **THEN** the command exits successfully and prints the metric summary

#### Scenario: Emitted schema passes JSON-LD validation
- **WHEN** the Indexer writes a JSON-LD schema file during `egeo optimize`
- **THEN** the file passes `scripts/validate_jsonld.py`

### Requirement: CI Smoke Test for the CLI
Continuous integration SHALL exercise the `egeo` CLI on every push and pull request to protected branches using the mock client.

#### Scenario: CLI smoke test runs in CI
- **WHEN** CI runs on a pull request targeting `main` or a `release/**` branch
- **THEN** it runs `python -m egeo optimize`, `python -m egeo evaluate`, and `python -m egeo runtimes` with `GEO_EVAL_MOCK=1`
- **AND** a non-zero exit from any of those commands fails the build
- **AND** the pre-existing quality gates remain unchanged

### Requirement: Automated GitHub Release Publishing
The repository SHALL publish a GitHub Release automatically when a version tag is pushed, sourcing the release notes from `CHANGELOG.md`.

#### Scenario: Tag push publishes a release
- **WHEN** a tag matching `v*` is pushed
- **THEN** the release workflow resolves the tag, extracts the matching `## [VERSION]` section from `CHANGELOG.md`, and publishes a GitHub Release with those notes

#### Scenario: Manual dispatch publishes a release
- **WHEN** the workflow is triggered via `workflow_dispatch` with a `tag` input
- **THEN** it publishes (or updates) the release for that tag

#### Scenario: Missing changelog section falls back gracefully
- **WHEN** `CHANGELOG.md` has no section for the released version
- **THEN** the workflow uses an auto-generated notes placeholder instead of failing

### Requirement: Documented Supported Runtimes and CLI Usage
The project SHALL document which runtimes are supported and how to use the `egeo` CLI.

#### Scenario: README documents runtimes and the CLI
- **WHEN** a user reads `README.md`
- **THEN** a "Supported Runtimes" section lists the supported runtimes and their status
- **AND** CLI usage for `optimize`, `evaluate`, `optimize-prompts`, and `runtimes` (including the `GEO_EVAL_MOCK=1` offline path) is documented

### Requirement: Page Rewrites Pass Deterministic Fidelity Rules

`egeo optimize` and page-mode `egeo fix-gaps` SHALL check the rewritten body against the original with the deterministic fidelity rules before writing it: no link or number removed or added, no fewer table rows, fenced code blocks unchanged, and at least 80% of the original word count. Ordered-list markers SHALL NOT count as numbers.

#### Scenario: Thin page grows

- **WHEN** a 28-word page is rewritten to 90 words with no link or number added or removed
- **THEN** the fidelity status is `passed`

#### Scenario: List markers are layout

- **WHEN** the rewrite turns a paragraph into a numbered list and changes nothing else
- **THEN** no `number_added` violation is reported

### Requirement: Failing Rewrites Are Repaired Once Or Kept Out Of `optimized/`

On a fidelity violation the rewriter SHALL be called exactly once more with the violations. A rewrite that still fails SHALL be written under `rejected/`, not `optimized/`, and reported with its violations. `--allow-lossy` SHALL write it under `optimized/` and still report the violations.

#### Scenario: Rewrite drops a source link

- **WHEN** the rewrite omits a URL present in the original and the repair attempt omits it too
- **THEN** no file is written under `optimized/`
- **AND** the rewrite is written under `rejected/`
- **AND** the report and `analysis.json` list `link_removed:<url>` with status `rejected`

#### Scenario: Repair attempt restores what was lost

- **WHEN** the first rewrite removes a number and the second one keeps it
- **THEN** the second rewrite is written under `optimized/`
- **AND** the fidelity status is `repaired` with `attempts: 2`

#### Scenario: Owner accepts a lossy rewrite

- **WHEN** `--allow-lossy` is set and the rewrite still fails after the repair attempt
- **THEN** the rewrite is written under `optimized/`
- **AND** the fidelity status is `lossy_allowed` with the violations listed

### Requirement: Rewriter Prompt Matches The Content Type

`egeo optimize` SHALL accept `--content-type auto|product|article`. With `auto`, a body of at least 150 words or at least 3 headings SHALL be treated as `article`, otherwise as `product`. `article` SHALL use the `rewriter_article_*` prompts, which do not ask for a "Best for" line or superlatives. The `product` prompts SHALL ask for a "Best for" line and SHALL forbid invented features, benefits and promotional claims. The chosen content type SHALL be reported.

#### Scenario: Long guide

- **WHEN** a 600-word guide is optimized with the default `--content-type auto`
- **THEN** the article prompts are used
- **AND** the report states `content_type: article`

#### Scenario: Short product description

- **WHEN** a 28-word product page is optimized with the default
- **THEN** the product prompts are used

#### Scenario: Product prompt rules

- **WHEN** the product user prompt is read
- **THEN** it asks for a "Best for ..." line
- **AND** it forbids invented features, a "Why choose us" section and promotional claims such as "comprehensive" or "#1"

### Requirement: Optimize Outputs Carry No Aggregate Score

`egeo optimize` SHALL NOT print or write a single aggregate GEO score. The CLI output, `report.md`, `analysis.json` and the `--json` summary SHALL present the ten analyzer signals individually, labeled as a keyword heuristic that is not a ranking score.

#### Scenario: CLI output

- **WHEN** `egeo optimize` finishes
- **THEN** the output states how many of the ten signals were detected and names the ones not found
- **AND** it contains no score out of 100

#### Scenario: Machine-readable outputs

- **WHEN** `analysis.json` and the `--json` summary are written
- **THEN** neither contains `total_score` or `geo_score`
- **AND** the ten per-signal values are present

### Requirement: Fidelity Rules Flag Added Claims

The deterministic fidelity rules SHALL report `claim_added:<term>` when the rewrite contains a promotional or absolute claim term from `CLAIM_TERMS` that appears nowhere in the original. `CLAIM_TERMS` SHALL include urgency and scarcity phrases that assert a time or stock limit. Matching SHALL be case-insensitive, on whole words, and SHALL ignore URLs and fenced code blocks. "Best for ..." SHALL NOT count as a claim.

#### Scenario: Invented superlative on a product page

- **WHEN** a page rewrite adds "comprehensive" to a description that never used it
- **THEN** the violation `claim_added:comprehensive` is reported and the repair attempt runs

#### Scenario: Intent line

- **WHEN** a product rewrite starts with "Best for small teams"
- **THEN** no `claim_added` violation is reported for it

#### Scenario: Claim already in the original

- **WHEN** the original already says "best" and the rewrite repeats it
- **THEN** no `claim_added` violation is reported

#### Scenario: Invented deadline

- **WHEN** a rewrite adds "Limited time offer!" to a description that states no time limit
- **THEN** the violation `claim_added:limited time` is reported

#### Scenario: Real deadline already on the page

- **WHEN** the original says "The offer ends soon" and the rewrite keeps "ends soon"
- **THEN** no `claim_added` violation is reported

#### Scenario: Call to action is not urgency

- **WHEN** a rewrite adds "Start today" or "Get started now"
- **THEN** no `claim_added` violation is reported
