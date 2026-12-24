# How E-GEO Works

> A technical deep dive into the 4-agent GEO optimization system.

---

## Architecture Overview

```
User Input (URL or file)
    ↓
┌─────────────────────────────────────────┐
│         E-GEO Pipeline                  │
│  ┌─────────┐  ┌────────┐  ┌─────────┐ │
│  │Analyzer │→ │ Ranker │→ │Rewriter │ │
│  └─────────┘  └────────┘  └────┬────┘ │
│                                 ↓      │
│                           ┌──────────┐ │
│                           │ Indexer  │ │
│                           └──────────┘ │
└─────────────────────────────────────────┘
    ↓
geo-output/ (report, optimized content, schema)
```

E-GEO is orchestrated by Claude Code and uses a multi-agent architecture. Each agent receives fresh context for optimal results.

---

## The 4 Agents

### 1. geo-analyzer

**Purpose:** Extract content and score GEO signals.

**What it does:**
- Fetches content from the target URL (via MCP fetch or web-reader)
- Scores the content against the 10 universal GEO features
- Identifies gaps and opportunities
- Generates `analysis.json` with structured data

**Output:**
```json
{
  "url": "https://example.com",
  "geo_score": 67,
  "features": {
    "ranking_emphasis": 5,
    "user_intent": 9,
    "competitive_diff": 4,
    ...
  },
  "gaps": ["missing social proof", "weak competitive positioning"]
}
```

### 2. geo-ranker

**Purpose:** Simulate AI-engine ranking.

**What it does:**
- Analyzes the content as an AI search engine would
- Predicts ranking position against competitors
- Identifies why competitors rank higher
- Provides confidence scores for predictions

**Key insight:** The E-GEO paper (arXiv:2511.20867) uses LLM re-rankers the same way, as stand-ins for real engines, so a simulated rank is low confidence.

### 3. geo-rewriter

**Purpose:** Optimize content while preserving brand voice.

**What it does:**
- Rewrites content applying the 10 GEO features
- Maintains factual accuracy (no fabricated stats)
- Preserves the original brand tone and voice
- Generates copy-paste ready markdown

**The 10 GEO Features applied:**

| # | Feature | What It Means |
|---|---------|---------------|
| 1 | **Ranking Emphasis** | Say who the page is best for; no unbacked superlatives |
| 2 | **User Intent Alignment** | Directly address search intent |
| 3 | **Competitive Differentiation** | Make stated differences explicit; invent none |
| 4 | **Social Proof** | Reviews, testimonials, stats |
| 5 | **Compelling Narrative** | Clear flow from features to benefits |
| 6 | **Authoritativeness** | Verifiable specifics: credentials, sources, dates |
| 7 | **Unique Selling Points** | Clear differentiators |
| 8 | **Urgency Signals** | Only real dates already on the page; never invented |
| 9 | **Scannable Format** | Headings, bullets, structure |
| 10 | **Factual Accuracy** | Never fabricate data |

### 4. geo-indexer

**Purpose:** Generate schema markup and technical assets.

**What it does:**
- Creates JSON-LD schema markup for the content
- Generates meta tags and structured data
- Produces implementation checklists
- Validates schema against Schema.org standards

**Schema types generated:**
- `SoftwareApplication` — for product pages
- `Organization` — for company pages
- `Article` — for blog posts
- `Product` — for product descriptions
- `FAQPage` — for FAQ sections

---

## The Research Behind E-GEO

E-GEO is based on *"E-GEO: A Testbed for Generative Engine Optimization in E-Commerce"* by Bagga, Farias, Korkotashvili, Peng and Wu (NeurIPS 2026; arXiv:2511.20867).

### Key Findings

- **Heuristics are unreliable:** of 15 hand-written GEO prompts, only four matched or modestly beat a one-line prompt across five LLM re-rankers
- **Optimization wins:** a prompt meta-optimizer beat all 15 by a substantial margin and transferred to engines held out of training
- **Optimized prompts converge** on one playbook: ranking objective, user intent, keywords, scannable structure, factuality
- **Not manipulation:** under a simple in-prompt defense, GEO gains reflect genuine content improvement

### Methodology

