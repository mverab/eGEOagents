---
title: Research Behind E-GEO
description: The research lineage of E-GEO — the Princeton KDD 2024 GEO study, the E-GEO paper (NeurIPS 2026, arXiv:2511.20867), and how the findings map to code.
head:
  - tag: script
    attrs:
      type: application/ld+json
    content: |
      {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": "Research Behind E-GEO",
        "description": "The research lineage of E-GEO: the Princeton KDD 2024 GEO study, the E-GEO paper (NeurIPS 2026), and how findings map to the toolkit's code.",
        "url": "https://egeoagents.com/research/",
        "datePublished": "2026-08-11",
        "dateModified": "2026-12-24",
        "author": {"@type": "Person", "name": "Miguel Vera", "sameAs": ["https://github.com/mverab"]}
      }
---

E-GEO is research-grounded in a specific, verifiable way. This page states exactly what the research says, what status each paper has, and where each finding lands in code.

## The lineage

### 1. Princeton GEO study — the foundation

[Generative Engine Optimization](https://arxiv.org/abs/2311.09735) (Aggarwal et al., **KDD 2024** — a peer-reviewed venue) defined the field: it showed that specific, measurable content changes (adding citations, statistics, authoritative phrasing) shift how generative engines select and rank sources, with visibility improvements measurable against baselines. Every GEO tool, including this one, builds on it.

### 2. E-GEO paper — the e-commerce testbed

[*E-GEO: A Testbed for Generative Engine Optimization in E-Commerce*](https://arxiv.org/abs/2511.20867) by Bagga, Farias, Korkotashvili, Peng and Wu (arXiv:2511.20867) extends that line with an applied focus. It was accepted at **NeurIPS 2026** (Evaluations & Datasets track), a peer-reviewed venue.

The paper rewrites Amazon listings for 13,746 shopping queries and measures how far each listing moves in the ranking of five LLM re-rankers (GPT-5, Claude Sonnet 4.5, Gemini 3 Flash Preview, DeepSeek V3.2 and Llama 4 Maverick), used as stand-ins for shopping assistants. What it reports:

1. **Hand-written GEO heuristics are unreliable.** Of 15 heuristic prompts, only four matched or modestly beat a one-line "optimize my description" prompt; the other eleven did worse, several substantially.
2. **Optimization beats heuristics.** A prompt meta-optimizer outperformed all 15 by a substantial margin, and its prompts transferred to the two engines held out of training (GPT-5 and Claude).
3. **Optimized prompts converge on one playbook:** a ranking objective pursued through query-aligned, keyword-rich, scannably structured prose that keeps the original facts.
4. **The gains are not manipulation.** The authors attacked the setup with injected instructions, fabricated evidence and superlatives; under a simple in-prompt defense, GEO gains reflect genuine content improvement.

**Which version the code follows.** E-GEO's ten features are the ones the paper's first version (v1, November 2025) found in its optimized prompts: ranking emphasis, user intent, competitiveness, reviews and ratings, a compelling narrative, authoritativeness, USPs, urgency, scannability and factuality. That version used a single GPT-4o re-ranker, and its *competitive* prompt was the best of the 15 heuristics (+0.71 positions). The NeurIPS version scores a revised list (search-engine goal, user intent, keywords and synonyms, opening summary, section headings, scannable bullets, use cases, FAQ, no keyword stuffing, factuality), and across five engines the competitive prompt gained +0.03. Both lists describe the rewriting prompts, not measured traits of pages that AI engines rank higher.

## From paper to code

| Research finding | Where it lives in E-GEO |
|---|---|
| 10 GEO features (paper v1) | `GEO_FEATURES` in `egeo/agents.py` — the analyzer's scoring checklist ([explained](/concepts/geo-features/)) |
| Optimization beats hand-written heuristics | `egeo optimize-prompts` meta-optimizes the rewriter prompt; the rewriter applies all features in one pass |
| Rank change as the metric | Ranker stage: simulates the ranking against competitors (low confidence); the [evaluation harness](/docs/evaluation/) reports `avg_rank_improvement` |
| Gains must not be manipulation | [Fidelity gate](/docs/cli/): a rewrite that drops links or numbers, or adds claims or urgency, is rejected |
| Measurable, not vibes | [Reproducible evaluation harness](/docs/evaluation/) — offline, deterministic, runs in CI |

## Honest limitations

- The evaluation harness measures an **LLM-ranker proxy**, not real engine rankings. It tells you the rewrite moved in the right direction; it cannot prove ChatGPT will cite you. [Full disclosure in the evaluation docs](/docs/evaluation/).
- Engine behavior changes constantly. Findings are snapshots; that is why E-GEO ships a [continuous loop](/docs/geo-loop/) instead of a one-time fix.
- The E-GEO paper measures LLM re-rankers on Amazon listings, not live ChatGPT, Perplexity or Gemini answers, and the toolkit's feature list follows the paper's first version, not the NeurIPS one.

## Why publish this page at all

Because a GEO tool whose own claims can't be traced to sources is selling the exact disease it claims to cure. Every claim on this site links to its ground truth — code, paper, or measured data — and the [comparison pages](/compare/geo-tools-2026/) credit competitors' real strengths, including the one with more stars than us.

The measurement log of applying that rule to E-GEO itself is the [visibility case study](/case-study/) (weekly Perplexity snapshots from 2026-08-05; head query still false).

---

**In short:** E-GEO stands on two peer-reviewed papers — the Princeton GEO study (KDD 2024) and the E-GEO testbed by Bagga et al. (NeurIPS 2026, arXiv:2511.20867) — and every finding maps to a specific, inspectable part of the codebase. Verify, don't trust: [github.com/mverab/eGEOagents](https://github.com/mverab/eGEOagents).
