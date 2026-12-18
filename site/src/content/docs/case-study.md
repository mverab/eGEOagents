---
title: We Measured Our Own AI-Search Invisibility
description: Twenty-two valid weekly Perplexity snapshots (2026-08-05 to 2026-12-14) on an open-source GEO tool — generic mentions tripled, while own-domain citations stayed flat. What moved, what did not, and what we still cannot claim.
head:
  - tag: script
    attrs:
      type: application/ld+json
    content: |
      {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": "We Measured Our Own AI-Search Invisibility",
        "description": "Weekly Perplexity measurements of E-GEO from 2026-08-05 to 2026-12-14 (22 valid snapshots, 1 invalid discarded): generic mentions rose from 7/64 to 21/64 between the first 8 and last 8 valid snapshots while egeoagents.com citations stayed flat (6/64 to 7/64 on generic queries).",
        "url": "https://egeoagents.com/case-study/",
        "datePublished": "2026-08-31",
        "dateModified": "2026-12-18",
        "author": {"@type": "Person", "name": "Miguel Vera", "sameAs": ["https://github.com/mverab"]}
      }
---

**Last verified: 2026-12-18.** Twenty-two valid snapshots from **2026-08-05 to 2026-12-14** (one more, `2026-09-07`, discarded as invalid). Same 10 queries. Same model (`sonar`). Observational, single-engine, one sample per week — this does not prove causality and is not a ranking guarantee.

**The headline after 22 valid snapshots: mentions rose, but own-domain (`egeoagents.com`) citations stayed essentially flat.** Comparing the first 8 valid snapshots (`2026-08-05` to `2026-09-11`) against the last 8 valid snapshots (`2026-10-26` to `2026-12-14`), generic (non-branded) mentions tripled from **7/64 (10.9%, avg 0.88/8)** to **21/64 (32.8%, avg 2.63/8)**, while generic `egeoagents.com` citations moved only from **6/64 (9.4%, avg 0.75/8)** to **7/64 (10.9%, avg 0.88/8)**. Across all 10 queries (branded + generic), total mentions rose from **23/80 (28.8%, avg 2.88/10)** to **37/80 (46.3%, avg 4.63/10)**, while total `egeoagents.com` citations moved from **18/80 (22.5%, avg 2.25/10)** to **21/80 (26.3%, avg 2.63/10)**.

E-GEO is an open-source GEO/AEO toolkit. For a month we optimized the repo (topics, description, README) and still did not appear when Perplexity was asked the category head query: *What are the best open-source generative engine optimization (GEO) tools on GitHub in 2026?* That query was **false** on the first 8 valid snapshots, first turned **true** on **2026-09-21**, regressed the next week (`2026-09-28`), and has been mentioned in **4/22** valid snapshots overall (**3/8** in the last 8 — with **0/8** `egeoagents.com` citations in that window). This page is the measurement log, not a success story.

## What we measured

A fixed set of 10 queries, weekly, via Perplexity Sonar (`sonar`). Every number below is generated from the raw JSON snapshots by `scripts/case_study_stats.py`. We track two distinct signals and never conflate them:

- **Mention** (`egeo_mentioned=true`): the answer text names E-GEO / eGEOagents.
- **Own-domain citation**: `egeoagents.com` appears in the answer's `source_domains`.

The 10 queries split into **2 branded queries** (`eGEOagents`, `eGEOagents GitHub`) and **8 generic (non-branded) queries**. Branded hits are reported separately and are never counted as category wins.

**Invalidity criterion:** a snapshot is excluded from aggregates if it cannot be parsed as a JSON object, sets `invalid=true` or a top-level `error`, has a missing/empty `results` list, or contains any query result with an `error` field or an empty answer (`answer_chars <= 0`, or empty answer/response text when `answer_chars` is absent). Under this rule, **1 of 23 files (`2026-09-07`) is excluded**: all 10 queries returned empty answers (`answer_chars = 0`, API failure).

