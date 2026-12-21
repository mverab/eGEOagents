## 1. Analyzer advice
- [x] 1.1 Rewrite `_RECOMMENDATIONS` for `ranking_emphasis`, `competitive_diff`, `narrative`, `authority` and `urgency` in `egeo/agents.py`; keep ids, scores and fields.
- [x] 1.2 Leave `urgency` out of `priority_actions`; keep its gap below 5.

## 2. Claude Code workflow
- [x] 2.1 `geo-rewriter`: fidelity rules, no claim terms, no invented features or urgency, missing evidence listed outside the content, no score estimate.
- [x] 2.2 `geo-analyzer`: feature table, no `total_score`, no urgency in the example priorities.
- [x] 2.3 `content-scoring` skill and `geo-optimizer` output style: no overall score, no ranking percentage, no point estimates.
- [x] 2.4 `/geo` and `/geo:optimize`: fidelity check with `egeo.fidelity.check_fidelity`, one repair attempt, `rejected/` on failure, "not checked" without `egeo`.
- [x] 2.5 `/geo:audit`, `/geo:report`, `/geo:batch`: no aggregate score; simulated rank labeled low confidence.
- [x] 2.6 `.claude/CLAUDE.md` feature list and output standards.

## 3. Docs
- [x] 3.1 `AGENTS.md`, `openspec/project.md`, `README.md`, `docs/how-it-works.md`, site how-it-works and geo-features pages.

## 4. Tests and validation
- [x] 4.1 Tests: Analyzer advice has no claim term and no invented urgency; `urgency` never in `priority_actions`; `.claude/` instructions do not ask for superlatives, urgency or an aggregate score.
- [x] 4.2 Full suite; `openspec validate update-align-agent-instructions-with-fidelity --strict`.
