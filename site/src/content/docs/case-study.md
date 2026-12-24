---
title: We Measured Our Own AI-Search Invisibility
description: Twenty-two valid Perplexity snapshots across 20 calendar weeks (2026-08-05 to 2026-12-14) on an open-source GEO tool — generic mentions doubled to tripled depending on the window (2.1x by ISO week, 3.0x by run), while own-domain citations stayed nearly flat (slightly up by run, down by ISO week). What moved, what did not, and what we still cannot claim.
head:
  - tag: script
    attrs:
      type: application/ld+json
    content: |
      {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": "We Measured Our Own AI-Search Invisibility",
        "description": "Perplexity measurements of E-GEO from 2026-08-05 to 2026-12-14 (22 valid snapshots across 20 ISO calendar weeks; 1 invalid discarded): generic mentions rose from 7/64 to 21/64 (3.0x) comparing the first 8 vs last 8 valid runs, and from 10/64 to 21/64 (2.1x) keeping the latest valid run per ISO week, while egeoagents.com citations stayed nearly flat — up slightly by run (6/64 to 7/64 generic; 18/80 to 21/80 total) and down by ISO week (10/64 to 7/64 generic; 24/80 to 21/80 total).",
        "url": "https://egeoagents.com/case-study/",
        "datePublished": "2026-08-31",
        "dateModified": "2026-12-18",
        "author": {"@type": "Person", "name": "Miguel Vera", "sameAs": ["https://github.com/mverab"]}
      }
---

**Last verified: 2026-12-18.** Twenty-two valid snapshots across **20 calendar weeks** from **2026-08-05 to 2026-12-14** (one more, `2026-09-07`, discarded as invalid; two August ISO weeks — `2026-W32` and `2026-W33` — have two valid runs each). Same 10 queries. Same model (`sonar`). Observational, single-engine, mostly weekly (with two double-sampled weeks in August) — this does not prove causality and is not a ranking guarantee.

**The headline after 22 valid snapshots across 20 calendar weeks: generic mentions doubled to tripled depending on the window, while own-domain (`egeoagents.com`) citations stayed nearly flat — up slightly by run (6/64 → 7/64 generic; 18/80 → 21/80 total) and down by ISO week (10/64 → 7/64 generic; 24/80 → 21/80 total).** Because two August weeks contain two valid runs each, we report both window definitions:

- **By execution runs (first 8 valid runs vs last 8 valid runs):** comparing `2026-08-05` to `2026-09-11` (8 runs across **6 ISO weeks**) against `2026-10-26` to `2026-12-14` (8 runs across **8 ISO weeks**), generic (non-branded) mentions tripled (**3.0×**) from **7/64 (10.9%, avg 0.88/8)** to **21/64 (32.8%, avg 2.63/8)**, while generic `egeoagents.com` citations moved from **6/64 (9.4%, avg 0.75/8)** to **7/64 (10.9%, avg 0.88/8)**. Across all 10 queries (branded + generic), total mentions rose from **23/80 (28.8%, avg 2.88/10)** to **37/80 (46.3%, avg 4.63/10)**, while total `egeoagents.com` citations moved from **18/80 (22.5%, avg 2.25/10)** to **21/80 (26.3%, avg 2.63/10)**.
- **By ISO calendar week (sensitivity check: latest valid run per ISO week):** deduplicating to 20 ISO weeks (`2026-08-09` to `2026-12-14`, dropping `2026-08-05` and `2026-08-10`) and comparing the first 8 ISO weeks (`2026-08-09` to `2026-09-21`) against the last 8 ISO weeks (`2026-10-26` to `2026-12-14`), generic mentions rose **2.1×** from **10/64 (15.6%, avg 1.25/8)** to **21/64 (32.8%, avg 2.63/8)**, while generic `egeoagents.com` citations moved down from **10/64 (15.6%, avg 1.25/8)** to **7/64 (10.9%, avg 0.88/8)**. Across all 10 queries, total mentions rose from **26/80 (32.5%, avg 3.25/10)** to **37/80 (46.3%, avg 4.63/10)**, while total `egeoagents.com` citations moved from **24/80 (30.0%, avg 3.00/10)** to **21/80 (26.3%, avg 2.63/10)**.

