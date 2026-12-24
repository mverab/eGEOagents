## 0. Housekeeping
- [ ] 0.1 Archive `validate-evidence-loop-roadmap` with `--skip-specs` and a note that the owner superseded it on 2026-12-24.

## 1. Platform skeleton (the other sections start after this one)
- [ ] 1.1 `cloud/` app factory, settings from the environment, health endpoint and base layout.
- [ ] 1.2 SQLite schema with versioned migrations: accounts, sessions, login tokens, projects, competitors, prompts, runs, answers, citations, fixes, subscriptions, API tokens, usage.
- [ ] 1.3 `tests/cloud/` harness with a temporary database, fake engines, a fake mailer and fake Stripe; run by the Quality Gates workflow.

## 2. Accounts
- [ ] 2.1 Email-link sign-in, sessions, sign-out and CSRF protection.
- [ ] 2.2 Mailer interface with one provider adapter and a console backend.
- [ ] 2.3 Data export as JSON and account deletion.

## 3. Projects and tracking
- [ ] 3.1 Projects: domain, brand terms, up to 5 competitors and prompts, with quota checks.
- [ ] 3.2 Engine adapters with recorded fixtures: OpenAI web search, Perplexity Sonar, Google AI Overview (existing collector) and Gemini grounding.
- [ ] 3.3 Citation and mention extraction and domain normalization.
- [ ] 3.4 Worker: weekly schedule, manual runs with a monthly cap, retries, per-provider rate limits, failures stored as missing.
- [ ] 3.5 Cost estimate per call, per-account monthly quota and service-wide daily budget.

## 4. Dashboard and alerts
- [ ] 4.1 Visibility, citation rate, share of voice and position per engine, with n and 95% Wilson intervals, and a trend chart.
- [ ] 4.2 Prompt detail: answers, cited URLs and competitors cited.
- [ ] 4.3 Weekly digest email and an alert when a prompt flips between cited and not cited.
- [ ] 4.4 CSV and JSON export.

## 5. Audits and fixes
- [ ] 5.1 Page audit from the dashboard, reusing `url_audit`.
- [ ] 5.2 Gap fixes through section-mode `fix-gaps` and the fidelity gate; withheld when the gate fails; 20 a month.
- [ ] 5.3 Mark a fix deployed and show the observational before/after comparison.
- [ ] 5.4 JSON-LD schema suggestions for the project's pages.

## 6. Billing
- [ ] 6.1 Stripe Checkout, Customer Portal and a webhook endpoint with signature checks and idempotency.
- [ ] 6.2 Plan enforcement: active plans get the quotas; past due keeps tracking for 7 days, then pauses it.
- [ ] 6.3 Billing off and every feature on when no Stripe key is set.

## 7. API and MCP
- [ ] 7.1 Hashed, revocable API tokens and REST endpoints for projects, visibility, citations and fixes.
- [ ] 7.2 MCP server over streamable HTTP at `/mcp`, with the same tokens and tools that mirror the REST endpoints.

## 8. Deploy and operations
- [ ] 8.1 `deploy/cloud/`: Dockerfile, compose (`web`, `worker`, `cloudflared`), `.env.example` and health check.
- [ ] 8.2 Nightly SQLite backup with a restore test, error logging and an uptime check.
- [ ] 8.3 Runbook: deploy, rotate keys, restore, cost alarms.

## 9. Site and launch
- [ ] 9.1 Pricing page and app links behind `PUBLIC_APP_ENABLED`; the free audit offers "Track this page weekly".
- [ ] 9.2 Docs: cloud quick start, self-hosting, API and MCP reference.
- [ ] 9.3 Terms of service and privacy policy pages, with text approved by the owner.
- [ ] 9.4 Comparison pages updated with the paid plan (Otterly, Peec, Semrush, OpenSEO, Elmo).
- [ ] 9.5 Launch: Show HN, Product Hunt, Indie Hackers, r/SEO, MCP directories, and the skills.sh posts (tasks 4.1–4.4 of `add-skills-sh-discoverability`).

## 10. Validation
- [ ] 10.1 End-to-end test: sign in, create a project, run tracking with fake engines, read the dashboard, check out with fake Stripe, receive the webhook, enforce the quotas.
- [ ] 10.2 Live smoke run on each engine with the owner's keys and Stripe in test mode.
- [ ] 10.3 Full test suite and `openspec validate add-hosted-app --strict`.
