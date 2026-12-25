# Indie Hackers (DRAFT)

A build-in-public post: the numbers behind the price, not a launch announcement. Post it in the main feed or a relevant group, then link it from the milestone once the first customers subscribe.

## Title

`Pricing an open-source AI-visibility tracker at $29: the per-answer math`

## Post

> I just opened the hosted version of E-GEO, an open-source tool that checks whether AI search engines cite your site, then rewrites the pages you lose under strict no-new-claims rules. The code, including the hosted app, is MIT-licensed. Here's how I got to one plan at $29/month, in case it helps anyone pricing something usage-based.
>
> **The unit is an answer.** One prompt asked to one engine once is one answer. Pro covers 50 prompts on 4 engines (ChatGPT with web search, Perplexity, Gemini, Google AI Overviews), weekly. That's about 860 answers a month at full use.
>
> **Cost per account at full use:**
> - Engine fees: roughly $4–12 a month, depending on the mix. These are the official APIs: OpenAI web search, Perplexity, Gemini grounding, and a search-results provider for AI Overviews.
> - Fixes (20 a month, each rewritten and checked): about $1.
> - Stripe fees: about $1.20.
>
> At $29 that leaves roughly 50–75% gross margin before my time and the server.
>
> **Why weekly, not daily.** Daily checks of the same 50 prompts on 4 engines would cost about seven times as much. Daily trackers at this price cover fewer prompts or engines: Otterly.AI Lite has 16 prompts on 4 engines, and Elmo's Starter plan covers ChatGPT only. Answers also vary from run to run, so a weekly trend with its sample size says more than one day's answer. Manual runs (10 a month) cover "I just changed the page".
>
> **Guardrails:**
> - **Founding price.** $29 is capped at the first 100 customers and kept while they stay subscribed. After that the plan is $49.
> - **Spending caps.** Each account has a monthly cap on engine spend, and the whole service has a daily one. A run that would exceed a cap is skipped and shown as skipped, never silently dropped.
> - **Failed calls.** A failed engine call is stored as missing, not as "not cited". This matters more than it sounds: an empty API response looks exactly like a lost citation.
>
> **Why open source when I'm charging for it.** The CLI is the way people find the project. The hosted app sells not having to run it: keys, schedule, history, alerts and upkeep. Anyone can self-host with billing off. I'd rather compete on running it well than on hiding the code.
>
> **What I don't know yet:** whether people pick weekly tracking with checked fixes over daily tracking. I'll post the numbers either way.
>
> Happy to answer questions about the cost model, Stripe setup, or the fidelity checks.

## Before posting

- **Numbers.** Re-check the cost figures against real invoices from the live smoke run (task 10.2). Replace the ranges with measured ones if they differ.
- **Competitor plans.** The Otterly.AI and Elmo figures come from the comparison page. Keep them in line with that page after task 9.4's re-check.