E-GEO is an open-source GEO/AEO toolkit. After optimizing the repo metadata (topics, description, README), E-GEO still did not appear when Perplexity was asked the category head query: *What are the best open-source generative engine optimization (GEO) tools on GitHub in 2026?* That query was **false** on the first 8 valid runs (`0/8`; `1/8` in the first 8 ISO weeks), first turned **true** on **2026-09-21**, regressed the next week (`2026-09-28`), and has been mentioned in **4/22** valid runs (**4/20** ISO weeks) overall — **3/8** in the last 8 runs / ISO weeks, with **0/8** `egeoagents.com` citations in that window (**2/22** runs / **2/20** ISO weeks overall). This page is the measurement log, not a success story.

## What we measured

A fixed set of 10 queries via Perplexity Sonar (`sonar`), run roughly weekly (**22 valid runs across 20 ISO calendar weeks**, with two valid runs in `2026-W32` and two in `2026-W33`). Every Perplexity count, percentage, average, ratio, and domain co-occurrence figure in the tables and summaries below is generated directly from the raw JSON snapshots by `scripts/case_study_stats.py` (the external launch dates listed later under *What actually changed off-repo* are manual project changelog notes, not fields in the JSON files). We track two distinct signals and never conflate them:

- **Mention** (`egeo_mentioned=true`): the answer text names E-GEO / eGEOagents.
- **Own-domain citation**: `egeoagents.com` appears in the answer's `source_domains`.

The 10 queries split into **2 branded queries** (`eGEOagents`, `eGEOagents GitHub`) and **8 generic (non-branded) queries**. Branded hits are reported separately and are never counted as category wins.

**Invalidity criterion:** a snapshot is excluded from aggregates if it cannot be decoded as UTF-8 or parsed as a JSON object, lacks a valid ISO date (`YYYY-MM-DD`), sets `invalid=true` (or a non-boolean `invalid` flag) or a top-level `error`, does not contain the exact fixed 10-query set without duplicates, or contains any query result with an `error` field, a missing/non-boolean `egeo_mentioned`, a missing/non-list `source_domains` (or non-string domain entry), or missing/empty answer evidence (`answer_chars` must be an integer `> 0`, or a non-empty `answer`/`response`/`text` string when `answer_chars` is absent). Under this rule, **1 of 23 files (`2026-09-07`) is excluded**: all 10 queries returned empty answers (`answer_chars = 0`, API failure).

