# Change: Align the Claude Code workflow and the Analyzer's advice with the fidelity rules

## Why

Since 2.5.0 the CLI holds every rewrite to deterministic fidelity rules (`egeo.fidelity`): no link, number, table row or code block lost or added, at least 80% of the original length, and no promotional claim the original never made (`claim_added`, from `update-fidelity-added-claims`). The same release removed the aggregate GEO score, because a sum of keyword counts read as a ranking score (`update-optimize-remove-aggregate-score`).

The other half of the product still asks for what the CLI rejects:

- `.claude/agents/geo-rewriter.md` tells the rewriter to "Add ranking emphasis ("leading", "trusted by", "top-rated")", to "Add urgency where appropriate" and to position the page "as the best choice". It also inserts `[ADD: customer count]` placeholders into the content and reports "GEO Score: 53 → 78".
- `.claude/CLAUDE.md`, `AGENTS.md` and `openspec/project.md` define feature 1 as "Frame content as the best/top choice" and feature 8 as "Urgency Signals".
- The `content-scoring` skill, the `geo-optimizer` output style and the `/geo:audit` and `/geo:report` commands print "OVERALL SCORE: XX/100", "Ranking Potential 80%" and "+15 points" estimates, and list "Add urgency signals" as a top priority.
- The offline Analyzer (`egeo.agents`), which the URL audit and `egeo optimize` share, recommends "Frame the content as a top/leading choice" and "Add a genuine urgency or scarcity signal" for every page that scores low. Most pages score 0 on urgency, so "add urgency" is usually one of the three priority actions in `report.md`.

A rewrite that follows the Claude Code instructions fails the CLI's gate. The audit tells visitors to add what the gate would reject.

## What Changes

- **Analyzer advice (`egeo/agents.py`).** The 10 feature ids, the scores and every output field stay the same. The remediation copy changes:
  - `ranking_emphasis`: say plainly who the page is best for ("Best for …"); no superlative the page cannot back.
  - `competitive_diff`: make explicit the differences the page already states; no invented advantages (same wording as rule 3 of the product prompt since 2.5.0).
  - `narrative`, `authority`: clear and specific instead of "persuasive" and "confident".
  - `urgency`: mention only a deadline, end date, version or update date that is real and already on the page; never invent scarcity.
  - `urgency` is no longer picked as one of the three `priority_actions`. It still has a score and, below 5, a gap with the new copy, as the URL audit spec requires.
- **Claude Code workflow (`.claude/`).** The rewriter agent, analyzer agent, `content-scoring` skill, `geo-optimizer` output style, `/geo`, `/geo:optimize`, `/geo:audit`, `/geo:report`, `/geo:batch` and `.claude/CLAUDE.md` follow the CLI's rules:
  - the rewriter keeps every link, number, table row and code block, adds no claim term, invents no feature or urgency, and lists missing evidence outside the content instead of inserting placeholders;
  - `/geo` and `/geo:optimize` run the deterministic gate (`egeo.fidelity.check_fidelity`) on the rewrite when `egeo` is installed, give one repair attempt, and save a rewrite that still fails to `geo-output/rejected/`; without `egeo` the report says "Fidelity: not checked";
  - no aggregate score out of 100, no "ranking potential" percentage and no "+N points" estimates; a simulated rank is labeled low confidence.
- **Docs.** `AGENTS.md`, `openspec/project.md`, `README.md`, `docs/how-it-works.md` and the site's how-it-works and geo-features pages describe features 1 and 8 the same way.
- **Regression test.** A test fails if an instruction file under `.claude/`, or the Analyzer's advice, asks for superlatives, urgency or an aggregate score again.

## Impact

- Affected specs: `url-audit-api` (GEO Feature Breakdown), `quality-gates` (new requirement for agent instructions).
- Affected code: `egeo/agents.py` (copy and priority selection only), `tests/`.
- Affected instructions and docs: `.claude/**`, `AGENTS.md`, `openspec/project.md`, `README.md`, `docs/how-it-works.md`, `site/src/content/docs/docs/how-it-works.md`, `site/src/content/docs/concepts/geo-features.md`.
- **Behaviour change:** the URL audit's `recommendation` strings and the `gaps` / `priority_actions` text in `analysis.json` and `report.md` change. No field, id or score changes, so the audit API stays compatible. The rewriter prompts in `prompts/` are unchanged; `egeo evaluate` results do not change.
- Not changed: recorded runs (`docs/examples.md`), launch materials and release notes, which document past behaviour; the research summary of the paper (`site/src/content/docs/research.md`).
