# Reddit (DRAFT)

Subreddits such as r/SEO, r/bigseo and r/TechSEO have their own self-promotion rules, and they change.
- **Read the rules first.** Read the current rules and the pinned posts of each subreddit before posting.
- **Self-promotion threads.** Where a subreddit asks for a weekly self-promotion thread, use it.
- **Disclose.** Say that you built the tool and that it has a paid plan.

The post below leads with method and data that are useful without the tool. The link comes at the end.

## Title

`How we count AI-search citations without counting failed API calls as "not cited"`

## Post

> I've been measuring whether AI answer engines cite a site, every week for 20 weeks, and then building a tracker around it. A few things I got wrong at first may save someone else time:
>
> **1. A failed call looks exactly like a lost citation.** One week, all 10 of my Perplexity queries came back empty: an API failure, not a change in the answers. Counted naively, it showed up as a drop to zero. Now an answer with an error or no text is stored as *missing* and left out of the rates, and the rate shows how many answers it is based on.
>
> **2. Small samples need intervals.** 3 citations in 8 answers and 30 in 80 are both 37.5%, but they are not the same evidence. I now show every rate as k/n with a 95% Wilson interval. Most week-to-week "changes" sit inside the interval.
>
> **3. Mentions and citations move differently.** Over 20 weeks on Perplexity, generic (non-branded) mentions of the project rose from about 11% to 33% of answers, while citations of its own domain stayed nearly flat, around 10%. If you only track mentions, you can miss that the engines are naming you but sourcing someone else.
>
> **4. API answers are not the app.** The APIs (OpenAI with web search, Perplexity Sonar, Gemini with Search grounding) are consistent and cheap enough to run weekly, but they can differ from what a person sees in the consumer app. Treat them as a consistent sample to compare over time, not as what every user sees.
>
> **5. "Optimize for AI" rewrites drift.** LLM rewrites I tested sometimes added "leading" or "#1", dropped a number, or invented urgency. I ended up writing a deterministic check that rejects any rewrite that:
> - adds a promotional claim or urgency the page never stated;
> - loses or adds a link or number;
> - loses a table row;
> - changes a code block.
>
> Questions for the sub: how do you treat empty or failed answers in your own tracking, and do you weight branded and generic queries differently?
>
> *Disclosure: I built E-GEO, the open-source (MIT) tool behind these numbers. It has a free URL audit and a paid hosted plan; the method and raw numbers are in the case study at egeoagents.com/case-study/.*

## Notes

- **Numbers.** The figures in point 3 come from the case study (first 8 vs last 8 valid runs: 7/64 to 21/64 generic mentions, 6/64 to 7/64 generic own-domain citations). Re-check them against the case study on the day you post.
- **Links.** Do not add more links in comments unless someone asks.