The paper rewrites Amazon listings for 13,746 shopping queries and measures each listing's rank change under five LLM re-rankers (GPT-5, Claude Sonnet 4.5, Gemini 3 Flash Preview, DeepSeek V3.2 and Llama 4 Maverick), used as stand-ins for shopping assistants. The analyzer's 10 features are the ones the paper's first version (v1, November 2025, one GPT-4o re-ranker) found in its optimized prompts; in that version the *competitive* prompt was the best heuristic (+0.71 positions).

---

## Validation Layer

E-GEO includes a validation layer using MCP servers:

| MCP Server | Purpose | Criticality |
|------------|---------|-------------|
| **Brave Search** | Competitor analysis, SERP data, ground truth | 🔴 High |
| **Chrome DevTools** | DOM validation, performance metrics | 🔴 High |
| **fetch** | Simple text scraping (fallback) | 🟡 Medium |

When MCP servers are unavailable, outputs are marked as **"Low Confidence"**.

---

## Skills (Auto-Triggered)

E-GEO includes 4 auto-triggered skills that activate based on context:

| Skill | Trigger | Purpose |
|-------|---------|---------|
| **competitive-analysis** | User asks about competitors | Analyze competitive landscape |
| **content-scoring** | User asks to score content | Evaluate against GEO criteria |
| **schema-generator** | User needs structured data | Generate JSON-LD markup |
| **validation-doctor** | MCP setup issues | Verify dependencies and configuration |

---

## Output Structure

Every `/geo` run produces:

```
geo-output/
├── report.md              # Executive summary with scores and recommendations
├── analysis.json          # Structured analysis data
├── optimized/
│   └── [page-name].md     # GEO-optimized content (copy-paste ready)
├── schema/
│   ├── [page-name].json   # JSON-LD schema markup
│   └── IMPLEMENTATION.md  # Schema setup guide
└── checklist.md           # Priority action items
```

---

## Repository Layout

```
.claude/
├── CLAUDE.md                    # System knowledge base
├── output-styles/
│   └── geo-optimizer.md         # Formatting mode
├── agents/
│   ├── geo-analyzer.md          # Content analysis
│   ├── geo-rewriter.md          # Content optimization
│   ├── geo-ranker.md            # Ranking simulation
│   └── geo-indexer.md           # Schema generation
├── skills/
│   ├── competitive-analysis/    # Auto-triggered competitor analysis
│   ├── content-scoring/         # Auto-triggered scoring
│   ├── schema-generator/        # Auto-triggered schema
│   ├── validation-doctor/       # Dependency and setup checks
│   └── geo-loop/                # Loop-mode run contract
└── commands/
    ├── geo.md                   # Main command
    ├── geo-audit.md
    ├── geo-optimize.md
    ├── geo-batch.md
    ├── geo-report.md
    ├── geo-compete.md
    └── geo-loop.md

egeo/                            # Standalone CLI package
├── cli.py                       # `egeo` entrypoint
├── pipeline.py                  # Full optimize pipeline
├── fidelity.py                  # Deterministic fidelity gate
├── gaps.py                      # `egeo fix-gaps`
├── url_audit.py                 # Public URL audit core
├── loop.py                      # `egeo loop run|collect|doctor|decide|mark`
├── workspace.py                 # $EGEO_HOME resolution + bootstrap
└── substrate_lint.py            # SUBSTRATE.md enforcement

collectors/                      # Deterministic, LLM-free senses
├── README.md                    # The collector contract
├── serp.py                      # Search result snapshots
├── ai_overview.py               # Google AI Overview citation snapshots
├── page.py                      # Page snapshots
└── fixtures/                    # Offline test data

SUBSTRATE.md                     # Workspace/artifact contract
```

---

## See Also

- [Getting Started](getting-started.md) — Step-by-step tutorial
- [FAQ](faq.md) — Common questions
- [Skills.sh Playbook](skills-sh-playbook.md) — Distribution and metadata
- [USAGE.md](../USAGE.md) — Command reference
- [E-GEO Paper](https://arxiv.org/abs/2511.20867) — Research methodology

---

*Built for the AI-first web. 🤖 AI-assisted development — see [CONTRIBUTING.md](../CONTRIBUTING.md#ai-transparency) for details.*
