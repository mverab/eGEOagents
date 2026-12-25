> **Archived as superseded (2026-12-24), not as implemented.** On 2026-12-24 the owner decided to
> stop gating the product on adoption evidence and to build the hosted app now
> (`add-hosted-app`). Done before that, and kept: the baseline (tasks 1.1–1.8,
> `docs/baseline-evidence-loop-2026-09-11.md`, #36, #37). Not pursued: the pilot and its gates
> (2.x), and the conditional planning and post-release gates (3.x, 4.x). Several of its
> measurement requirements now live in the hosted app instead: missing answers kept apart from
> "not cited", rates shown with their sample size and interval, and before/after comparisons
> labelled observational. The draft pilot packet stays in `docs/pilot/` for reference. The
> checklist in `tasks.md` is left as it was. Archived with `--skip-specs`: the
> `evidence-loop-validation` planning spec is not added to `openspec/specs/`.

# Change: Validate the Evidence Loop roadmap before expanding the product

## Why

E-GEO needs a verified installation baseline and evidence of repeat external use before selecting its next release. Repository traffic and AI mentions do not demonstrate adoption or causal improvements. This proposal defines a staged decision process, not permission to build a new platform.

## What Changes

- Establish a reproducible baseline across the published wheel, source, documentation and first-use workflow.
- Validate usefulness with external projects and distribute the existing case study only after explicit owner approval.
- Define a conditional Evidence Loop release: configure queries, measure, propose an intervention, approve, remeasure and compare evidence.
- Separate missing observations from valid absence and branded discovery from generic discovery.
- Require a written owner decision before implementation scope, release version or hosted expansion is selected.

## Impact

- New planning capability: `evidence-loop-validation`.
- Reuse `egeo/workspace.py`, `egeo/loop.py`, `egeo/decide.py`, collectors and existing project configuration. No competing workspace, ledger or scheduler.
- Related proposals: `add-geo-loop`, `add-portable-project-config`, `add-loop-decision-layer`. Their implementation must be audited before adding duplicate functionality.
- This change contains documentation only. No runtime code, dependencies, cron changes, telemetry, publishing or deployment.

## Deferred scientific review (owner decision, 2026-09-11)

A directed literature review identified domain/engine-dependent heuristic effects, retrieval-versus-generation trade-offs, LLM judge bias and the need to distinguish citation support from visibility. The current numeric `factual` signal and positive mock outcomes must not be mistaken for verified factual accuracy or external effectiveness.

The owner chose to preserve that research for a later iteration and proceed with this scaffold **without changing current principles or heuristics now**. A new scientific phase is not a prerequisite to merging this planning proposal. Existing baseline, validation and explicit approval gates remain unchanged; this decision does not authorize merge or implementation.

Revisit the research when scoping a later release or upon explicit owner request. At that point, map evidence to the then-current code, propose bounded changes and tests, and obtain approval before changing heuristics. Do not silently convert deferred research recommendations into active requirements.

## Approval boundaries

Approval of this scaffold does not approve a feature implementation, public case-study distribution, recruitment messages, merges, package release or paid services. Owner approval must reference the concrete scope or artifact; silence is never approval.

## Evidence corrections

- Inspection of the published egeo 2.0.0 wheel found loop/workspace code and decide references. Do not claim those capabilities are absent from PyPI; verify functional completeness in isolation.
- Empty responses in the September 7 snapshot make that run invalid for visibility conclusions. Root cause remains unverified.
- Stars, clones and ChatGPT referrals are interest signals, not active users or proof of organic citations.
- No release number or launch date is committed by this proposal.
