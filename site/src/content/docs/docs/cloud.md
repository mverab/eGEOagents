---
title: Hosted App
description: "The hosted E-GEO app being launched at app.egeoagents.com: weekly AI-search citation tracking on four engines, competitor share of voice, fixes that pass the fidelity gate, API and MCP access, and how to self-host it."
head:
  - tag: script
    attrs:
      type: application/ld+json
    content: |
      {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": "The E-GEO Hosted App",
        "description": "What the hosted E-GEO app does, a quick start, self-hosting with your own keys, and API and MCP access.",
        "url": "https://egeoagents.com/docs/cloud/",
        "datePublished": "2026-12-24",
        "author": {"@type": "Person", "name": "Miguel Vera", "sameAs": ["https://github.com/mverab"]}
      }
---

:::note[Being launched]
This page describes the hosted app that is being launched at app.egeoagents.com. Features and limits can still change during the launch. The code in [`cloud/`](https://github.com/mverab/eGEOagents/tree/main/cloud) and the [pricing page](/pricing/) are the reference.
:::

The hosted app checks, every week, whether ChatGPT, Perplexity, Google AI Overviews and Gemini cite your site for the prompts you choose, and compares you with your competitors. Where a competitor is cited and you are not, it offers a rewrite of one section of your page that passes the fidelity gate (no claim added, no link or number lost), then re-measures after you deploy it.

It is the open-source toolkit run for you. It reuses the same code as the `egeo` CLI (the collectors, the URL audit, `fix-gaps` and the fidelity gate), and its own code is MIT-licensed in the same repository. The CLI stays free. The paid plan, Pro, is described on the [pricing page](/pricing/).

## What it does

- **Tracking.** Every prompt on every engine once a week, plus manual runs when you have just changed a page. Answers come through APIs, not the consumer apps, and are marked "via API" (see the [pricing FAQ](/pricing/#what-does-via-api-mean)).
- **Competitors.** Up to 5 competitor domains per project, compared by share of voice.
- **Numbers with their sample size.** Every metric shows how many answers it comes from, and every rate a 95% Wilson interval. A failed engine call is stored as missing, never as "not cited".
- **Alerts.** An email when a prompt gains or loses a citation on an engine between two runs, and a weekly digest.
- **Fixes.** Section rewrites for the prompts you lose, kept only if they pass the fidelity gate, then re-measured after you deploy them.
- **History and export.** 12 months of runs on Pro, downloadable as CSV or JSON.
- **API and MCP.** The same data for your own scripts and for AI assistants.

## Quick start

1. **Sign in by email link.** Go to [app.egeoagents.com](https://app.egeoagents.com/signup?utm_source=egeoagents&utm_medium=docs&utm_campaign=hosted_app&utm_content=docs_cloud) and enter your email address. You get a link that works once and expires after 15 minutes. There is no password.
2. **Create a project.** A project is one domain, such as `yoursite.com`. Add the brand terms the engines would use to name you (your product and company names); the app uses them to detect mentions.
3. **Add prompts.** Write them the way your buyers ask an AI assistant: category questions (`best privacy-friendly analytics for a small SaaS`), problem questions (`how do I track signups without cookies`) and comparisons (`<your product> vs <competitor>`). Pro allows 50 prompts across all your projects.
4. **Add competitors.** Up to 5 domains per project. Share of voice compares your citations with theirs.
5. **Start tracking.** On app.egeoagents.com, runs start once your Pro subscription is active; checkout runs on Stripe. A self-hosted instance with billing off needs no subscription.
6. **Read the dashboard.** After the first run, each engine shows the metrics below. Open a prompt to see each answer, the URLs it cited and which competitors were cited.

## Reading the dashboard

| Metric | What it counts |
|---|---|
| Visibility rate | Answers that mention your brand or cite your domain, out of the answers that came back |
| Citation rate | Answers that cite a URL on your domain |
| Share of voice | Your citations divided by all citations of you and your competitors |
| Citation position | The average position of your domain in the engine's list of sources, when it is cited |

Each figure shows its sample, for example `3/8` with its 95% interval. An answer is **cited** when the engine lists a URL on your domain among its sources (`www.` is ignored), and **mentioned** when the answer text contains one of your brand terms as a whole word. Runs that a usage cap skipped are shown as skipped, with the reason, such as `skipped: daily budget`.

## Fixes and re-measurement

For a prompt where a competitor is cited and you are not, the app fetches your page and the cited pages, rewrites the weakest section of yours for that prompt, and checks the result with `egeo.fidelity`, the same deterministic gate as [`egeo fix-gaps`](/docs/cli/). The rewrite must keep the heading and every link, number, table row and code block, keep its length close to the original, and add no promotional claim or urgency the page never stated. A rewrite that still fails after one repair attempt is withheld and shows the rules it broke (for example `claim_added:leading`). Pro includes 20 fixes a month.

After you publish a fix, mark it as deployed. The app then compares the prompt's visibility in the runs before and after that date, shows how many answers each window has, and labels the comparison **observational**: it shows what changed after the fix, not proof that the fix caused it.

## API and MCP access

- **Tokens.** Create API tokens in your account settings. Each token belongs to one account and reads only that account's data. The app stores only a hash of each token, so it is shown once; revoke it at any time.
- **REST API.** Endpoints for projects, visibility, citations and fixes. Send the token as a bearer token.
- **MCP server.** The app serves MCP over streamable HTTP at `/mcp` (`https://app.egeoagents.com/mcp` on the hosted app), with the same tokens. Its tools mirror the REST endpoints, so an AI assistant can read your visibility, citations and fixes.

This MCP server is separate from [MCP-based validation](/docs/mcp-server/), where the Claude Code workflow uses other MCP servers.

## Self-hosting

The app runs on your own server with your own engine keys, for free. The code is in the [repository](https://github.com/mverab/eGEOagents): `cloud/` holds the app (web pages, API, MCP server and the worker that runs the schedule), and `deploy/cloud/` holds the Dockerfile, a Compose file with the `web` and `worker` services and `.env.example`. Data lives in SQLite.

```bash
git clone https://github.com/mverab/eGEOagents
cd eGEOagents/deploy/cloud
cp .env.example .env   # add your engine keys
docker compose up -d
```

`.env.example` lists every setting. The keys decide which engines run: an engine whose key is not set is skipped.

| Setting | What it is for |
|---|---|
| `OPENAI_API_KEY` | ChatGPT answers through OpenAI's web search |
| `PERPLEXITY_API_KEY` | Perplexity answers through the Sonar API |
| `GEMINI_API_KEY` | Gemini answers with Google Search grounding |
| `GOANYAPI_API_KEY` | Google AI Overviews, through the search-results provider the `ai_overview` collector already uses |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Billing. Leave them unset to turn billing off |

- **Billing off.** Without Stripe keys, billing is off: every signed-in user can create projects and run tracking with every feature, and no subscription is needed.
- **Email.** Sign-in links need an email provider. Without one, the app uses its console mailer and writes sign-in links to the web service's log, which is enough for one person or for testing.
- **Costs.** You pay the engine providers directly. A per-account monthly quota and a service-wide daily budget cap the spend; set both in `.env`.
- **Privacy.** About each user, the app stores the email address, sign-in times and, with billing on, the Stripe IDs of the subscription. Users can export their data as JSON and delete their account. The app loads no third-party trackers. The hosted app's [privacy policy](/privacy/) lists everything it stores; a self-hosted instance links its own with `EGEO_CLOUD_TERMS_URL` and `EGEO_CLOUD_PRIVACY_URL`.
