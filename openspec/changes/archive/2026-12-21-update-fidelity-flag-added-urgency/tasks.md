## 1. Rule
- [x] 1.1 Add the English and Spanish urgency and scarcity phrases to `CLAIM_TERMS` in `egeo/fidelity.py`; update the module docstring.
- [x] 1.2 Explain urgency in the `claim_added` line of the repair text (`egeo/agents.py`).

## 2. Docs
- [x] 2.1 `site/src/content/docs/docs/cli.md` and `site/src/content/docs/docs/url-audit.md` fidelity lists; `README.md` `egeo optimize` row; `USAGE.md` page-mode rules; `--allow-lossy` help.
- [x] 2.2 `.claude/CLAUDE.md` fidelity rules and the `geo-rewriter` agent.

## 3. Tests and validation
- [x] 3.1 Tests: each new phrase is flagged when added; kept when already in the original; CTAs and bare "now" / "today" / "limited" pass; phrases in URLs and code blocks are ignored; section mode and the URL audit reject or withhold a rewrite that adds urgency.
- [x] 3.2 Full suite; `openspec validate update-fidelity-flag-added-urgency --strict`.
