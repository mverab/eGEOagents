## ADDED Requirements

### Requirement: Section Rewrites Must Not Add Promotional Claims

In `sections` mode a rewritten section SHALL be rejected with status `rejected_fidelity_rules` when the deterministic rules report `claim_added:<term>`, before the Jev fidelity judge is asked.

#### Scenario: Superlative added to a section

- **WHEN** a section "Ofrecemos ortodoncia en Madrid." is rewritten as "Somos la mejor clínica de ortodoncia de Madrid."
- **THEN** the page status is `rejected_fidelity_rules`
- **AND** the violation `claim_added:mejor` is reported
