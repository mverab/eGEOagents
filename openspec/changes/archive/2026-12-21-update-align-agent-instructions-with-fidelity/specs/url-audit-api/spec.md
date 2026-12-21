## ADDED Requirements

### Requirement: Feature Recommendations Follow The Fidelity Rules

A feature `recommendation` SHALL NOT ask the visitor to add a claim term the fidelity rules flag as `claim_added`, an advantage the page does not state, or urgency the page does not already show. The `ranking_emphasis` recommendation SHALL ask who the page is best for. The `urgency` recommendation SHALL ask only for real dates already on the page.

#### Scenario: Recommendations do not ask for claims or invented urgency

- **WHEN** a page scores below 5 on every feature
- **THEN** every `recommendation` is free of the fidelity rules' claim terms
- **AND** the `urgency` recommendation tells the visitor not to invent scarcity