| Date | Mentions (total) | Branded mentions | Generic mentions | `egeoagents.com` citations (total) | Generic `egeoagents.com` citations | Head query (M / C) | Generic mentioned queries |
|---|---|---|---|---|---|---|---|
| 2026-08-05 | 2/10 | 2/2 | 0/8 | 0/10 | 0/8 | false / false | none |
| 2026-08-09 | 2/10 | 2/2 | 0/8 | 0/10 | 0/8 | false / false | none |
| 2026-08-10 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-08-11 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-08-17 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-08-24 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-08-31 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-09-07 | — | — | — | — | — | — | **discarded (invalid)**: all 10 queries returned empty answers (`answer_chars = 0`, API failure) |
| 2026-09-11 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-09-14 | 3/10 | 2/2 | 1/8 | 4/10 | 2/8 | false / true | `GEO evaluation harness open source` |
| 2026-09-21 | 5/10 | 2/2 | 3/8 | 5/10 | 3/8 | true / true | head query, `open source AEO tools`, `GEO evaluation harness open source` |
| 2026-09-28 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-10-05 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-10-12 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-10-19 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-10-26 | 5/10 | 2/2 | 3/8 | 3/10 | 1/8 | true / false | head query, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-02 | 5/10 | 2/2 | 3/8 | 3/10 | 1/8 | true / false | head query, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-09 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-16 | 4/10 | 2/2 | 2/8 | 2/10 | 0/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-23 | 5/10 | 2/2 | 3/8 | 3/10 | 1/8 | false / false | `open source AEO tools`, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-30 | 4/10 | 2/2 | 2/8 | 2/10 | 0/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-12-07 | 5/10 | 2/2 | 3/8 | 3/10 | 2/8 | false / false | `open source AEO tools`, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-12-14 | 5/10 | 2/2 | 3/8 | 2/10 | 1/8 | true / false | head query, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |

The two branded queries (`eGEOagents`, `eGEOagents GitHub`) were mentioned in **44/44 (100.0%)** of valid snapshots from day one; they do not count as category visibility. Notice also that mentions and own-domain citations can diverge in both directions: on `2026-09-14`, `egeoagents.com` appeared in `source_domains` for the head query without E-GEO being named in the answer; conversely, in the last 8 snapshots, E-GEO was mentioned on generic queries **21/64** times while `egeoagents.com` was cited on generic queries only **7/64** times (Perplexity named E-GEO via `github.com` and third-party directories instead).

## First 8 vs last 8 valid snapshots

| Metric | First 8 valid (2026-08-05 to 2026-09-11) | Last 8 valid (2026-10-26 to 2026-12-14) | All 22 valid (2026-08-05 to 2026-12-14) |
|---|---|---|---|
| Total mentions | 23/80 (28.8%, avg 2.88/10) | 37/80 (46.3%, avg 4.63/10) | 82/220 (37.3%, avg 3.73/10) |
| Branded mentions | 16/16 (100.0%, avg 2.00/2) | 16/16 (100.0%, avg 2.00/2) | 44/44 (100.0%, avg 2.00/2) |
| Generic (non-branded) mentions | 7/64 (10.9%, avg 0.88/8) | 21/64 (32.8%, avg 2.63/8) | 38/176 (21.6%, avg 1.73/8) |
| Total `egeoagents.com` citations | 18/80 (22.5%, avg 2.25/10) | 21/80 (26.3%, avg 2.63/10) | 60/220 (27.3%, avg 2.73/10) |
| Branded `egeoagents.com` citations | 12/16 (75.0%, avg 1.50/2) | 14/16 (87.5%, avg 1.75/2) | 38/44 (86.4%, avg 1.73/2) |
| Generic `egeoagents.com` citations | 6/64 (9.4%, avg 0.75/8) | 7/64 (10.9%, avg 0.88/8) | 22/176 (12.5%, avg 1.00/8) |
| Head query mentions | 0/8 | 3/8 | 4/22 |
| Head query `egeoagents.com` citations | 0/8 | 0/8 | 2/22 |

## Per-query breakdown (last 8 valid snapshots)

Window: **2026-10-26 to 2026-12-14** (8 valid snapshots), alongside the full 22-snapshot totals for context.

| Query | Type | Mentions (last 8) | `egeoagents.com` citations (last 8) | Mentions (all 22) | `egeoagents.com` citations (all 22) |
|---|---|---|---|---|---|
| What are the best open-source generative engine optimization (GEO) tools on GitHub in 2026? | generic | 3/8 | 0/8 | 4/22 | 2/22 |
| best GEO tools 2026 | generic | 0/8 | 0/8 | 0/22 | 0/22 |
| open source AEO tools | generic | 2/8 | 0/8 | 3/22 | 1/22 |
| how to optimize content for Perplexity | generic | 0/8 | 0/8 | 0/22 | 0/22 |
| GEO tool with MCP server | generic | 0/8 | 0/8 | 0/22 | 0/22 |
| eGEOagents GitHub | branded | 8/8 | 6/8 | 22/22 | 18/22 |
| eGEOagents | branded | 8/8 | 8/8 | 22/22 | 20/22 |
| best answer engine optimization tools for developers | generic | 0/8 | 0/8 | 0/22 | 0/22 |
| open source tool to rank in ChatGPT and Perplexity | generic | 8/8 | 2/8 | 11/22 | 2/22 |
| GEO evaluation harness open source | generic | 8/8 | 5/8 | 20/22 | 17/22 |

