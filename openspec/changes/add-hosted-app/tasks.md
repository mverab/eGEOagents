## 0. Housekeeping
- [x] 0.1 Archive `validate-evidence-loop-roadmap` with `--skip-specs` and a note that the owner superseded it on 2026-12-24.

## 1. Platform skeleton (the other sections start after this one)
- [x] 1.1 `cloud/` app factory, settings from the environment, health endpoint and base layout.
- [x] 1.2 SQLite schema with versioned migrations: accounts, sessions, login tokens, projects, competitors, prompts, runs, answers, citations, fixes, subscriptions, API tokens, usage.
- [x] 1.3 Test harness with a temporary database, fake engines, a fake mailer and fake Stripe; run by the Quality Gates workflow. (Flat `tests/test_cloud_*.py`: a `tests/cloud/` package would shadow `cloud/`.)

## 2. Accounts
- [x] 2.1 Email-link sign-in, sessions, sign-out and CSRF protection.
- [x] 2.2 Mailer interface with one provider adapter and a console backend.
- [x] 2.3 Data export as JSON and account deletion.

## 3. Projects and tracking
- [x] 3.1 Projects: domain, brand terms, up to 5 competitors and prompts, with quota checks.
- [x] 3.2 Engine adapters with recorded fixtures: OpenAI web search, Perplexity Sonar, Google AI Overview (existing collector) and Gemini grounding.
- [x] 3.3 Citation and mention extraction and domain normalization.
- [x] 3.4 Worker: weekly schedule, manual runs with a monthly cap, retries, per-provider rate limits, failures stored as missing.
- [x] 3.5 Cost estimate per call, per-account monthly quota and service-wide daily budget.

## 4. Dashboard and alerts
- [x] 4.1 Visibility, citation rate, share of voice and position per engine, with n and 95% Wilson intervals, and a trend chart.
- [x] 4.2 Prompt detail: answers, cited URLs and competitors cited.
- [x] 4.3 Weekly digest email and an alert when a prompt flips between cited and not cited.
- [x] 4.4 CSV and JSON export.

## 5. Audits and fixes
- [x] 5.1 Page audit from the dashboard, reusing `url_audit`.
- [x] 5.2 Gap fixes through section-mode `fix-gaps` and the fidelity gate; withheld when the gate fails; 20 a month.
- [x] 5.3 Mark a fix deployed and show the observational before/after comparison.
- [x] 5.4 JSON-LD schema suggestions for the project's pages.

## 6. Billing
- [x] 6.1 Stripe Checkout, Customer Portal and a webhook endpoint with signature checks and idempotency.
- [x] 6.2 Plan enforcement: active plans get the quotas; past due keeps tracking for 7 days, then pauses it.
- [x] 6.3 Billing off and every feature on when no Stripe key is set.

## 7. API and MCP
- [x] 7.1 Hashed, revocable API tokens and REST endpoints for projects, visibility, citations and fixes.
- [x] 7.2 MCP server over streamable HTTP at `/mcp`, with the same tokens and tools that mirror the REST endpoints.

## 8. Deploy and operations
- [x] 8.1 `deploy/cloud/`: Dockerfile, compose (`web`, `worker`, `cloudflared`), `.env.example` and health check.
- [x] 8.2 Nightly SQLite backup with a restore test, error logging and an uptime check.
- [x] 8.3 Runbook: deploy, rotate keys, restore, cost alarms.

## 9. Site and launch
- [x] 9.1 (PR on its own branch, merged separately) Pricing page and app links behind `PUBLIC_APP_ENABLED`; the free audit offers "Track this page weekly".
- [x] 9.2 Docs: cloud quick start, self-hosting, API and MCP reference.
- [ ] 9.3 Terms of service and privacy policy pages, with text approved by the owner. → drafts at `/terms/` and `/privacy/` behind `PUBLIC_APP_ENABLED`, linked from `/pricing/` and from the app (`EGEO_CLOUD_TERMS_URL`, `EGEO_CLOUD_PRIVACY_URL`); `site/verify.sh` fails a `PUBLIC_APP_ENABLED=true` build while they still have `[FILL: …]` or the draft notice. Open until the owner fills and approves them.
- [ ] 9.4 Comparison pages updated with the paid plan (Otterly, Peec, Semrush, OpenSEO, Elmo). → `/compare/ai-visibility-trackers/` (behind `PUBLIC_APP_ENABLED`, last verified 2026-12-25) and hosted-app notes on the track-citations guide and both compare pages. Open until the owner re-checks the Otterly.AI, Peec AI and Semrush figures in a browser (this environment could not load their pages; they come from search excerpts of the vendors' own pages).
- [ ] 9.5 Launch: Show HN, Product Hunt, Indie Hackers, r/SEO, MCP directories, and the skills.sh posts (tasks 4.1–4.4 of `add-skills-sh-discoverability`). → drafts and the pre-launch conditions in `.github/launch-materials/hosted-app/`; posting is the owner's, after 9.3, 9.4, 10.2 and the site flag.

## 10. Validation
- [x] 10.1 End-to-end test: sign in, create a project, run tracking with fake engines, read the dashboard, check out with fake Stripe, receive the webhook, enforce the quotas.
- [ ] 10.2 Live smoke run on each engine with the owner's keys and Stripe in test mode.
- [x] 10.3 Full test suite and `openspec validate add-hosted-app --strict`.
