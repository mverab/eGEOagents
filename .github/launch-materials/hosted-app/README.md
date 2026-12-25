# Hosted app launch kit (DRAFT, not approved)

**Status:** draft for the owner, 2026-12-25. Nothing here has been posted. Task 9.5 of
`openspec/changes/add-hosted-app`.

These drafts replace the 2026 open-source launch drafts one folder up, which break the
project's current rules (aggregate scores, point estimates such as "+2-3 ranking positions",
"zero-effort").

| File | Channel |
|---|---|
| [`show-hn.md`](show-hn.md) | Hacker News, Show HN |
| [`product-hunt.md`](product-hunt.md) | Product Hunt |
| [`indie-hackers.md`](indie-hackers.md) | Indie Hackers |
| [`reddit.md`](reddit.md) | r/SEO and similar communities |
| [`mcp-directories.md`](mcp-directories.md) | MCP Registry and MCP directories |
| [`skills-sh.md`](skills-sh.md) | skills.sh posts (tasks 4.1–4.4 of `add-skills-sh-discoverability`) |

## Before any post

All of these must be true. Each one links to where it is tracked.

1. **Legal pages approved.** The owner has filled every `[FILL: …]` in `site/src/content/docs/terms.md` and `privacy.md` and removed the draft notices (task 9.3). `site/verify.sh` refuses a build with the app flag on until then.
2. **Competitor figures re-checked.** The Otterly.AI, Peec AI and Semrush figures on `/compare/ai-visibility-trackers/` have been checked in a browser (task 9.4).
3. **Deployed.** The app runs on the server per `deploy/cloud/README.md`, and `app.egeoagents.com` resolves through the tunnel. `/healthz` returns 200.
4. **Live smoke run done (task 10.2):**
   - one run on each engine with the real keys;
   - one Stripe checkout in test mode, then a live one, with the founding prices from "Prices" in the runbook;
   - a sign-in email received at an outside address.
5. **Site switched on.** `PUBLIC_APP_ENABLED: 'true'` is set in `.github/workflows/site.yml` and the site has redeployed. `/pricing/`, `/docs/cloud/`, `/terms/` and `/privacy/` are live.
6. **Screenshots taken.** Real screenshots of a project dashboard, a prompt page and a fix, taken on the live app with a real project. Never mock-ups presented as real data.

## Copy rules for every post

These are the site's rules (`site/verify.sh`, `CLAUDE.md`), applied to posts:

- **No unbacked claims.** No superlative or comparison the facts do not support: no "best", "#1", "leading", "only", "first", or "guaranteed".
- **No invented urgency or social proof.** The 100-customer founding price is a real limit, so state it plainly and once. Never write "spots left", "hurry" or "trusted by".
- **No result promises.** No promise of citations or rankings, and no aggregate score. The before-and-after comparison is observational.
- **Say what it does not do.** Pro checks weekly, not daily. Answers come through APIs and can differ from the consumer apps.
- **Paper independence.** Wherever the E-GEO paper (arXiv:2511.20867) is mentioned, say that the project is independent of its authors.
- **Disclosure.** Say you built it and that it is paid, wherever a community asks for it.

## Links

- **HN and Reddit:** use plain URLs.
- **Elsewhere:** add `utm_source=<channel>&utm_medium=launch&utm_campaign=hosted_app` to links to egeoagents.com or the app, for example `utm_source=producthunt`. This matches the site's convention (`site/src/lib/hosted-app.ts`), so signups by channel can be read the same way.

## Facts to quote

Facts to quote, as of 2026-12-25. Re-check against `/pricing/` before posting.

- **Price.**
  - Pro is $29/month as a founding price for the first 100 customers, kept while subscribed, then $49/month.
  - Yearly billing costs 10× the monthly price. It needs the yearly prices from the runbook to be configured.
- **Plan.**
  - Up to 3 projects and 50 prompts.
  - Four engines: ChatGPT with OpenAI web search, Perplexity, Google AI Overviews and Gemini.
  - Weekly runs plus 10 manual runs a month.
  - 5 competitors per project.
  - 20 fixes a month.
  - 12 months of history.
  - A REST API and an MCP server.
  - Unlimited seats.
- **Measurement.**
  - Every rate shows k/n and a 95% Wilson interval.
  - A failed engine call is stored as missing, never as "not cited".
- **Fixes.**
  - A section rewrite is kept only if it passes `egeo.fidelity`: same heading, no link or number lost or added, no table row lost, code blocks unchanged, at least 80% of the length, and no promotional claim or urgency added.
  - It gets one repair attempt. If it still fails, it is withheld, with the rules it broke.
- **Free tier.**
  - The free URL audit on egeoagents.com runs seven deterministic checks and the 10 GEO features as a heuristic, and rewrites one section. No account or email.
  - The CLI and the app's code are MIT-licensed.
  - Self-hosting with your own keys is free, with billing off.
