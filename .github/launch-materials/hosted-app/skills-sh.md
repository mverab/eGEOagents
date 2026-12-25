# skills.sh posts (DRAFT)

These drafts cover tasks 4.1–4.4 of `openspec/changes/add-skills-sh-discoverability`:
- **4.1:** one focused post per top skill, with the install command.
- **4.2:** where to post.
- **4.3:** an example of the output, so people install knowing what they get.
- **4.4:** tracking.

The skills are free and do not need the hosted app. The app is mentioned once, at the end, as the next step.

Collection page: https://skills.sh/mverab/egeoagents

## Post 1: content-scoring

> **Score a page against the 10 GEO features, with evidence, in Claude Code**
>
> `content-scoring` reads a page and scores it 0–10 on each of the 10 features that the E-GEO paper's rewriting prompts emphasized, such as user intent, scannable format and factual accuracy (the project is independent of the paper's authors). Every score quotes the evidence from your page. Fixes are ordered so the ones that use facts already on the page come first.
>
> It never computes an overall score or estimates points gained. It never suggests superlatives, invented advantages or urgency your page doesn't show.
>
> ```bash
> npx skills add https://github.com/mverab/eGEOagents --skill content-scoring
> ```
>
> Example output: [FILL: paste the feature table from a real run on a public page]

## Post 2: schema-generator

> **JSON-LD from what your page actually says**
>
> `schema-generator` picks the schema.org types that fit the page, such as SoftwareApplication, Organization or FAQPage, and writes valid JSON-LD with an implementation checklist. Anything it can't take from the page is marked `[FILL: …]` instead of being invented.
>
> ```bash
> npx skills add https://github.com/mverab/eGEOagents --skill schema-generator
> ```
>
> Example output: [FILL: paste the JSON-LD block from a real run]

## Post 3: competitive-analysis

> **Who AI search cites for your query, and why**
>
> `competitive-analysis` maps the query space for a topic. It profiles the sites that answer it, compares them on the GEO features, and recommends what to change on your page.
>
> ```bash
> npx skills add https://github.com/mverab/eGEOagents --skill competitive-analysis
> ```
>
> Example output: [FILL: paste the comparison matrix from a real run]
>
> Before posting this one, check the skill's "estimated impact" wording against the project rule of no point estimates. Fix the skill first if they conflict.

## Closing line for each post

> All skills: `npx skills add https://github.com/mverab/eGEOagents`. To measure whether the engines actually cite you, week by week, there's a hosted version (paid) and a free URL audit at egeoagents.com.

## Where (4.2)

- Communities where Claude Code users share skills and `npx` workflows: the Claude Code subreddit and Discord, and the skills.sh collection page.
- Read each one's rules on self-promotion first.
- Post one skill at a time, a few days apart, rather than all three at once.

## Tracking (4.4)

- Every Monday, record the install counts on the skills.sh collection page (if shown), GitHub stars and clones (Insights), and PyPI downloads for `egeo`.
- Write them in a dated table in the repo. Note which post went out that week.
- Treat these as interest signals, not adoption (see `openspec/project.md`, evidence rules).
