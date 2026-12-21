---
name: geo
description: Full GEO optimization pipeline - analyze, rank, rewrite, and generate schema for any URL or content
arguments:
  - name: target
    description: URL to optimize or path to local file
    required: true
---

# /geo Command

Execute full GEO optimization pipeline.

## Workflow

0. **Validate MCPs** - Run `validation-doctor`; if missing, provide setup snippets
1. **Frontmatter Extraction** - If the target is a local file containing frontmatter (YAML/TOML blocks), extract and preserve it completely unchanged. Only pass the remaining body content to the analyzer and rewriter.
2. **Analyze** - Extract and score current content body (source of truth)
3. **Rank** - Simulate baseline AI-engine ranking based on analyzer output
4. **Rewrite** - Optimize content using analyzer findings. If the target was a local file with frontmatter, prepend the original unmodified frontmatter block to the optimized content body when saving.
5. **Fidelity check** - Check the rewrite against the original (see below)
6. **Index** - Generate schema markup using analyzer findings
7. **Report** - Compile results using analyzer output + validation status + fidelity result

## Execution

```
Analyzing: $ARGUMENTS.target

Step 0/8: MCP Validation
→ Running validation-doctor...

Step 1/8: Frontmatter Extraction
→ Extracting and preserving frontmatter if present...

Step 2/8: Content Analysis
→ Delegating to geo-analyzer...

Step 3/8: Ranking Simulation
→ Delegating to geo-ranker...

Step 4/8: Content Optimization
→ Delegating to geo-rewriter...

Step 5/8: Fidelity Check
→ Running egeo.fidelity.check_fidelity...

Step 6/8: Schema Generation
→ Delegating to geo-indexer...

Step 7/8: Report Compilation
→ Generating final report...
```

## Fidelity Check

Run the deterministic fidelity gate the `egeo` CLI uses, on the original body and the rewritten
body (both without frontmatter). Save them to temporary files first, then:

```bash
python -c "import sys; from egeo.fidelity import check_fidelity as c; r = c(open(sys.argv[1], encoding='utf-8').read(), open(sys.argv[2], encoding='utf-8').read()); print('passed' if r.passed else '\n'.join(r.violations)); sys.exit(0 if r.passed else 1)" original-body.md rewritten-body.md
```

- **Passed:** save the rewrite to `geo-output/optimized/`.
- **Failed:** send the violations back to `geo-rewriter` for one repair attempt and check again. If it still fails, save it to `geo-output/rejected/` instead of `optimized/`, and list the violations in the report.
- **`egeo` not installed** (`ModuleNotFoundError`): save to `optimized/`, and write "Fidelity: not checked (pip install egeo)" in the report. Do not claim the rewrite is faithful.

## Output

Save results to `geo-output/` folder:
- `report.md` - Executive summary: signals per feature (no total), fidelity result, simulated rank (low confidence)
- `analysis.json` - Raw analysis data
- `optimized/[name].[ext]` - Rewritten content that passed the fidelity check (`.md` or `.html` depending on format)
- `rejected/[name].[ext]` - A rewrite that failed the fidelity check after one repair attempt
- `schema/[name].json` - JSON-LD markup
- `checklist.md` - Implementation steps

## Example Usage

```
/geo https://mysite.com/pricing
/geo ./content/landing-page.md
/geo https://competitor.com/product (analyze only, suggest how to beat)
```
