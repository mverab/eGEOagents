<div align="center">

# E-GEO

### Open-source **Generative Engine Optimization (GEO)** CLI & Claude Code skills

<p>
  <a href="https://github.com/mverab/eGEOagents/actions/workflows/ci.yml"><img src="https://github.com/mverab/eGEOagents/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="MIT License" /></a>
  <a href="https://github.com/mverab/eGEOagents/stargazers"><img src="https://img.shields.io/github/stars/mverab/eGEOagents?style=social" alt="GitHub Stars" /></a>
  <a href="https://github.com/mverab/eGEOagents/network/members"><img src="https://img.shields.io/github/forks/mverab/eGEOagents?style=social" alt="GitHub Forks" /></a>
  <a href="https://github.com/mverab/eGEOagents/issues"><img src="https://img.shields.io/github/issues/mverab/eGEOagents" alt="Issues" /></a>
  <a href="https://arxiv.org/abs/2511.20867"><img src="https://img.shields.io/badge/arXiv-2511.20867-b31b1b.svg" alt="Research Paper" /></a>
  <a href="https://pypi.org/project/egeo/"><img src="https://img.shields.io/pypi/v/egeo" alt="PyPI" /></a>
</p>

<p>
  <a href="https://claude.com/claude-code"><img src="https://img.shields.io/badge/Built%20with-Claude%20Code-8B5CF6?logo=anthropic" alt="Built with Claude Code" /></a>
  <a href="CONTRIBUTING.md#ai-transparency"><img src="https://img.shields.io/badge/🤖-AI--Assisted-blueviolet" alt="AI-Assisted" /></a>
</p>

> **Measure AI citations, detect gaps, rewrite without inventing facts, and re-measure.**<br />
> Deterministic fidelity gate (links, numbers, claim and urgency terms, tables, code blocks) + JSON-LD schema + continuous loop mode.