| Date | ISO week | Mentions (total) | Branded mentions | Generic mentions | `egeoagents.com` citations (total) | Generic `egeoagents.com` citations | Head query (M / C) | Generic mentioned queries |
|---|---|---|---|---|---|---|---|---|
| 2026-08-05 | 2026-W32 | 2/10 | 2/2 | 0/8 | 0/10 | 0/8 | false / false | none |
| 2026-08-09 | 2026-W32 | 2/10 | 2/2 | 0/8 | 0/10 | 0/8 | false / false | none |
| 2026-08-10 | 2026-W33 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-08-11 | 2026-W33 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-08-17 | 2026-W34 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-08-24 | 2026-W35 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-08-31 | 2026-W36 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-09-07 | 2026-W37 | — | — | — | — | — | — | **discarded (invalid)**: all 10 queries returned empty answers (`answer_chars = 0`, API failure) |
| 2026-09-11 | 2026-W37 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-09-14 | 2026-W38 | 3/10 | 2/2 | 1/8 | 4/10 | 2/8 | false / true | `GEO evaluation harness open source` |
| 2026-09-21 | 2026-W39 | 5/10 | 2/2 | 3/8 | 5/10 | 3/8 | true / true | head query, `open source AEO tools`, `GEO evaluation harness open source` |
| 2026-09-28 | 2026-W40 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-10-05 | 2026-W41 | 3/10 | 2/2 | 1/8 | 3/10 | 1/8 | false / false | `GEO evaluation harness open source` |
| 2026-10-12 | 2026-W42 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-10-19 | 2026-W43 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-10-26 | 2026-W44 | 5/10 | 2/2 | 3/8 | 3/10 | 1/8 | true / false | head query, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-02 | 2026-W45 | 5/10 | 2/2 | 3/8 | 3/10 | 1/8 | true / false | head query, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-09 | 2026-W46 | 4/10 | 2/2 | 2/8 | 3/10 | 1/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-16 | 2026-W47 | 4/10 | 2/2 | 2/8 | 2/10 | 0/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-23 | 2026-W48 | 5/10 | 2/2 | 3/8 | 3/10 | 1/8 | false / false | `open source AEO tools`, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-11-30 | 2026-W49 | 4/10 | 2/2 | 2/8 | 2/10 | 0/8 | false / false | `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-12-07 | 2026-W50 | 5/10 | 2/2 | 3/8 | 3/10 | 2/8 | false / false | `open source AEO tools`, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |
| 2026-12-14 | 2026-W51 | 5/10 | 2/2 | 3/8 | 2/10 | 1/8 | true / false | head query, `open source tool to rank in ChatGPT and Perplexity`, `GEO evaluation harness open source` |

Both branded queries (`eGEOagents`, `eGEOagents GitHub`) were mentioned in **22/22 valid snapshots** — equivalent to **44/44 (100.0%)** branded query responses (**20/20** ISO weeks; **40/40** responses) from day one; they do not count as category visibility.

Notice also that mentions and own-domain citations can diverge in both directions: on `2026-09-14`, `egeoagents.com` appeared in `source_domains` for the head query without E-GEO being named in the answer; conversely, in the last 8 snapshots, E-GEO was mentioned on generic queries **21/64** times while `egeoagents.com` appeared in `source_domains` on generic queries only **7/64** times. That leaves **14** generic responses in the last 8 snapshots (**17** across all 22 valid runs / 20 ISO weeks) where E-GEO was mentioned without an `egeoagents.com` citation. In those responses, `github.com` co-occurred in `source_domains` **14/14 (100.0%)** times in the last 8 snapshots (**17/17, 100.0%** overall), alongside domains such as `elmohq.com` (**7/14**; **9/17** overall), `ansvisor.com` (**6/14**; **7/17** overall), `cloro.dev` (**4/14**; **4/17** overall), and `libhunt.com` (**2/14**; **4/17** overall). Because the JSON snapshots store `source_domains` and a boolean mention flag — not the answer text or claim-to-source links — this co-occurrence is a verifiable observation, not proof of which source caused Perplexity to mention E-GEO.

## First 8 vs last 8 valid runs (by execution window)

Comparing the first 8 valid runs (`2026-08-05` to `2026-09-11`, covering **6 ISO calendar weeks** because `2026-W32` and `2026-W33` were sampled twice) against the last 8 valid runs (`2026-10-26` to `2026-12-14`, covering **8 ISO calendar weeks**):

| Metric | First 8 valid runs (2026-08-05 to 2026-09-11; 6 ISO weeks) | Last 8 valid runs (2026-10-26 to 2026-12-14; 8 ISO weeks) | All 22 valid runs (2026-08-05 to 2026-12-14; 20 ISO weeks) |
|---|---|---|---|
| Total mentions | 23/80 (28.8%, avg 2.88/10) | 37/80 (46.3%, avg 4.63/10) | 82/220 (37.3%, avg 3.73/10) |
| Branded mentions | 16/16 (100.0%, avg 2.00/2) | 16/16 (100.0%, avg 2.00/2) | 44/44 (100.0%, avg 2.00/2) |
| Generic (non-branded) mentions | 7/64 (10.9%, avg 0.88/8) | 21/64 (32.8%, avg 2.63/8) | 38/176 (21.6%, avg 1.73/8) |
| Total `egeoagents.com` citations | 18/80 (22.5%, avg 2.25/10) | 21/80 (26.3%, avg 2.63/10) | 60/220 (27.3%, avg 2.73/10) |
| Branded `egeoagents.com` citations | 12/16 (75.0%, avg 1.50/2) | 14/16 (87.5%, avg 1.75/2) | 38/44 (86.4%, avg 1.73/2) |
| Generic `egeoagents.com` citations | 6/64 (9.4%, avg 0.75/8) | 7/64 (10.9%, avg 0.88/8) | 22/176 (12.5%, avg 1.00/8) |
| Head query mentions | 0/8 | 3/8 | 4/22 |
| Head query `egeoagents.com` citations | 0/8 | 0/8 | 2/22 |
| Generic mentions ratio (last / first) | — | 3.0x | — |

## Sensitivity check: first 8 vs last 8 ISO calendar weeks

To remove the double-sampling weight in `2026-W32` and `2026-W33`, `--mode iso-week` keeps exactly **one valid snapshot per ISO calendar week** using the deterministic rule **latest valid snapshot in each ISO week** (excluding `2026-08-05`, superseded by `2026-08-09` in `2026-W32`, and `2026-08-10`, superseded by `2026-08-11` in `2026-W33`). That leaves **20 consecutive ISO weeks** (`2026-08-09` to `2026-12-14`):

| Metric | First 8 ISO weeks (2026-08-09 to 2026-09-21) | Last 8 ISO weeks (2026-10-26 to 2026-12-14) | All 20 ISO weeks (2026-08-09 to 2026-12-14) |
|---|---|---|---|
| Total mentions | 26/80 (32.5%, avg 3.25/10) | 37/80 (46.3%, avg 4.63/10) | 77/200 (38.5%, avg 3.85/10) |
| Branded mentions | 16/16 (100.0%, avg 2.00/2) | 16/16 (100.0%, avg 2.00/2) | 40/40 (100.0%, avg 2.00/2) |
| Generic (non-branded) mentions | 10/64 (15.6%, avg 1.25/8) | 21/64 (32.8%, avg 2.63/8) | 37/160 (23.1%, avg 1.85/8) |
| Total `egeoagents.com` citations | 24/80 (30.0%, avg 3.00/10) | 21/80 (26.3%, avg 2.63/10) | 57/200 (28.5%, avg 2.85/10) |
| Branded `egeoagents.com` citations | 14/16 (87.5%, avg 1.75/2) | 14/16 (87.5%, avg 1.75/2) | 36/40 (90.0%, avg 1.80/2) |
| Generic `egeoagents.com` citations | 10/64 (15.6%, avg 1.25/8) | 7/64 (10.9%, avg 0.88/8) | 21/160 (13.1%, avg 1.05/8) |
| Head query mentions | 1/8 | 3/8 | 4/20 |
| Head query `egeoagents.com` citations | 2/8 | 0/8 | 2/20 |
| Generic mentions ratio (last / first) | — | 2.1x | — |

Both window definitions agree on the qualitative divergence: generic mentions increased substantially (**3.0×** by run window, **2.1×** by ISO-week window), while direct `egeoagents.com` citations stayed nearly flat — up slightly by run (**6/64 → 7/64** generic; **18/80 → 21/80** total) and down by ISO week (**10/64 → 7/64** generic; **24/80 → 21/80** total).

## Per-query breakdown (last 8 valid runs / ISO weeks)

Window: **2026-10-26 to 2026-12-14** (identical across both modes: 8 valid runs / 8 ISO weeks), alongside the full 22-run totals for context (`--mode iso-week` yields the same last-8 column and 20-week totals).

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

Two generic queries now mention E-GEO consistently (`GEO evaluation harness open source` and `open source tool to rank in ChatGPT and Perplexity`, both **8/8** in the last 8 snapshots), two appear intermittently (the head query at **3/8** and `open source AEO tools` at **2/8**), and four broad/adjacent generic queries remain **0/22** (**0/20** ISO weeks) on both mentions and `egeoagents.com` citations.

## What actually changed off-repo

The table below is a **manual project changelog** of external surfaces shipped after on-repo metadata work was completed on `2026-08-05` — these launch milestones are not recorded in the Perplexity JSON snapshots:

| Surface | When | Status |
|---|---|---|
| Docs site [egeoagents.com](https://egeoagents.com) | 2026-08 | live |
| [LibHunt listing](https://www.libhunt.com/r/eGEOagents) | 2026-08-09 | live, auto-approved |
| GitHub Sponsors + paid GEO audit | 2026-08 | live |
| [`egeo` on PyPI](https://pypi.org/project/egeo/) | 2026-08-31 | live (`pip install egeo`) |

The head query remained `false` across the first 8 valid runs (`2026-08-05` to `2026-09-11`, 6 ISO weeks) and first turned `true` on `2026-09-21`. Whether these external listings, repository popularity signals (such as GitHub stars, which are not logged in these JSON snapshots), or Perplexity's own retrieval changes drove the later generic mentions is an **untested hypothesis** — this observational log cannot separate those factors.

## What we still cannot claim

- **No causal proof.** This is an observational log on a single engine (`sonar`), spanning 22 valid runs across 20 ISO weeks (mostly weekly, with two double-sampled weeks in August). Many things changed across the repo, PyPI, `egeoagents.com`, third-party listings, and Perplexity's own retrieval/ranking over these months; we cannot attribute the rise in generic mentions to any single change.
- **Mentions are not own-domain citations — and domain co-occurrence is not source attribution.** Even where generic mentions rose from `7/64` to `21/64` by run (`10/64` to `21/64` by ISO week), `egeoagents.com` citations stayed nearly flat — up slightly by run (`6/64 → 7/64` generic; `18/80 → 21/80` total) and down by ISO week (`10/64 → 7/64` generic; `24/80 → 21/80` total) — and hit **0/8** on the head query in the last 8 snapshots. Although `github.com` co-occurred in `source_domains` on **14/14** un-cited generic mentions in the last 8 snapshots (**17/17** overall), the JSON snapshots do not capture answer text or claim-to-source links and cannot prove which source produced each mention.
- **Single-run volatility is real.** The `2026-09-21` spike (5/10 mentions, 5/10 `egeoagents.com` citations, head query `true`) **regressed** the very next week (`2026-09-28`: 3/10 mentions, 3/10 citations, head query `false`). The head query still flips week to week (`3/8` in the last 8).
- **Half the generic query set is still zero.** Four of the 8 generic queries (`best GEO tools 2026`, `how to optimize content for Perplexity`, `GEO tool with MCP server`, `best answer engine optimization tools for developers`) remain at **0/22** valid runs (**0/20** ISO weeks) for both mentions and own-domain citations.
- **The research does not cover this setting.** The E-GEO paper (Bagga et al., NeurIPS 2026; [arXiv:2511.20867](https://arxiv.org/abs/2511.20867)) measures LLM re-rankers on Amazon product listings, not Perplexity answers about software tools.
- **Product-scope hypothesis for MCP:** E-GEO consumes MCP servers as a **client** rather than shipping an MCP server. Whether that scope accounts for the `0/22` result on `GEO tool with MCP server` is a working hypothesis, not something these snapshots can prove.
- Indexation, crawl, and citation are different events. We do not claim Google or Perplexity will index or cite a URL because we asked.

## Method, so you can repeat it

1. Freeze 8–10 queries. Do not edit them week to week.
2. Ask the same engine on a consistent schedule (and if any week is sampled more than once, publish an ISO-week deduplicated sensitivity check alongside the run-level table). Record mention yes/no, competitors named, and **cited domains** — and track mentions separately from own-domain citations.
3. Discard and flag invalid runs (malformed/unreadable files, API errors, missing/duplicate queries, invalid field types, or empty answers) instead of recording zeros.
4. Inspect co-occurring `source_domains` as candidate distribution surfaces to test as hypotheses — remembering that domain co-occurrence does not prove source attribution without claim-level text logs.
5. Do not read a branded hit as a category win, and re-run a one-week spike before acting on it.

To reproduce both tables on this page from a directory of JSON snapshots, run:

- `python3 scripts/case_study_stats.py <measurements-dir> --mode runs`
- `python3 scripts/case_study_stats.py <measurements-dir> --mode iso-week`

The playbook distilled from this log is in [How to get cited by Perplexity](/guides/rank-in-perplexity/). The research lineage is on [/research/](/research/).

## Next measurement

The next scheduled snapshot is **2026-12-21**. Across the last 8 valid runs / ISO weeks, generic mentions have held at **2/8–3/8** (total mentions **4/10–5/10**, always including 2/2 branded), while generic `egeoagents.com` citations remain **0/8–2/8** (total `egeoagents.com` citations **2/10–3/10**). Closing the gap between generic mentions without own-domain citations and direct `egeoagents.com` citations — and moving any of the four 0/22 generic queries — remains open work.

---

**In short:** across 22 valid Perplexity snapshots spanning 20 calendar weeks (`2026-08-05` to `2026-12-14`; 1 invalid excluded), generic mentions of E-GEO tripled across run windows (**7/64 → 21/64**, 3.0×) and more than doubled in the one-per-ISO-week sensitivity check (**10/64 → 21/64**, 2.1×), while direct `egeoagents.com` citations stayed nearly flat — up slightly by run (**6/64 → 7/64** generic; **18/80 → 21/80** total) and down by ISO week (**10/64 → 7/64** generic; **24/80 → 21/80** total). In all **14/14** generic mentions without an own-domain citation during the last 8 snapshots, `github.com` co-occurred in `source_domains` — though these logs do not prove source attribution. [Install `egeo`](https://pypi.org/project/egeo/) or read the [source](https://github.com/mverab/eGEOagents).
