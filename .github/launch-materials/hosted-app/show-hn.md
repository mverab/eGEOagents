# Show HN (DRAFT)

Show HN is for things people can try. The free URL audit, which needs no sign-up, and the self-hostable code meet that rule. The paid app is the third option, not the headline.

## Title (pick one, at most 80 characters)

1. `Show HN: E-GEO – see if AI search cites your site, fix pages without new claims`
2. `Show HN: Open-source tracking of ChatGPT and Perplexity citations, checked fixes`
3. `Show HN: E-GEO – which pages AI answers cite instead of yours (open source)`

URL: `https://github.com/mverab/eGEOagents`

## First comment (post it right after submitting)

> I built E-GEO because I wanted to know whether ChatGPT, Perplexity, Gemini and Google's AI Overviews cite my pages for the questions my users ask. When they cite someone else, I wanted to fix the page without the rewrite inventing anything.
>
> There are three ways to use it:
>
> - **Free URL audit on egeoagents.com.** No account. It runs seven deterministic checks and scores the page against the 10 GEO features (a heuristic, labelled as one). It rewrites one section under the fidelity rules below.
> - **The `egeo` CLI** (`pip install egeo`, MIT). It optimizes a page or a folder, maps a tracker's "not cited" queries to pages (`egeo fix-gaps`), and runs an offline evaluation harness.
> - **The hosted app** (code in `cloud/`, MIT, self-hostable with your own keys).
>   - It asks each engine your prompts once a week through their APIs and stores the answers and cited URLs.
>   - It shows citation rate, share of voice against up to 5 competitors, and position, each with k/n and a 95% Wilson interval.
>   - For prompts where an engine cites other pages and not yours, it rewrites one section of your page.
>
> **The fidelity check.** The part I care about most is `egeo.fidelity`, a deterministic check that every rewrite must pass. The rewrite must keep the same heading. It cannot lose or add a link or number, lose a table row, or change a code block. It must keep at least 80% of the length, and it cannot add a promotional claim ("leading", "#1", "guaranteed") or urgency the page never stated. A rewrite that still fails after one repair attempt is not shown at all; you see the rules it broke.
>
> **What it does not do:**
> - API answers can differ from what people see in the consumer apps.
> - Weekly is coarser than the daily trackers.
> - A failed engine call is stored as missing, not as "not cited", so some weeks have fewer answers.
> - After you deploy a fix, the before/after comparison is labelled observational. Engines change for many reasons.
>
> **Hosted version.** It is $29/month for the first 100 customers, then $49. Self-hosting is free.
>
> **Background.** It builds on published GEO research, including the E-GEO paper (arXiv:2511.20867). I'm not one of its authors.
>
> I'd like feedback on the measurement choices (intervals, how missing answers are treated, weekly vs daily) and on the fidelity rules: what would you want a rewrite checker to refuse?

## Answers to have ready

- **"Why not daily?"**
  - Cost. 50 prompts × 4 engines weekly is about 860 answers a month. Daily is about seven times that.
  - Answers vary run to run, so a weekly trend with its interval says more than one day's answer.
  - Manual runs cover "I just changed the page".
- **"Is this just SEO spam with extra steps?"**
  - The fidelity check exists to refuse exactly that: no new claims, no lost facts, no invented urgency.
  - The code is open, and the rules are in `egeo/fidelity.py`.
- **"Does it work?"**
  - No tool can make an engine cite a page.
  - The app measures, shows who is cited instead, and labels the before/after as observational.
  - The public case study on egeoagents.com shows our own numbers. Over 20 weeks on Perplexity, generic mentions of the project rose while citations of our own domain stayed nearly flat. It is observational and single-engine.
- **"API vs scraping?"**
  - APIs are consistent, documented and within the providers' terms, but they can differ from the apps.
  - Some trackers collect from the consumer interfaces instead.
  - The comparison page lists both.

## Notes

- **Timing.** Post when you can answer comments for the next 3–4 hours.
- **No vote requests.** Do not ask anyone to upvote. HN penalizes it.
- **Corrections.** Edit nothing in the post after comments start. Add corrections as replies.
