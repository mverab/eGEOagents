"""The standalone ``egeo`` command-line interface.

Runtime-agnostic entry point for the GEO pipeline. Subcommands:

- ``optimize <file>``     analyze → rank → rewrite → index a local file.
- ``evaluate``            thin wrapper over ``geo_eval.evaluate``.
- ``optimize-prompts``    thin wrapper over ``geo_eval.optimize`` (meta-optimizer).
- ``runtimes``            list available runtimes and their status.
- ``loop``                loop mode: ``run``, ``collect``, ``doctor`` (see :mod:`egeo.loop`).

Everything honors ``GEO_EVAL_MOCK=1`` (via ``llm_client.get_client``), so the
CLI runs offline in CI without an API key.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__, repo_root, resource_root

_DEFAULT_PROMPTS = str(resource_root() / "prompts")


def _add_evaluate_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("evaluate", help="Evaluate prompt quality on a dataset (wraps geo_eval.evaluate).")
    p.add_argument("--dataset", required=True)
    p.add_argument("--prompts", default=_DEFAULT_PROMPTS)
    p.add_argument("--ranker-model", default=os.environ.get("RANKER_MODEL", "gpt-4o"))
    p.add_argument("--rewriter-model", default=os.environ.get("REWRITER_MODEL", "gpt-4o"))
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--verbose", action="store_true")


def _add_optimize_prompts_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "optimize-prompts",
        help="Meta-optimize the rewriter prompt (wraps geo_eval.optimize; non-destructive by default).",
    )
    p.add_argument("--train", required=True)
    p.add_argument("--val", required=True)
    p.add_argument("--prompts", default=_DEFAULT_PROMPTS)
    p.add_argument("--ranker-model", default=os.environ.get("RANKER_MODEL", "gpt-4o"))
    p.add_argument("--rewriter-model", default=os.environ.get("REWRITER_MODEL", "gpt-4o"))
    p.add_argument("--meta-model", default=os.environ.get("META_MODEL", "gpt-4o"))
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--iters", type=int, default=5)
    p.add_argument(
        "--apply",
        action="store_true",
        help="Overwrite the working rewriter prompt in place (default: write *.candidate.txt).",
    )


def _add_optimize_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("optimize", help="Run the GEO pipeline on a local content file.")
    p.add_argument("input", help="Path to a local content file (Markdown/text).")
    p.add_argument("--out-dir", default="geo-output", help="Output directory (default: geo-output).")
    p.add_argument("--query", default=None, help="Search query to rank against (default: derived from the title).")
    p.add_argument(
        "--schema-type",
        default="Article",
        choices=["Organization", "Product", "Service", "Article", "FAQPage"],
        help="JSON-LD schema template to emit (default: Article).",
    )
    p.add_argument(
        "--format",
        default="markdown",
        choices=["markdown", "html"],
        help="Export format for optimized content (default: markdown).",
    )
    p.add_argument(
        "--content-type",
        default="auto",
        choices=["auto", "product", "article"],
        help=(
            "Which rewriter prompt to use. product: a short product/service description. "
            "article: a guide, concept page or docs page (no 'Best for' line, keeps sources and dates). "
            "auto (default): article when the body has >= 150 words or >= 3 headings."
        ),
    )
    p.add_argument(
        "--allow-lossy",
        action="store_true",
        help=(
            "Write the rewrite to optimized/ even if it fails the fidelity rules (links, numbers, "
            "added claims or urgency, tables, code blocks, length). Default: a failing rewrite goes "
            "to rejected/ instead."
        ),
    )
    p.add_argument("--runtime", default="python", help="Runtime to use (default: python).")
    p.add_argument("--ranker-model", default=os.environ.get("RANKER_MODEL", "gpt-4o"))
    p.add_argument("--rewriter-model", default=os.environ.get("REWRITER_MODEL", "gpt-4o"))
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--dry-run", action="store_true", help="Print the plan; write nothing and call no model.")
    p.add_argument("--json", action="store_true", help="Print only the machine-readable JSON summary.")


def _cmd_loop(args: argparse.Namespace) -> int:
    from . import loop

    return loop.main(args)


def _add_runtimes_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("runtimes", help="List available runtimes and their status.")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON.")


def _cmd_evaluate(args: argparse.Namespace) -> int:
    import geo_eval

    summary = geo_eval.evaluate(
        dataset_path=Path(args.dataset),
        prompts_dir=Path(args.prompts),
        ranker_model=args.ranker_model,
        rewriter_model=args.rewriter_model,
        temperature=args.temperature,
        seed=args.seed,
        limit=args.limit,
        verbose=args.verbose,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _cmd_optimize_prompts(args: argparse.Namespace) -> int:
    import geo_eval

    res = geo_eval.optimize(
        train_path=Path(args.train),
        val_path=Path(args.val),
        prompts_dir=Path(args.prompts),
        ranker_model=args.ranker_model,
        rewriter_model=args.rewriter_model,
        meta_model=args.meta_model,
        temperature=args.temperature,
        seed=args.seed,
        iters=args.iters,
        apply=args.apply,
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


def _optimize_plan(args: argparse.Namespace, content: str) -> dict:
    """What ``egeo optimize`` would do, for ``--dry-run``."""
    from .pipeline import _derive_title_and_body, _effective_query, _slugify

    title = _derive_title_and_body(content)[0]
    slug = _slugify(title)
    out_dir = Path(args.out_dir)
    ext = "html" if args.format == "html" else "md"
    files = [
        out_dir / "report.md",
        out_dir / "optimized" / f"{slug}.{ext}",
        out_dir / "schema" / f"{slug}.json",
        out_dir / "analysis.json",
    ]
    return {
        "source": str(Path(args.input)),
        "title": title,
        "query": _effective_query(args.query, title)[1],
        "schema_type": args.schema_type,
        "format": args.format,
        "runtime": args.runtime,
        "files": [str(path) for path in files],
    }


def _cmd_optimize(args: argparse.Namespace) -> int:
    from .pipeline import optimize_content
    from .runtimes import get_runtime

    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"ERROR: input file not found: {input_path}", file=sys.stderr)
        return 1

    content = input_path.read_text(encoding="utf-8")
    if args.dry_run:
        plan = _optimize_plan(args, content)
        if args.json:
            print(json.dumps(plan, indent=2, ensure_ascii=False))
            return 0
        print(f"Dry run: {plan['source']}")
        print(f"  Title:       {plan['title']}")
        print(f"  Query:       {plan['query']}")
        print(f"  Schema type: {plan['schema_type']}")
        print(f"  Format:      {plan['format']}")
        print(f"  Runtime:     {plan['runtime']}")
        print("  Would write:")
        for path in plan["files"]:
            print(f"   - {path}")
        return 0

    runtime = get_runtime(
        args.runtime,
        ranker_model=args.ranker_model,
        rewriter_model=args.rewriter_model,
        temperature=args.temperature,
    )
    if not runtime.executes_in_process:
        print(
            f"ERROR: runtime '{runtime.name}' does not execute in-process. "
            f"Use --runtime python, or run the pipeline inside Claude Code.",
            file=sys.stderr,
        )
        return 2

    result = optimize_content(
        runtime=runtime,
        content=content,
        source=str(input_path),
        output_dir=Path(args.out_dir),
        query=args.query,
        schema_type=args.schema_type,
        export_format=args.format,
        content_type=args.content_type,
        allow_lossy=args.allow_lossy,
    )

    if args.json:
        print(json.dumps(result.summary(), indent=2, sort_keys=True))
        return 0

    delta = result.rank_improvement
    delta_str = f"+{delta}" if delta > 0 else str(delta)
    fid = result.fidelity or {"status": "passed", "violations": [], "attempts": 1}
    rejected = fid["status"] == "rejected"
    print(f"{'✗ Rewrite rejected' if rejected else '✓ Optimized'}: {result.title}")
    print(f"  Runtime:     {result.runtime}")
    print(f"  Content:     {result.content_type}")
    scores = result.analysis.scores
    weak = [name for name, value in scores.items() if value < 5]
    print(f"  Signals:     {len(scores) - len(weak)} of {len(scores)} detected (keyword heuristic, not a ranking score)")
    if weak:
        print(f"  Not found:   {', '.join(weak)}")
    if rejected:
        print(f"  Rank:        #{result.rank_before} (unchanged: no rewrite accepted)")
    else:
        print(f"  Rank:        #{result.rank_before} → #{result.rank_after} ({delta_str})")
    print(f"  Fidelity:    {fid['status']} ({fid['attempts']} attempt(s), {len(fid['violations'])} violation(s))")
    for violation in fid["violations"][:10]:
        print(f"     - {violation}")
    if len(fid["violations"]) > 10:
        print(f"     … {len(fid['violations']) - 10} more in report.md")
    if rejected:
        print("  The rewrite changed facts or dropped content. It is in rejected/ for manual review,")
        print("  not in optimized/. Pass --allow-lossy to write it anyway.")
    print(f"  Output dir:  {result.output_dir}")
    for path in result.written_files:
        print(f"   - {path}")
    return 0


def _cmd_fix_gaps(args: argparse.Namespace) -> int:
    from . import gaps

    return gaps.cli(args)


def _cmd_runtimes(args: argparse.Namespace) -> int:
    from .runtimes import runtime_status

    infos = runtime_status()
    if args.json:
        print(json.dumps([info.__dict__ for info in infos], indent=2, sort_keys=True))
        return 0

    print("Supported runtimes:\n")
    for info in infos:
        status = "available" if info.available else "unavailable"
        mode = "in-process" if info.executes_in_process else "host-executed"
        aliases = f" (aliases: {', '.join(info.aliases)})" if info.aliases else ""
        print(f"• {info.name}{aliases}")
        print(f"    status: {status} | mode: {mode}")
        print(f"    {info.description}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="egeo",
        description="E-GEO: runtime-agnostic Generative Engine Optimization CLI.",
    )
    parser.add_argument("--version", action="version", version=f"egeo {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    _add_optimize_parser(sub)
    _add_evaluate_parser(sub)
    _add_optimize_prompts_parser(sub)
    _add_runtimes_parser(sub)
    from . import gaps, loop

    gaps.add_parser(sub)
    loop.add_parser(sub)
    return parser


_DISPATCH = {
    "optimize": _cmd_optimize,
    "evaluate": _cmd_evaluate,
    "optimize-prompts": _cmd_optimize_prompts,
    "runtimes": _cmd_runtimes,
    "fix-gaps": _cmd_fix_gaps,
    "loop": _cmd_loop,
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = _DISPATCH[args.cmd]
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
