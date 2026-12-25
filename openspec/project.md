# Project Context

## Purpose

E-GEO is an open-source (MIT) Generative Engine Optimization (GEO) / Answer Engine Optimization (AEO) toolkit. It helps a site get cited by AI answer engines (Google AI Overviews, Perplexity, ChatGPT search, Gemini, Claude) without inventing anything.

**Core loop:** measure citations → find the queries a page loses → rewrite the page without changing its facts → measure again.

**Core promise:** a rewrite may change wording, order and emphasis, never facts. Every rewrite is held to deterministic fidelity rules (`egeo.fidelity`): no link, number, table row or code block lost or added, at least 80% of the original length, and no promotional or absolute claim the original never made. A rewrite that fails them is rejected, not published.

**Target users:**
- Technical teams that can edit their own site content: docs-heavy open-source projects, SaaS marketing sites, content sites
- Developers who use Claude Code or another agent runtime
- Agencies that need evidence for their GEO work

**Evidence rules:** stars, clones and referrals are interest signals, not adoption. A simulated ranking is low confidence. Observed citations come from the loop-mode collectors and the hosted app's engine runs; a missing answer is never counted as "not cited", and rates carry their sample size and interval. On 2026-12-24 the owner chose to build the hosted app without waiting on adoption gates (`add-hosted-app`); the earlier gates are archived in `openspec/changes/archive/2026-12-25-validate-evidence-loop-roadmap`.

## Product Surfaces

| Surface | What it is | Where |
|---|---|---|
| `egeo` CLI (PyPI) | `optimize`, `fix-gaps`, `evaluate`, `optimize-prompts`, `runtimes`, and loop mode (`egeo loop doctor|collect|decide|mark|run`) | `egeo/`, `geo_eval.py`, `llm_client.py` |
| Loop mode | Collectors (SERP, page, Google AI Overview), an append-only outcome ledger, one proposed action per run; state in `$EGEO_HOME`, never in the repo | `egeo/loop.py`, `egeo/decide.py`, `egeo/workspace.py`, `collectors/` |
| Claude Code workflow | `/geo` commands, `geo-*` agents, skills, `geo-optimizer` output style; follows the same fidelity rules as the CLI | `.claude/` |
| Agent skills | Published on skills.sh (`npx skills add https://github.com/mverab/eGEOagents`) | `.claude/skills/` |
| Public URL audit | Free audit form on egeoagents.com backed by `api.egeoagents.com` | `egeo/url_audit.py`, `egeo/audit_service.py`, `deploy/audit-service/`, `docs/audit-service.md` |
| Docs site | egeoagents.com (Astro Starlight), case study, guides, `llms.txt` | `site/` |
| Hosted app (open source) | app.egeoagents.com: weekly citation tracking on four engines, dashboard, alerts, fixes through the fidelity gate, page audits, REST API and MCP; one paid plan via Stripe, billing off when self-hosted | `cloud/`, `deploy/cloud/`, `openspec/changes/add-hosted-app` |

## Tech Stack

- **Python** ≥ 3.9; the CLI and the audit logic use the standard library plus `pyyaml` and `jsonschema`
- **Optional:** `fastapi` + `uvicorn` for the audit service (`egeo[audit-service]`)
- **LLM access:** any OpenAI-compatible API (`OPENAI_BASE_URL`, `OPENAI_API_KEY`, model variables); `GEO_EVAL_MOCK=1` runs offline
- **Collectors:** Brave Search (default SERP engine), optional third-party engines, page fetch, Google AI Overview via a configured provider
- **Packaging:** runtime resources ship inside the wheel under `egeo/resources/`; one patch release per merged package change (`scripts/release.py`, `.github/workflows/publish-pypi.yml`)
- **Site:** Astro + Starlight in `site/`
- **Claude Code:** Markdown agents, commands, skills and output styles; MCP servers (Brave Search, Chrome DevTools) are consumed as a client for validation. E-GEO is not an MCP server.

## Project Conventions

### Code Style

