## MODIFIED Requirements

### Requirement: Fidelity Rules Flag Added Claims

The deterministic fidelity rules SHALL report `claim_added:<term>` when the rewrite contains a promotional or absolute claim term from `CLAIM_TERMS` that appears nowhere in the original. `CLAIM_TERMS` SHALL include urgency and scarcity phrases that assert a time or stock limit. Matching SHALL be case-insensitive, on whole words, and SHALL ignore URLs and fenced code blocks. "Best for ..." SHALL NOT count as a claim.

#### Scenario: Invented superlative on a product page

- **WHEN** a page rewrite adds "comprehensive" to a description that never used it
- **THEN** the violation `claim_added:comprehensive` is reported and the repair attempt runs

#### Scenario: Intent line

- **WHEN** a product rewrite starts with "Best for small teams"
- **THEN** no `claim_added` violation is reported for it

#### Scenario: Claim already in the original

- **WHEN** the original already says "best" and the rewrite repeats it
- **THEN** no `claim_added` violation is reported

#### Scenario: Invented deadline

- **WHEN** a rewrite adds "Limited time offer!" to a description that states no time limit
- **THEN** the violation `claim_added:limited time` is reported

#### Scenario: Real deadline already on the page

- **WHEN** the original says "The offer ends soon" and the rewrite keeps "ends soon"
- **THEN** no `claim_added` violation is reported

#### Scenario: Call to action is not urgency

- **WHEN** a rewrite adds "Start today" or "Get started now"
- **THEN** no `claim_added` violation is reported