[**Website & Free URL Audit**](https://egeoagents.com/) • [**Case Study**](https://egeoagents.com/case-study/) • [**CLI Reference**](https://egeoagents.com/docs/cli/) • [**Issues**](https://github.com/mverab/eGEOagents/issues) • [**Research Paper**](https://arxiv.org/abs/2511.20867)

<sub>AI-Assisted Development — <a href="CONTRIBUTING.md#ai-transparency">see what is AI-generated vs. human-authored</a></sub>

</div>

---

## Quick Start

Install the standalone CLI and run a local mock-LLM pass (no API key needed):

```bash
pip install egeo
cat <<'EOF' > sample.md
# Acme Analytics

Privacy-friendly web analytics for SaaS teams with EU hosting, 1-minute setup, and zero cookies.
EOF
GEO_EVAL_MOCK=1 egeo optimize sample.md --out-dir ./geo-output
```

Drop `GEO_EVAL_MOCK=1` and set `OPENAI_API_KEY` (required; optionally set `OPENAI_BASE_URL` for OpenAI-compatible endpoints) for a live run.

The run writes `report.md`, `optimized/*.md`, `schema/*.json` and `analysis.json` to `geo-output/`. Signals and rank positions are heuristics (in a mock run they are placeholders), not measurements of any search engine.

Prefer Claude Code? You can also use E-GEO as Claude Code agents and skills (`npx skills add https://github.com/mverab/eGEOagents`) — see [docs/getting-started.md](docs/getting-started.md).

**Deterministic fidelity gate (`egeo/fidelity.py`).** Before anything is written, the rewrite is compared with the original:

- no link or number removed, and none added;
- no promotional or absolute claim from a fixed English and Spanish term list that the original never made ("#1", "industry-leading", "guaranteed", "la mejor", …); "Best for …" is allowed;
- no urgency or scarcity the original never stated ("limited time", "act now", "por tiempo limitado", …);
- no table row lost, and fenced code blocks unchanged;
- at least 80% of the original word count, for originals of 20 words or more (section mode also caps length at 1.6× and keeps the heading).

The gate matches terms, not meaning: an invented feature such as "real-time" is not caught, so review the output before you publish it.

**On failure:** `egeo optimize` and `egeo fix-gaps` (default `--mode page`) make one repair attempt before sending a still-failing rewrite to `rejected/`. Experimental `egeo fix-gaps --mode sections` rejects immediately with no repair attempt (`rejected_fidelity_rules`), and the URL audit withholds immediately (`withheld_fidelity`).

---

## Core Workflows

### 1. Fix citation gaps from any tracker (`egeo fix-gaps`)

Trackers show where answer engines skip your site; `egeo fix-gaps` maps uncited queries to local pages via `project.yaml` and rewrites only the pages with gaps (without modifying your source files):

```bash
geo citations --brand "Acme" --domain acme.com --format json --output gaps.json   # or any tracker's CSV/JSON export
egeo fix-gaps gaps.json --project project.yaml --dry-run                          # preview planned rewrites
egeo fix-gaps gaps.json --project project.yaml --out-dir fix-gaps-output          # run rewrites with fidelity gate
```

Full reference (including experimental `--mode sections`): [CLI Reference](https://egeoagents.com/docs/cli/#egeo-fix-gaps) ([source](site/src/content/docs/docs/cli.md)).

### 2. Continuous monitoring (`egeo loop`)

Opt-in loop mode stores state outside your repo in `$EGEO_HOME` (default `~/.egeo/`) using deterministic, LLM-free collectors (`serp`, `page`, `ai_overview`) and an outcome ledger (`egeo loop doctor|collect|decide|mark|run`). Full guide, workspace layout, and cron scheduling: [GEO Loop](https://egeoagents.com/docs/geo-loop/) ([source](site/src/content/docs/docs/geo-loop.md)).

### 3. Public URL Audit

Paste any URL at [egeoagents.com](https://egeoagents.com/) for seven deterministic technical checks, a heuristic GEO signal breakdown (no aggregate score), and one fidelity-checked section rewrite — or self-host `egeo-audit-service` ([URL Audit docs](site/src/content/docs/docs/url-audit.md), [runbook](docs/audit-service.md)).

---

## CLI Commands

| Command | What it does |
|---------|--------------|
| `egeo optimize <file>` | Analyze → rank → rewrite → fidelity gate → JSON-LD schema (`--dry-run`, `--content-type`, `--format`) |
| `egeo fix-gaps <file>` | Turn tracker JSON/CSV citation gaps into fidelity-checked page (or section) rewrites |
| `egeo loop <cmd>` | Manage `$EGEO_HOME` workspace: `doctor`, `collect`, `decide`, `mark`, `run` |
| `egeo evaluate` | Run the offline/live prompt evaluation harness (`geo_eval.py`) |
| `egeo optimize-prompts` | Meta-optimize the rewriter prompt (non-destructive by default) |
| `egeo runtimes` | Inspect available runtime adapters (`python`, `claude-code`) |

`GEO_EVAL_MOCK=1` mocks **only the LLM client** (and section-mode Jev/source stubs in `fix-gaps --mode sections`); it does **not** disable HTTP calls in loop collectors (`serp`, `page`, `ai_overview`) or URL audits. To run loop collectors with zero network access, pass `--fixture <path>` (for example, `egeo loop collect serp --fixture collectors/fixtures/serp_brave_response.json` or `egeo loop collect page --fixture collectors/fixtures/pages/`). Full flags and environment variables: [site/src/content/docs/docs/cli.md](site/src/content/docs/docs/cli.md).

---

## Research, Case Study & Evaluation

- **Case study (observational):** We run 10 fixed Perplexity queries on ourselves roughly weekly. Across 22 valid snapshots over 20 weeks, generic mentions rose **2.1×–3.0×** depending on window (ISO week vs. run), while own-domain citations stayed nearly flat — observational, non-causal data. Full log and reproducible stats script: [public case study](https://egeoagents.com/case-study/).
- **Research basis:** [arXiv:2511.20867](https://arxiv.org/abs/2511.20867) (Bagga et al., NeurIPS 2026) and [Aggarwal et al. (KDD 2024)](https://arxiv.org/abs/2311.09735). The analyzer's ten features are the ones the first version of the E-GEO paper (v1) found in its optimized prompts: ranking emphasis, user intent, competitiveness, reviews and ratings, a compelling narrative, authoritativeness, USPs, urgency, scannability and factuality. The NeurIPS version scores a revised list. Rewrites apply the features only within the fidelity rules above. Details: [Research](https://egeoagents.com/research/) ([source](site/src/content/docs/research.md)).
- **Evaluation harness:** Verify prompt behavior locally with the same offline check that runs in [CI](.github/workflows/ci.yml):

```bash
GEO_EVAL_MOCK=1 egeo evaluate --dataset eval/datasets/geo_smoke.jsonl --limit 5 --verbose
```

> **Honest scope:** harness rank numbers are an LLM-ranker proxy, not real ChatGPT/Perplexity measurements. See [docs/evaluation.md](docs/evaluation.md).

---

## Documentation

| Resource | Description |
|----------|-------------|
| [CLI Reference](site/src/content/docs/docs/cli.md) | Complete `egeo` commands, flags, fidelity gate, and supported runtimes |
| [Getting Started (Claude Code & skills.sh)](docs/getting-started.md) | Secondary Claude Code setup, `/geo` commands, and `skills.sh` install |
| [GEO Loop](site/src/content/docs/docs/geo-loop.md) | `$EGEO_HOME` workspace, collectors, `decide`/`mark`, and scheduling |
| [How It Works](docs/how-it-works.md) | Architecture, agents, and repository layout |
| [URL Audit](site/src/content/docs/docs/url-audit.md) | Seven deterministic checks, fidelity rules, and limits |
| [Evaluation Harness](docs/evaluation.md) | Dataset format, metrics, and limitations |
| [FAQ & Glossary](docs/faq.md) | Common questions and GEO/AEO/llms.txt glossary |
| [Tool Comparison](https://egeoagents.com/compare/geo-tools-2026/) | How E-GEO compares with other GEO tools |
| [Usage Guide](USAGE.md) | Extended command examples |

---

## Contributing & Support

- **Bugs & feature requests:** [GitHub Issues](https://github.com/mverab/eGEOagents/issues)
- **Contributions:** See [CONTRIBUTING.md](CONTRIBUTING.md)
- **License:** [MIT](LICENSE)
