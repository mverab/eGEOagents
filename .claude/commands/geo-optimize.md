---
name: geo:optimize
description: Optimize a local content file for GEO without full audit
arguments:
  - name: file
    description: Path to content file to optimize
    required: true
  - name: format
    description: Output format (markdown or html, default is markdown)
    required: false
---

# /geo:optimize Command

Quick optimization of local content files.

## Workflow

0. **Validate MCPs** - Run `validation-doctor`; if missing, provide setup snippets
1. **Frontmatter Extraction** - If the input file contains frontmatter (YAML block between `---` or TOML block between `+++`), extract and preserve this block completely. Do not pass the frontmatter to the analyzer or rewriter agents. Only pass the content body.
2. **Analyze** - Read and score the content body (source of truth)
3. **Rewrite** - Apply GEO optimization to the content body based on analyzer output
4. **Fidelity check** - Check the rewritten body against the original body (see below). A rewrite that still fails after one repair attempt goes to `geo-output/rejected/`, not `optimized/`.
5. **Schema** - Generate appropriate markup based on analyzer output
6. **Reassemble & Export** - Output the optimized version to the `geo-output/optimized/` directory:
   - **markdown**: Reassemble the file by prepending the original, unmodified frontmatter to the optimized content body. Save as `[name].md`.
   - **html**: Convert the optimized content body to HTML (preserving all headers, tables, lists, and formatting). Insert the original frontmatter properties into appropriate HTML metadata tags (`<meta>` or structured header) inside a clean, modern HTML document template. Save as `[name].html`.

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

- Optimized content (with frontmatter preserved or converted to HTML metadata)
- Schema markup if applicable
- Change summary (what changed and why) and the fidelity result; no score or ranking estimates

## Example Usage

```
/geo:optimize ./content/homepage.md
/geo:optimize ./content/homepage.md html
/geo:optimize ./blog/new-post.md markdown
```
