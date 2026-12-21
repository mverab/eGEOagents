---
name: content-scoring
description: Score content against the 10 GEO criteria with evidence and prioritized fixes. Use when users ask to score, rate, evaluate, or estimate ranking strength.
---

# Content Scoring Skill

When scoring content for GEO optimization:

## The 10 GEO Criteria

Score each criterion 0-10. These are heuristics, not a ranking prediction: report each one on
its own and never sum them into an overall score.

| # | Criterion | What to Look For |
|---|-----------|------------------|
| 1 | **Ranking Emphasis** | A plain statement of who or what the page is best for ("Best for …"); existing superlatives are evidence, never a recommendation |
| 2 | **User Intent** | Direct answers, addresses specific needs, solves problems |
| 3 | **Competitive Diff** | Differentiators the page states as verifiable facts |
| 4 | **Social Proof** | Stats, testimonials, reviews, customer counts, ratings |
| 5 | **Narrative** | Clear flow from features to benefits |
| 6 | **Authority** | Verifiable specifics: credentials, sources, dates, measured results |
| 7 | **USPs** | Clear unique value, what makes it special |
| 8 | **Urgency** | Real deadlines, end dates, versions or update dates already on the page |
| 9 | **Scannable** | Headers, bullets, short paragraphs, clear structure |
| 10 | **Factual** | Verifiable claims, specific numbers, accurate info |

## Scoring Guide

- **0-2**: Missing or severely lacking
- **3-4**: Present but weak
- **5-6**: Adequate, room for improvement
- **7-8**: Good, minor improvements possible
- **9-10**: Excellent, near optimal

A low urgency score is normal: most pages have no time-sensitive content. Do not list it as a
priority.

## Output Format

```
┌─────────────────────────────────────────────────────────────┐
│  📊 GEO SIGNALS (heuristic, not a ranking prediction)       │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Signals detected (5+): 7 of 10                             │
│                                                             │
│  BREAKDOWN (0-10 each, never summed)                        │
│  ─────────                                                  │
│  1. Ranking Emphasis    ████████░░  8/10                    │
│  2. User Intent         ██████████  10/10                   │
│  3. Competitive Diff    ████░░░░░░  4/10                    │
│  4. Social Proof        ██░░░░░░░░  2/10  ⚠️ Priority       │
│  5. Narrative           ██████░░░░  6/10                    │
│  6. Authority           ████████░░  8/10                    │
│  7. USPs                ██████░░░░  6/10                    │
│  8. Urgency             ░░░░░░░░░░  0/10                    │
│  9. Scannable           ████████░░  8/10                    │
│  10. Factual            ██████████  10/10                   │
│                                                             │
│  TOP PRIORITIES                                             │
│  ──────────────                                             │
│  1. Add real social proof, if you have it (dated figures)   │
│  2. Make the stated differentiators explicit                │
│  3. Open with a direct answer to the target query           │
│                                                             │
│  EVIDENCE                                                   │
│  ────────                                                   │
│  ✓ Good: "Best for small support teams" (ranking emphasis)  │
│  ✗ Missing: No customer testimonials (social proof)         │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Rules
- Always show evidence from the actual content
- Prioritize fixes that use facts already on the page
- Be specific about what's missing and how to fix it
- Never recommend superlatives or claims the page cannot back, invented advantages, or urgency the page does not show
- Never compute an overall score or estimate points gained
