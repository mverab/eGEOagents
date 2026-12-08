## 1. Implementation
- [x] 1.1 `egeo/fidelity.py`: `CLAIM_TERMS`, `Invariants.claims`, `claim_added:<term>` after `number_added`.
- [x] 1.2 `egeo/agents.py`: the repair instruction explains `claim_added`.
- [x] 1.3 `prompts/rewriter_user.txt` and `egeo/resources/prompts/rewriter_user.txt`: rules 3, 6 and 7.

## 2. Tests
- [x] 2.1 `tests/test_fidelity.py`: added claims caught (the #62 example, the live-run terms, Spanish); no violation for "Best for", an existing claim, "leading to", "the only", "best-effort", code blocks and URLs.
- [x] 2.2 `tests/test_pipeline.py`: the repair text names `claim_added`; the product prompt forbids invented claims.

## 3. Docs and verification
- [x] 3.1 `site/src/content/docs/docs/cli.md`, `CHANGELOG.md`.
- [x] 3.2 Full suite, mock `egeo optimize` and `egeo evaluate`, `openspec validate update-fidelity-added-claims --strict`.
- [x] 3.3 Live run of `examples/sample-input.md` with `gpt-4o` (2026-12-07, three runs): no invented claims, gate passed first time; found and fixed double-escaped newlines.
