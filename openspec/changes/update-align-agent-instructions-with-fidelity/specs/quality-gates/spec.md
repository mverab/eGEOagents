## ADDED Requirements

### Requirement: Agent Instructions Follow The Fidelity Rules

The Claude Code instruction files under `.claude/` SHALL NOT instruct adding superlatives or other claim terms, urgency or scarcity signals, or invented features. A test in the default suite SHALL enforce this.

#### Scenario: An instruction asks for urgency again

- **WHEN** a file under `.claude/` contains an instruction such as "Add urgency where appropriate" or "Frame content as the best/top choice"
- **THEN** the default test suite fails and names the file

### Requirement: Agent Instructions Show No Aggregate Score

The Claude Code instruction files under `.claude/` SHALL NOT present an aggregate score out of 100, a ranking-potential percentage or point estimates. A test in the default suite SHALL enforce this.

#### Scenario: An instruction shows an aggregate score

- **WHEN** a file under `.claude/` shows a template line such as "OVERALL SCORE: XX/100" or "Ranking Potential: 80%"
- **THEN** the default test suite fails and names the file

### Requirement: Claude Code Rewrites Run The Fidelity Check

The `/geo` and `/geo:optimize` commands SHALL run `egeo.fidelity.check_fidelity` on the rewrite when `egeo` is installed, allow one repair attempt, and save a rewrite that still fails to `geo-output/rejected/`. Without `egeo`, the report SHALL say "Fidelity: not checked".

#### Scenario: Rewrite commands describe the fidelity check

- **WHEN** the `/geo` or `/geo:optimize` command file is read
- **THEN** it calls `egeo.fidelity.check_fidelity` and describes the `rejected/` and "Fidelity: not checked" outcomes