- Python: standard library first; new dependencies need a reason
- Markdown for content files, YAML frontmatter for metadata, JSON-LD for schema markup
- kebab-case for file names
- Clear hierarchy with H1 > H2 > H3 structure
- Placeholders in docs and templates marked as `[FILL: description]`; never inside optimized content

### Architecture Patterns

- **Deterministic gates around LLM calls:** fidelity rules, mock mode, offline fixtures
- **Runtime adapters:** the same pipeline runs from the CLI or an agent runtime (`egeo runtimes`)
- **Loop mode is opt-in and additive:** one bounded unit of work per run; one-shot commands never need a workspace
- **Subagents over monolith** in the Claude Code workflow: analyzer, ranker, rewriter, indexer

### Testing Strategy

- `python -m pytest tests/ -q` runs the full suite offline; CI runs it on every PR
- `scripts/validate_skills.py` and `scripts/validate_jsonld.py` in CI
- Live calls (providers, models) are run by the contributor and pasted sanitized in the PR; see `CONTRIBUTING.md` (Test Evidence, Third-Party Provider Integrations)
- Mock evaluation results are positive by construction and never count as effectiveness evidence

### Git Workflow

- `main` is released: each merged change with a package change and a changelog entry publishes a patch
- Feature branches and PRs; conventional commits
- OpenSpec change proposals before behaviour or spec changes; archive after merge

## Domain Context

### The 10 GEO Features

The offline Analyzer (`egeo.agents.GEO_FEATURES`) scores these as keyword heuristics, 0–10 each, never summed into a total. Advice for each stays within the fidelity rules:

1. **Ranking Emphasis** - Say who the page is best for; no unbacked superlatives
2. **User Intent Alignment** - Address what users seek
3. **Competitive Differentiation** - Stated differences, made explicit; none invented
4. **Social Proof** - Real reviews, testimonials, stats
5. **Compelling Narrative** - Clear flow from features to benefits
6. **Authoritativeness** - Verifiable specifics: credentials, sources, dates
7. **Unique Selling Points** - Clear differentiators
8. **Urgency Signals** - Only real dates already on the page; never invented
9. **Scannable Format** - Bullets, headings, structure
10. **Factual Accuracy** - No fabrications

### Agent Roles (Claude Code)

| Agent | Role |
|-------|------|
| **geo-analyzer** | Extracts content, scores GEO signals, identifies gaps |
| **geo-ranker** | Simulates AI-engine ranking (low confidence without collector data) |
| **geo-rewriter** | Rewrites within the fidelity rules while preserving brand voice |
| **geo-indexer** | Generates schema markup and technical assets |

### Output Structure (one-shot)

```
geo-output/
├── report.md           # Summary: signals per feature, fidelity result, simulated rank
├── analysis.json       # Raw analysis data
├── optimized/          # Rewrites that passed the fidelity rules
├── rejected/           # Rewrites that failed them
├── schema/             # JSON-LD markup
└── checklist.md        # Implementation steps
```

## Important Constraints

- **Never fabricate** statistics, testimonials, features or urgency; never add a claim the original did not make
- **No aggregate score** and no ranking-potential percentages: per-feature heuristics only
- **Label confidence:** simulated rankings and outputs without validation data are Low Confidence
- **Loop state stays outside the repo** (`$EGEO_HOME`)
- **Privacy:** the public audit stores no raw IPs, emails or cookies
- **Owner gates:** releases of new capability, public case-study posts, recruitment and paid services need explicit owner approval

## External Dependencies

| Dependency | Purpose | Needed for |
|------------|---------|------------|
| OpenAI-compatible LLM API | Ranker and rewriter calls | Real runs (mock mode needs none) |
| Brave Search API | SERP collector, Claude Code validation | Loop mode `collect serp`; `/geo` ground truth |
| AI Overview provider | Google AI Overview citations | Optional `collect ai_overview` |
| `brave-search` / `chrome-devtools` MCP | Validation in the Claude Code workflow | `/geo*` commands; without them, outputs are Low Confidence |

Use `egeo loop doctor` and the `validation-doctor` skill to check what is configured.
