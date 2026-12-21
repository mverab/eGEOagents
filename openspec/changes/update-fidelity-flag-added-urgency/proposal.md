# Change: Flag invented urgency and scarcity in the fidelity rules

## Why

The `claim_added` rule (`update-fidelity-added-claims`, 2.5.0) catches superlatives such as "best", "#1" or "industry-leading", but not invented urgency. On 2026-12-21, `check_fidelity("Acme syncs 3 calendars.", "Acme syncs 3 calendars. Limited time offer!")` passed.

`update-align-agent-instructions-with-fidelity` (#116) removed "Add urgency where appropriate" from the Claude Code rewriter and the Analyzer's advice. But nothing checks the result: only the model's obedience keeps "Limited time offer", "while supplies last" or "por tiempo limitado" out of a rewrite. Earlier versions asked for exactly that; the legacy sample in `geo-output/optimized/` has a "Limited-Time Pricing" section.

An invented deadline or stock limit is a claim about the offer that the page never made. It misleads readers, and AI engines that cite the page repeat it. In the EU, falsely stating that a product is available only for a very limited time, to push an immediate decision, is on the list of commercial practices that are always unfair (Directive 2005/29/EC, Annex I).

## What Changes

- **`CLAIM_TERMS` gains urgency and scarcity phrases** that assert a time or stock limit. They are reported with the existing label format, `claim_added:<term>`, and follow the existing rule: case-insensitive whole words, in prose only (URLs and code blocks removed), and a violation only when the original has no match at all.
  - English: "limited time" / "limited-time", "limited offer / availability / stock / supply / spots / seats / places", "act now / fast / quickly / today", "hurry", "while supplies last" / "while stocks last" / "while it lasts", "last chance", "ends soon" / "ending soon", "today only" / "only today" / "tonight only", "selling fast" / "selling out", "don't miss out", "before it's too late".
  - Spanish: "por tiempo limitado", "oferta / plazas / unidades / disponibilidad / existencias limitadas", "últimas unidades / plazas", "última oportunidad", "solo hoy" / "solo por hoy", "date prisa" / "apresúrate", "no te lo pierdas", "hasta agotar existencias", "termina / acaba / finaliza pronto".
  - Not counted: bare "now", "today", "soon", "limited" or "offer", and calls to action such as "Start today" or "Get started now". They assert no limit, and flagging them would reject ordinary rewrites. "Only 3 left" is already caught as `number_added:3`.
- **Repair text** (`egeo/agents.py`): `claim_added:X` is explained as a promotional, absolute or urgency claim.
- **Docs:** the fidelity lists in `site/src/content/docs/docs/cli.md` and `site/src/content/docs/docs/url-audit.md` (which also lacked the 2.5.0 claim rule), the `egeo optimize` row in `README.md`, the page-mode rules in `USAGE.md`, the `--allow-lossy` help, `.claude/CLAUDE.md` and the `geo-rewriter` agent.
- **Unchanged:** the rewriter prompts in `prompts/` (no prompt freeze is lifted; `egeo evaluate` does not run the gate, so its results do not change), the rule's matching semantics, and all output fields.

## Impact

- Affected spec: `runtime-adapters` (Fidelity Rules Flag Added Claims). The rejection requirements in `citation-gap-fixing` and `url-audit-api` already cover every `claim_added` term, so they apply unchanged.
- Affected code: `egeo/fidelity.py`, `egeo/agents.py` (repair text), `egeo/cli.py` (help text), tests, docs.
- **Behaviour change:** a rewrite that adds one of these phrases gets the repair attempt (`egeo optimize`, page-mode `fix-gaps`), is rejected (`sections` mode, `rejected_fidelity_rules`) or is withheld (URL audit, `withheld_fidelity`). A page that already states a real deadline may keep it.
- Known limit, as for every claim term: terms only, never meaning. "Spots are filling up" or "prices go up next week" is not caught.
