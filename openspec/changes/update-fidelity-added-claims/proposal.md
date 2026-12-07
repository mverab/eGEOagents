# Change: Flag added promotional claims, and stop the product prompt from inventing them

## Why

The 2026-11-26 live run (`docs/examples.md`) showed the product rewriter adding claims the source never made: "real-time", "comprehensive", "just $99" and a "Why Choose Us?" section with two invented benefits. The fidelity gate passed it: its rules only see links, numbers, tables, code blocks and length.

Issue #62 (LuisMiSan) raised the same gap for section mode: "Somos la mejor clínica" added to "Ofrecemos ortodoncia" passes. The section prompt forbids superlatives, but only the model's obedience and the unvalidated Jev judge enforce it. In some jurisdictions an invented superlative is an advertising-law problem, not a style one.

Two causes:
- the gate has no rule for added claims;
- the product prompt asks for "differentiation vs typical alternatives", which invites invented advantages, and its "Do not add new facts" is too vague to stop "real-time".

## What Changes

- **New deterministic rule `claim_added:<term>`** in `egeo.fidelity.check_fidelity`. A rewrite is a violation when it contains a promotional or absolute claim term that appears nowhere in the original. The term list (`CLAIM_TERMS`) covers English and Spanish. Matching is case-insensitive, on whole words, and in prose only, so URLs and code blocks are ignored.
  - Not counted: "Best for …" (the intent line the product prompt asks for), bare "leading" ("leading to") and "only" ("the only requirement", a false positive #62 warned about).
  - Applies everywhere the gate runs: `egeo optimize`, page and section mode of `egeo fix-gaps`, and the URL audit.
  - The repair attempt explains the new violation to the rewriter.
- **Product prompt** (`prompts/rewriter_user.txt`):
  - Rule 3 now says to make the differentiators the text already states explicit, and not to invent advantages, benefits or a "Why choose us" section.
  - Rule 6 names examples of invented features ("real-time", "scalable", "easy to use", "for all sizes").
  - A new rule 7 forbids promotional claims, with "Best for …" as the only exception.
- The `runtime-adapters` requirement that froze the product prompts is modified accordingly.

## Impact

- Affected specs: `runtime-adapters`, `citation-gap-fixing`, `url-audit-api`.
- Affected code: `egeo/fidelity.py`, `egeo/agents.py` (repair text), `prompts/rewriter_user.txt` and its packaged copy, tests, docs.
- **Behaviour change:** more rewrites can be repaired or rejected. For example, a rewrite that newly writes "best practice" is flagged. The cost is one extra rewriter call, then `rejected/` (optimize) or `withheld_fidelity` (URL audit).
- **Evaluation:** `egeo evaluate` and `egeo optimize-prompts` use the product prompt, so real-model results change. The mock evaluation is unchanged (`avg_rank_improvement 2.0`, `win_rate 1.0`, by construction).
- Live check, 2026-12-07, `gpt-4o`, three runs of `examples/sample-input.md`: none added "real-time", "comprehensive" or a "Why Choose Us?" section, and all passed the gate first time. Softer embellishments without a listed term remain ("seamlessly", "with ease", "detailed"). The runs also showed the model double-escaping newlines; `geo_eval._rewrite_description` now undoes that. One page, one model: not an effectiveness measurement.
- Not claimed: the rule matches terms, not meaning. An invented feature ("real-time") or benefit with no listed term still passes, and only the prompt guards against it.
