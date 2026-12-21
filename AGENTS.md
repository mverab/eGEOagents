<!-- OPENSPEC:START -->
# OpenSpec Instructions

These instructions are for AI assistants working in this project.

Always open `@/openspec/AGENTS.md` when the request:
- Mentions planning or proposals (words like proposal, spec, change, plan)
- Introduces new capabilities, breaking changes, architecture shifts, or big performance/security work
- Sounds ambiguous and you need the authoritative spec before coding

Use `@/openspec/AGENTS.md` to learn:
- How to create and apply change proposals
- Spec format and conventions
- Project structure and guidelines

Keep this managed block so 'openspec update' can refresh the instructions.

<!-- OPENSPEC:END -->

# AGENTS.md

## Project: E-GEO (Generative Engine Optimization)

A zero-effort system to optimize website content for AI-powered search engines (ChatGPT, Perplexity, Claude, Gemini).

## Quick Start

```bash
/geo https://yoursite.com/page
```

That's it. The system handles everything automatically.

## Available Commands

| Command | Description |
|---------|-------------|
| `/geo <url>` | Full optimization pipeline |
| `/geo:audit <url>` | Analysis only |
| `/geo:optimize <file>` | Optimize local file |
| `/geo:batch <folder>` | Process multiple files |
| `/geo:report` | Generate summary report |
| `/geo:compete <query>` | Competitive analysis |

## Code Style

- Markdown for all content files
- JSON-LD for schema markup
- YAML frontmatter for metadata

## MCP Requirements

For **fully validated** results (ground truth competitors + rendered DOM), use these MCP servers. If they're missing, the system should still run but must mark outputs as **Low Confidence**.

| Server | Purpose | Criticality |
|--------|---------|-------------|
| `brave-search` | Market validation (competitor analysis) | 🔴 HIGH |
| `chrome-devtools` | Technical validation (DOM/rendering) | 🔴 HIGH |

Use the `validation-doctor` skill to check or install these dependencies.

## Agent Instructions

### When Optimizing Content

1. **VALIDATE ALWAYS:** Use `brave-search` for competitor ground truth and `chrome-devtools` for rendered DOM when available.
   - If missing, validate with available tools (e.g., `fetch`/raw HTML) and clearly label outputs as **Low Confidence**.
   - Do not claim competitor rankings without Brave data.
2. Always analyze before rewriting
3. Preserve brand voice and factual accuracy; run the fidelity check on every rewrite (see `.claude/commands/geo.md`)
4. Apply the 10 GEO universal features
5. Generate schema markup for all pages
6. Provide before/after comparison

### The 10 GEO Features

Every optimization should incorporate these, within the fidelity rules: keep every link, number, table row and code block, keep at least 80% of the length, and add no claim the original never made (`egeo.fidelity`).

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

### Output Files

Generate these in `geo-output/`:

```
geo-output/
├── report.md           # Executive summary
├── analysis.json       # Raw analysis data
├── optimized/          # Rewritten content files
│   └── [filename].md
├── schema/             # JSON-LD markup
│   └── [filename].json
└── checklist.md        # Implementation steps
```

### Quality Standards

- Every output must be immediately usable
- Include per-feature scores (0-10); never an aggregate score, ranking percentage or point estimate
- Provide copy-paste ready content
- List missing evidence separately; never insert placeholders into optimized content

## Security

- Never fabricate statistics or testimonials
- Preserve all factual claims from original content
- Flag uncertain information for human review

## Testing

To verify the system works:

```bash
# Test with a sample URL
/geo:audit https://example.com

# Test with local content
echo "# My Product\nA great product." > test.md
/geo:optimize test.md
```
