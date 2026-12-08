## MODIFIED Requirements

### Requirement: Rewriter Prompt Matches The Content Type

`egeo optimize` SHALL accept `--content-type auto|product|article`. With `auto`, a body of at least 150 words or at least 3 headings SHALL be treated as `article`, otherwise as `product`. `article` SHALL use the `rewriter_article_*` prompts, which do not ask for a "Best for" line or superlatives. The `product` prompts SHALL ask for a "Best for" line and SHALL forbid invented features, benefits and promotional claims. The chosen content type SHALL be reported.

#### Scenario: Long guide

- **WHEN** a 600-word guide is optimized with the default `--content-type auto`
- **THEN** the article prompts are used
- **AND** the report states `content_type: article`

#### Scenario: Short product description

- **WHEN** a 28-word product page is optimized with the default
- **THEN** the product prompts are used

#### Scenario: Product prompt rules

- **WHEN** the product user prompt is read
- **THEN** it asks for a "Best for ..." line
- **AND** it forbids invented features, a "Why choose us" section and promotional claims such as "comprehensive" or "#1"

## ADDED Requirements

### Requirement: Fidelity Rules Flag Added Claims

The deterministic fidelity rules SHALL report `claim_added:<term>` when the rewrite contains a promotional or absolute claim term from `CLAIM_TERMS` that appears nowhere in the original. Matching SHALL be case-insensitive, on whole words, and SHALL ignore URLs and fenced code blocks. "Best for ..." SHALL NOT count as a claim.

#### Scenario: Invented superlative on a product page

- **WHEN** a page rewrite adds "comprehensive" to a description that never used it
- **THEN** the violation `claim_added:comprehensive` is reported and the repair attempt runs

#### Scenario: Intent line

- **WHEN** a product rewrite starts with "Best for small teams"
- **THEN** no `claim_added` violation is reported for it

#### Scenario: Claim already in the original

- **WHEN** the original already says "best" and the rewrite repeats it
- **THEN** no `claim_added` violation is reported