Two generic queries now mention E-GEO consistently (`GEO evaluation harness open source` and `open source tool to rank in ChatGPT and Perplexity`, both **8/8** in the last 8 snapshots), two appear intermittently (the head query at **3/8** and `open source AEO tools` at **2/8**), and four broad/adjacent generic queries remain **0/22** on both mentions and `egeoagents.com` citations.

## What actually changed off-repo

On-repo metadata was already exhausted by 2026-08-05. After that we shipped external surfaces:

| Surface | When | Status |
|---|---|---|
| Docs site [egeoagents.com](https://egeoagents.com) | 2026-08 | live |
| [LibHunt listing](https://www.libhunt.com/r/eGEOagents) | 2026-08-09 | live, auto-approved |
| GitHub Sponsors + a $199 GEO audit | 2026-08 | live |
| [`egeo` on PyPI](https://pypi.org/project/egeo/) | 2026-08-31 | live (`pip install egeo`) |

GitHub stars moved 147 → 168 in August (194 by 2026-09-25). The head query did not move for six weeks. Stars were never the bottleneck — projects with 17–37 stars already appeared in that answer because they were in the sources Perplexity cites.

## What we still cannot claim

- **No causal proof.** This is an observational log on a single engine (`sonar`), sampled once per week. Many things changed across the repo, PyPI, `egeoagents.com`, and Perplexity's own retrieval/ranking over these months; we cannot attribute the rise in generic mentions to any single change.
- **Mentions are not own-domain citations.** Even where generic mentions rose from 7/64 to 21/64, `egeoagents.com` citations on generic queries barely moved (6/64 → 7/64), and hit **0/8** on the head query in the last 8 snapshots. Being named from GitHub or a directory is not the same as earning a citation link to your own site.
- **Single-run volatility is real.** The 2026-09-21 spike (5/10 mentions, 5/10 `egeoagents.com` citations, head query true) **regressed** the very next week (`2026-09-28`: 3/10 mentions, 3/10 citations, head query false). The head query still flips week to week (3/8 in the last 8).
- **Half the generic query set is still zero.** Four of the 8 generic queries (`best GEO tools 2026`, `how to optimize content for Perplexity`, `GEO tool with MCP server`, `best answer engine optimization tools for developers`) remain at 0/22 for both mentions and own-domain citations.
- arXiv:2511.20867 is a **preprint**, not a peer-reviewed paper. The peer-reviewed GEO anchor is Aggarwal et al., KDD 2024 ([arXiv:2311.09735](https://arxiv.org/abs/2311.09735)).
- E-GEO consumes MCP servers as a **client**. It is not an MCP server (which also helps explain 0/22 on `GEO tool with MCP server`).
- Indexation, crawl, and citation are different events. We do not claim Google or Perplexity will index or cite a URL because we asked.

## Method, so you can repeat it

1. Freeze 8–10 queries. Do not edit them week to week.
2. Ask the same engine. Record mention yes/no, competitors named, and **cited domains** — and track mentions separately from own-domain citations.
3. Discard and flag invalid runs (API errors or empty answers) instead of recording zeros.
4. Treat cited domains as the distribution list. In this category that was `github.com`, LibHunt, directories, and dated comparison pages.
5. Do not read a branded hit as a category win, and re-run a one-week spike before acting on it.

To reproduce the tables on this page from a directory of weekly JSON snapshots, run `python3 scripts/case_study_stats.py <measurements-dir>`. The playbook distilled from this log is in [How to get cited by Perplexity](/guides/rank-in-perplexity/). The research lineage is on [/research/](/research/).

## Next measurement

The next weekly snapshot is **2026-12-21**. Across the last 8 valid snapshots, generic mentions have held at **2/8–3/8** (total mentions **4/10–5/10**, always including 2/2 branded), while generic `egeoagents.com` citations remain **0/8–2/8** (total `egeoagents.com` citations **2/10–3/10**). Moving from third-party mentions to direct own-domain citations — and moving any of the four 0/22 generic queries — remains open work.

---

**In short:** across 22 valid weekly Perplexity snapshots (`2026-08-05` to `2026-12-14`), generic mentions of E-GEO tripled from the first 8 to the last 8 runs (**7/64 → 21/64**), while direct `egeoagents.com` citations on generic queries stayed flat (**6/64 → 7/64**). Perplexity increasingly names the project through GitHub and third-party listings without citing our own domain. [Install `egeo`](https://pypi.org/project/egeo/) or read the [source](https://github.com/mverab/eGEOagents).
