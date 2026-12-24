# Design: hosted app (open core)

## Context

E-GEO already has a public URL audit (`egeo/audit_service.py`: FastAPI and SQLite in Docker on one VPS behind a Cloudflare tunnel), loop collectors (SERP providers, page, Google AI Overview), `fix-gaps` and the fidelity gate. The app builds on them. It is an open-core product: the code stays MIT in this repository; the hosted service sells keys included, scheduling, upkeep and support.

## Goals / Non-Goals

Goals:
- A fully working paid product: sign-in, projects, weekly tracking on four engines, dashboard, alerts, fixes with re-measurement, billing, API and MCP.
- One simple plan whose price covers its engine costs.
- Self-hosting with your own keys and billing disabled.
- Tested end to end with fake engines, a fake mailer and fake Stripe; live smoke runs with real keys before launch.

Non-goals for v1:
- Daily tracking of every prompt, scraping the consumer apps, white-label agency plan, Looker connectors, AI-crawler analytics, more than one country or language per project.
- The analyzer v2 based on the NeurIPS playbook. It is a separate change, `update-analyzer-neurips-playbook`.

## Market evidence (2026-12-24)

From search results; prices may have changed recently, and revenue figures are reported, not audited.

| Tool | Open source | Entry plan | Money signal |
|---|---|---|---|
| OpenSEO | MIT | $10/month including $10 of usage, then data cost +28%; has an MCP server | ">$1M ARR" (arr.club quoting the founder, Nov 2026) |
| Elmo | MIT | Cloud from $29/month | ~$6.3K MRR (StarterStory, Nov 2026) |
| Otterly.AI | No | Lite $29: 16–20 prompts daily; no API or MCP | Latka estimate ~$770K revenue in 2025 |
| Rankscale | No | Essentials $20, credits | Latka estimate ~$220K revenue in 2025 |
| LLM Pulse | No | €49, 40–50 prompts | "Mid-five-figure MRR within a year" (Indie Hackers) |
| LLMrefs | No | Pro $79: 50 keywords, weekly | 6,000+ marketers claimed |
| Peec AI | No | ~$95: 50 prompts, 3 models, daily; API and MCP | $20M+ ARR reported by the company (Nov 2026) |
| Semrush AI Visibility | No | $99 per domain: 25 prompts daily | AI products $38M ARR end of 2025 (company) |

Sources: github.com/every-app/open-seo, arr.club, github.com/elmohq/elmo, starterstory.com, help.otterly.ai/pricing-of-otterlyai, getlatka.com, help.rankscale.ai, indiehackers.com, rankability.com, layer3labs.io/guides/peec-ai-pricing, techintelpro.com, semrush.com/kb/1493-ai-visibility-toolkit, businesswire.com.

What recurs in paid plans: scheduled multi-engine tracking metered by prompts × engines × frequency, competitor share of voice, stored history, API and MCP access, seats, and recommendations. None of them ships fixes that are checked against the source page, then re-measured.

## Cost model

- Official APIs: OpenAI web search $10 per 1,000 calls plus tokens; Perplexity Search $5 per 1,000; Gemini grounding $14 per 1,000 after 5,000 free per month; AI Overview through the existing SERP provider at a few credits per query.
- Pro at full use: 50 prompts × 4 engines × ~4.3 weekly runs ≈ 860 answers a month, about $4–12 in engine fees, plus about $1 for 20 fixes and about $1.20 in Stripe fees. At $29 that leaves a gross margin of roughly 50–75%.
- Daily tracking would cost about seven times as much, so it is not in the $29 plan.

## Decisions

1. **Plan and quotas.** Pro: up to 3 projects, 50 prompts in total, 4 engines, weekly runs plus 10 manual runs a month, 5 competitors per project, 20 fixes a month, 12 months of history, unlimited seats, API and MCP. $29/month for the first 100 customers, locked while they stay subscribed; $49 list; yearly billing at 10× the monthly price. Free: the URL audit and the CLI.
2. **Stack.** FastAPI with server-rendered Jinja2 pages and HTMX; charts as server-rendered SVG. SQLite in WAL mode with versioned SQL migrations and a nightly backup. One image, two processes: `web` and `worker`. Python like the rest of the repository, so one test runner and one CI.
3. **Where the code lives.** `cloud/` at the repository root, importing `egeo`. It is not in `PACKAGE_PATHS`, so the PyPI release flow is unchanged; the app is deployed from the repository with `deploy/cloud/`.
4. **Sign-in.** Email links: random 32-byte tokens, stored hashed, single use, 15-minute expiry. Sessions in an HttpOnly, Secure, SameSite=Lax cookie; CSRF token on every form. A mailer interface with one provider adapter and a console backend for development and tests.
5. **Engines.** One adapter per engine returns answer text, cited URLs and the raw response. v1 uses official APIs for stability and to stay within each provider's terms. API answers can differ from the consumer apps; the dashboard labels the source "via API". A scraping provider can be added later behind the same interface.
6. **Extraction.** Cited URLs come from each API's citation fields. Mentions are case-insensitive whole-word matches of the brand terms. Domains are compared by host without `www.`.
7. **Metrics.** Rates use answers that are not missing; each shows n and a 95% Wilson interval. Share of voice is the project's citations divided by all citations of the project and its competitors.
8. **Fixes and re-measurement.** For a prompt where a competitor is cited and the project is not, the worker fetches the project page and the cited pages (with the audit's SSRF guards), runs section-mode `fix-gaps` and keeps the result only if the fidelity gate passes. Marking a fix deployed starts a before/after comparison over the following runs, labelled observational.
9. **Billing.** Stripe Checkout in subscription mode, the Customer Portal for changes and cancellation, and one webhook endpoint that verifies signatures and stores processed event ids. Past due: 7 days of grace, then tracking pauses. With no Stripe key, billing is off and every feature is on.
10. **API and MCP.** Per-account tokens, stored hashed and revocable. REST endpoints for projects, visibility, citations and fixes. An MCP server over streamable HTTP at `/mcp` with the same tokens and tools that mirror the REST endpoints.
11. **Caps.** Each engine call records an estimated cost. There is a per-account monthly quota and a service-wide daily budget; skipped runs are shown with the reason.
12. **Privacy.** The only personal data kept is the email address. Users can export their data as JSON and delete their account. The app has no third-party trackers.

## Risks / Trade-offs

- API answers differ from what people see in the apps → label the source; add a scraping adapter if customers ask for it.
- $29 could be too low → founding price capped at 100 customers, $49 list, and usage caps on every account.
- Engines change their APIs → adapters tested with recorded fixtures, plus a weekly live smoke test that alerts on failure.
- Name confusion with the paper (arXiv:2511.20867 is also called E-GEO) → the owner picks the product name; the app and site say the project is independent of the paper's authors.
- One VPS and one maintainer → backups with a tested restore, health checks, and a written runbook.

## Rollout

1. Build behind `PUBLIC_APP_ENABLED` on the site; Stripe in test mode.
2. Private beta with a few users and live engine keys.
3. Switch Stripe to live mode, enable the pricing page and launch.

## Open Questions

- Product name and price (this design proposes Pro at $29 founding, $49 list).
- Whether to add Claude (Anthropic web search) as a fifth engine in v1.
- Which email provider to use.
- Whether the current VPS has room for the worker, or the app needs its own machine.
