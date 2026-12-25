# Product Hunt (DRAFT)

Check Product Hunt's current field limits when you submit. The limits below are the ones these drafts were written to.

## Name

E-GEO

## Tagline (60 characters at most)

`See if AI search cites you, fix pages without new claims` (56)

Alternatives:
- `AI-search citation tracking, with fixes that add no claims` (58)
- `Open-source AI visibility tracking, fidelity-checked fixes` (58)

## Description (260 characters at most)

> E-GEO checks weekly whether ChatGPT, Perplexity, Gemini and Google AI Overviews cite your site, compares you with competitors, and rewrites the pages you lose. A rewrite is kept only if it adds no claim and loses no link or number. MIT, self-hostable.

(251 characters)

## Topics

SEO, Artificial Intelligence, Marketing, Open Source, Developer Tools

## Links

- **Website:** `https://egeoagents.com/pricing/?utm_source=producthunt&utm_medium=launch&utm_campaign=hosted_app`
- **GitHub:** `https://github.com/mverab/eGEOagents`

## Gallery (real screenshots of the live app only)

1. **Project dashboard.** Per-engine visibility and citation rate with k/n and intervals, share of voice, and the trend chart.
2. **Prompt page.** Each engine's answer, the URLs it cited, and which competitors were cited.
3. **Fixes page.** The candidate prompts with the engines that cite others.
4. **One offered fix.** The original section, the proposed text, and the fidelity check results.
5. **A withheld fix.** The rules it broke, for example `claim_added:leading`.
6. **Free URL audit report** on egeoagents.com.

## Maker's first comment

> Hi, I'm Miguel. I built E-GEO to answer one question for my own site: when someone asks ChatGPT, Perplexity, Gemini or Google's AI Overviews a question my page answers, do they cite it? And if they cite someone else, what should change on my page?
>
> **What it does:**
> - **Weekly tracking.** It runs your prompts on four engines every week through their APIs. Each rate shows how many answers it comes from, with a 95% interval, and a failed call never counts as "not cited".
> - **Competitors.** It compares you by share of voice against up to 5 competitor domains per project.
> - **Fixes.** For the prompts you lose, it rewrites one section of your page. A rewrite is kept only if it passes a deterministic check: same heading, no link or number lost or added, no table row lost, code blocks unchanged, and no promotional claim or urgency added. If it still fails after one repair attempt, it is withheld and you see the rules it broke.
> - **Re-measurement.** Mark a fix as deployed and it compares the runs before and after. That comparison is labelled observational, because engines change for many reasons.
> - **API and MCP,** so you can read your data from scripts or an AI assistant.
>
> **What it does not do:**
> - It checks weekly, not daily.
> - It asks the engines through their APIs, which can answer differently from the consumer apps.
> - No tool can make an engine cite a page, and this one doesn't promise to.
>
> **Pricing.** One plan, $29/month for the first 100 customers, then $49. The CLI and the app's code are MIT-licensed, so you can self-host it with your own keys for free. There's also a free URL audit on the site with no sign-up.
>
> I'd value feedback on what you'd want a rewrite checker to refuse, and on which engines matter most to you.

## On the day

- **Replies.** Reply to every comment.
- **Votes.** Do not ask for upvotes in other communities; Product Hunt's rules forbid vote solicitation.
- **Pricing changes.** If anyone asks about the founding price, link `/pricing/`. Do not change its terms during the launch.
