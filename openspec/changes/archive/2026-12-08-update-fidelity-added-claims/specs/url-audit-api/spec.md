## ADDED Requirements

### Requirement: Audit Rewrites Must Not Add Promotional Claims

The audit rewrite SHALL be withheld when `check_fidelity` reports `claim_added:<term>`, like any other fidelity violation.

#### Scenario: Rewrite adds "industry-leading"

- **WHEN** the rewritten section contains "industry-leading" and the original section does not
- **THEN** `rewrite.status` is `withheld_fidelity`
- **AND** `rewrite.violations` contains `claim_added:leading`
