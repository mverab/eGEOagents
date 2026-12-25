---
title: Privacy Policy
description: "What the E-GEO hosted app and egeoagents.com collect, why, which providers process it, how long it is kept, and how to export or delete it."
---

:::caution[Draft for the owner's approval]
This text describes what the code in [`cloud/`](https://github.com/mverab/eGEOagents/tree/main/cloud) does as of 2026-12-25. Every `[FILL: …]` is a decision or fact only the operator can supply. The site's checks refuse to publish this page while it still contains this notice or any `[FILL`. This is not legal advice: have it reviewed for the places where you sell.
:::

**Effective date:** [FILL: date]

This policy covers the hosted app at **app.egeoagents.com** and the website **egeoagents.com**, including its free URL audit. Both are run by [FILL: legal name of the operator], [FILL: postal address] ("we"). For anything about your data, write to [FILL: privacy contact email].

The app's code is open source, so you can check every statement below in the [repository](https://github.com/mverab/eGEOagents).

## In short

- We keep what the service needs: your email address, the projects you set up, the answers the engines return for your prompts, and your subscription status.
- We do not sell your data, show ads, or use analytics or advertising cookies.
- To produce answers, your prompts go to the AI engine providers. When you ask for a fix, the section of your page goes to the rewriter and to the fidelity checker. The providers are listed below.
- You can download all of your data and delete your account yourself, at any time.

## What the app collects

| Data | What it is | Kept |
|---|---|---|
| Email address | The address you sign in with; sign-in and account creation times | Until you delete the account |
| Sign-in links | A one-time token, stored only as a hash. It expires after 15 minutes. At most 5 links an hour per address | Deleted one day after it expires |
| Session | The `egeo_session` cookie: a random token, stored only as a hash, valid for 30 days | Until it expires or you sign out |
| Form protection | The `egeo_csrf` cookie, which protects forms from cross-site requests | Browser session |
| Projects | The domains, brand terms, competitor domains and prompts you enter | Until you delete them or the account |
| Tracking results | For each prompt and engine: the answer text, the URLs it cites, and whether your domain and your competitors are cited or mentioned. A failed call is stored as missing | Until you delete the project or the account |
| Fixes | The page URL you submit, the section of your page that was rewritten, the proposed text, and the check results. A rewrite that fails the fidelity check is not kept | Until you delete the project or the account |
| Page audits | The page URL you submit and the audit report | Until you delete the project or the account |
| Subscription | Stripe's customer and subscription IDs, the plan status and the end of the paid period. Card details go to Stripe and never reach us. We also keep the IDs of the Stripe events we processed | Until you delete the account |
| API tokens | The name you give each token, a hash of the token, and when it was created, last used and revoked | Until you delete the account |
| Email settings | Whether you receive the weekly digest and the citation alerts | Until you delete the account |
| Usage ledger | For each engine call and fix, an estimated cost and a time. After you delete your account, these rows lose any link to you | Kept, without your account, for cost accounting |
| Server logs | For each request: the IP address, time, path and status. A failed sign-in email is logged with the address | [FILL: e.g. 14 days] in the server's system journal |

The app's pages load no third-party scripts, fonts or images.

Backups: the database is backed up every night and the last 14 backups are kept. Data you delete therefore disappears from backups within 14 days.

## The website and the free URL audit

egeoagents.com sets no cookies of its own and runs no analytics. It is served by Cloudflare Pages, which handles your IP address to deliver the pages.

The free URL audit:
- keeps the URL you submit, the optional query and the report for 24 hours;
- limits requests per visitor by counting a hash of the IP address with a random salt, and deletes the salt at the end of each UTC day;
- never stores raw IP addresses and sets no cookies;
- sends the text of one section of the audited page to [FILL: the rewriter provider, e.g. OpenAI] to suggest a rewrite.

## Who processes your data

| Provider | Why | What it receives |
|---|---|---|
| Stripe | Checkout, subscriptions, invoices and the customer portal | Your email address, payment details, subscription |
| [FILL: email provider] | Sending sign-in links, digests and alerts | Your email address and the email's content |
| OpenAI | ChatGPT answers through its API with web search; rewriting the section of a fix | Your prompts; for fixes, the section of your page |
| Perplexity | Answers from its Sonar API | Your prompts |
| Google (Gemini API) | Gemini answers grounded in Google Search | Your prompts |
| GoAnyAPI | The Google AI Overview shown for a query | Your prompts, as search queries |
| TypeSafe | Checking that a fix keeps the meaning of the original | The original and rewritten section |
| Cloudflare | The network path to our server (tunnel) and website hosting | IP addresses and requests |
| [FILL: server hosting provider] | The server that runs the app and stores the database | Everything listed above |

Each provider handles the data under its own terms and privacy policy. Several are in the United States. [FILL: transfer mechanism for users in the EU/UK, e.g. the providers' Data Processing Addenda with Standard Contractual Clauses]

Your prompts are sent to these providers as you write them, so do not put personal or confidential information in a prompt.

## Why we use it

- **To provide the service you signed up for:** your account, projects, tracking, fixes, audits, emails you asked for, and billing.
- **To meet legal obligations:** for example, keeping invoices (Stripe keeps them).
- **To keep the service secure and within its limits:** server logs, rate limits on sign-in links, and spending caps.

You can turn off the weekly digest and the citation alerts on the account page. Sign-in emails are needed to use the app.

We do not use your data to train models and do not sell it.

## Your choices and rights

- **Export:**
  - **Everything:** go to Account and choose "Download all your data" for a JSON file.
  - **One project:** use "Download answers (CSV)" or "Download everything (JSON)" on the project page.
- **Delete:** delete a project, or your whole account, from the app. Deleting the account cancels the subscription first.
- **Revoke:** API tokens on the account page.
- **Other requests:** to access, correct or object to the use of your data, write to [FILL: privacy contact email]. We answer within [FILL: e.g. 30 days].
- **Complaints:** if you are in the EU or the UK, you can also complain to your data protection authority.

## Children

The service is not meant for anyone under 16, and we do not knowingly collect their data.

## Changes

If we change this policy in a way that affects you, we will email account holders at least [FILL: e.g. 30 days] before the change applies. The effective date above shows the current version.
