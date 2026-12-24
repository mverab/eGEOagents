# Change: Add a hosted app with one paid subscription (open core)

## Why

The CLI is free and stays the hook, but nothing in the project earns recurring revenue: the $199 audit is one-off and the free URL audit keeps no contact. Paid AI-visibility tools sell what a self-run CLI cannot: unattended multi-engine tracking, history, competitor comparison, alerts and API/MCP access (Otterly, Peec, Semrush, Elmo, OpenSEO). Our edge is the step they leave to the customer: fixes that pass the fidelity gate, then a re-measurement. Owner decision (2026-12-24): build it now, without waiting for pilot signals.

## What Changes

- New `cloud/` app in this repository, MIT and self-hostable with your own keys: sign-in by email link, projects (domain, competitors, prompts), weekly tracking, dashboard, alerts, fixes, API and MCP server.
- One plan, billed with Stripe: **Pro**, $29/month founding price for the first 100 customers ($49 list), with fixed quotas enforced by usage caps.
- Engines in v1, through official APIs: ChatGPT (OpenAI web search), Perplexity (Sonar), Google AI Overviews (the existing SERP collectors) and Gemini (Google Search grounding).
- Every metric shows how many answers it comes from and an interval. A fix is re-measured after the customer marks it deployed.
- Funnel: the free URL audit and the CLI link to the app; pricing page and launch on egeoagents.com.
- Supersedes `validate-evidence-loop-roadmap`, archived without specs.

## Impact

- New capability: `hosted-app`.
- New code under `cloud/`, `tests/cloud/` and `deploy/cloud/`. It reuses `egeo`: collectors, `url_audit`, `fix-gaps`, `egeo.fidelity` and schema generation. `cloud/` is not a package path, so app PRs do not publish to PyPI.
- New dependencies for the app only: `stripe`, `jinja2` and an MCP server SDK.
- Needed from the owner before launch, not before building: a Stripe account, an email provider, engine keys and a monthly budget, DNS for `app.egeoagents.com`, approved terms and privacy policy, and the product name.
