> **Superseded (2026-12-25). Do not post.** This 2026 open-source launch draft breaks the project's current rules:
> aggregate scores, point estimates and unbacked claims. Use [`hosted-app/`](hosted-app/README.md) instead.

# r/MachineLearning Launch Draft

## Title

[P] E-GEO: Open-source Generative Engine Optimization toolkit based on published research

## Post Body

Hi r/MachineLearning,

I'm sharing E-GEO, an open-source toolkit for optimizing content for AI-powered search engines (ChatGPT, Perplexity, Claude, Gemini).

## What is GEO?

**Generative Engine Optimization (GEO)** is optimizing content for how LLMs perceive, understand, and recommend content—similar to how SEO optimizes for traditional search engines.

## The Research

E-GEO is based on published research identifying 10 universal features that improve AI-engine rankings:

> "E-GEO: Optimizing Content for Generative Engines" - arXiv:2511.20867

Key findings:
- One universal GEO strategy outperforms 15 common tactics
- Competitive framing has highest initial impact (+0.71 rank improvement)
- Optimized prompts converge to similar patterns

## The Toolkit

E-GEO implements the research as 4 specialized AI agents:

```bash
/geo https://yoursite.com
```

1. **geo-analyzer** - Extracts content, scores GEO signals
2. **geo-ranker** - Simulates AI-engine ranking
3. **geo-rewriter** - Optimizes content (preserves brand voice)
4. **geo-indexer** - Generates schema markup

## Results

- +25 point average score improvement (45 → 70)
- Estimated +2-3 ranking positions in AI engines
- 3x faster than manual optimization

## Open Source

- MIT License
- Works with Claude Code
- No fabrication policy (no fake stats/testimonials)

GitHub: https://github.com/mverab/eGEOagents

## Discussion

I'm interested in:
- Is GEO a legitimate research area?
- How do you optimize for LLMs?
- Will GEO complement or replace SEO?

---

## Subreddit Options

Primary: r/MachineLearning
Secondary: r/MachineLearningNews, r/artificial, r/SEO, r/SideProject

## Notes

- Follow subreddit rules (include [P] for project)
- Focus on research and methodology
- Avoid overt marketing language
- Engage with comments
