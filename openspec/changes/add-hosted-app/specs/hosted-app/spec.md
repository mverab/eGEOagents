## ADDED Requirements

### Requirement: Email Link Sign-In

The app SHALL sign users in with a single-use email link that expires after 15 minutes. It SHALL store only a hash of each link token and SHALL NOT use passwords.

#### Scenario: Valid link signs the user in

- **WHEN** a user opens a sign-in link within 15 minutes of requesting it
- **THEN** a session starts and the link stops working

#### Scenario: Expired or reused link is refused

- **WHEN** a user opens a link older than 15 minutes, or one already used
- **THEN** no session starts and the page offers a new link

### Requirement: Projects With Domain, Competitors And Prompts

A project SHALL have one domain, optional brand terms, up to 5 competitor domains and a list of prompts. Adding a prompt beyond the plan quota SHALL be refused with a message that states the quota.

#### Scenario: Prompt quota reached

- **WHEN** an account at its prompt quota adds another prompt
- **THEN** the prompt is not saved and the message names the quota

### Requirement: Scheduled Tracking Across Engines

The worker SHALL query every active prompt on every enabled engine once a week. For each answer it SHALL store the engine, the time, the answer text, the cited URLs, and whether the project domain and each competitor are cited or mentioned. A failed engine call SHALL be stored as missing, not as not cited.

#### Scenario: Weekly run stores citations

- **WHEN** the weekly run queries a prompt and the engine cites the project domain
- **THEN** the stored answer marks the project domain as cited, with the cited URL

#### Scenario: Engine failure is missing data

- **WHEN** an engine call fails or times out
- **THEN** the answer is stored as missing and is left out of every rate

### Requirement: Visibility Metrics With Uncertainty

The dashboard SHALL show visibility rate, citation rate, share of voice and mean citation position per engine. Each metric SHALL show the number of answers it comes from, and each rate SHALL show a 95% Wilson interval.

#### Scenario: Rate shows its sample and interval

- **WHEN** the project domain was cited in 3 of 8 answers on an engine
- **THEN** the dashboard shows 3/8 with its 95% Wilson interval

### Requirement: Citation Alerts

The app SHALL email each account a weekly digest. It SHALL also email when a prompt changes between cited and not cited on an engine from one run to the next, at most once per prompt and engine per run.

#### Scenario: Losing a citation sends an alert

- **WHEN** the project domain was cited for a prompt on an engine last run and is not cited this run
- **THEN** the account receives one alert naming the prompt, the engine and the domains cited instead

### Requirement: Fixes Pass The Fidelity Gate

A fix SHALL be a section rewrite produced through `fix-gaps` and checked by `egeo.fidelity.check_fidelity`. A rewrite that still fails after one repair attempt SHALL be withheld with its violations and SHALL NOT be offered as a fix.

#### Scenario: Rewrite that adds a claim is withheld

- **WHEN** the rewrite of a section adds "industry-leading" and the repair attempt keeps it
- **THEN** the fix is withheld and shows the violation `claim_added:leading`

### Requirement: Fix Re-Measurement

When a user marks a fix as deployed, the app SHALL compare the prompt's visibility over the runs before and after that date, show the number of answers in each window, and label the comparison observational.

#### Scenario: Before and after comparison

- **WHEN** a fix was marked deployed and four weekly runs followed
- **THEN** the fix page shows visibility before and after with each window's answer count and the label "observational"

### Requirement: Page Audits And Schema

A user SHALL be able to audit a page on a project's domain: the URL audit's checks, a 0-10 heuristic score per GEO feature with no overall score, and JSON-LD for the types the page lacks, built only from text on the page. The app SHALL fetch only pages on the project's domain.

#### Scenario: JSON-LD only from the page

- **WHEN** a user audits a page whose headings ask questions with answers under them
- **THEN** the suggested FAQPage uses those questions and answers verbatim and adds no other facts

#### Scenario: Page on another domain

- **WHEN** a user asks to audit a URL outside the project's domain
- **THEN** the request is refused and nothing is fetched

### Requirement: One Paid Plan Billed With Stripe

Paid access SHALL come from a Stripe subscription. Plan status SHALL change only through Stripe webhooks whose signatures verify, and an event id already processed SHALL be ignored. The plan SHALL be billed monthly, and also yearly when the operator configures a yearly price; the billing interval SHALL not change the quotas.

#### Scenario: Completed checkout activates the plan

- **WHEN** a verified `checkout.session.completed` webhook arrives for an account
- **THEN** the account's plan becomes active with the Pro quotas

#### Scenario: Yearly billing

- **WHEN** a yearly price is configured and a user chooses yearly billing
- **THEN** checkout uses the yearly price, and the completed subscription activates the same Pro quotas as the monthly one
- **WHEN** no yearly price is configured
- **THEN** the billing page offers monthly billing only and a request for yearly billing is refused

#### Scenario: Unverified or repeated webhook

- **WHEN** a webhook has an invalid signature or an event id already processed
- **THEN** the plan status does not change

### Requirement: Payment Failure Grace Period

When a subscription becomes past due, tracking SHALL continue for 7 days and then pause. The account's data SHALL stay readable while tracking is paused.

#### Scenario: Grace period ends

- **WHEN** a subscription has been past due for more than 7 days
- **THEN** no new runs start for the account and its dashboard still loads

### Requirement: Usage Caps

Every engine call SHALL record an estimated cost. Calls SHALL stop for an account at its monthly quota and for the whole service at a configured daily budget. A run skipped by a cap SHALL be shown as skipped, with the reason.

#### Scenario: Daily budget reached

- **WHEN** the service reaches its daily engine budget
- **THEN** remaining runs that day are skipped and the dashboard shows "skipped: daily budget"

### Requirement: API And MCP Access

Each account SHALL be able to create and revoke API tokens, stored hashed. The REST API and the MCP server at `/mcp` SHALL accept the same tokens and SHALL return only the data of the token's account.

#### Scenario: Another account's project

- **WHEN** a request with a valid token asks for a project of another account
- **THEN** the response is 404 and contains no data from that project

### Requirement: Self-Hosting Without Billing

When no Stripe key is configured, the app SHALL run with billing disabled and every feature available, using the engine keys in its own environment.

#### Scenario: Self-hosted instance

- **WHEN** the app starts without a Stripe key
- **THEN** a signed-in user can create projects and run tracking without a subscription

### Requirement: Data Export And Deletion

A user SHALL be able to download all of their account's data as JSON and to delete the account. Deletion SHALL remove its projects, runs, fixes and tokens and cancel its subscription.

#### Scenario: Account deletion

- **WHEN** a user confirms account deletion
- **THEN** the account's data is removed, its subscription is cancelled, and its tokens stop working
