"""``egeo fix-gaps``: turn a tracker's citation gaps into page rewrites.

Reads a tracker export (geo-optimizer-skill ``geo citations --format json`` or a
generic ``query``/``cited`` JSON/CSV), maps each uncited query to a local page
through ``project.yaml`` (``queries[].target_pages`` → ``pages[].source``) and
optimizes each affected page once with :func:`egeo.pipeline.optimize_content`.
Source files are never modified. See ``openspec/specs/citation-gap-fixing``.
"""
from __future__ import annotations

import csv
import json
import math
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import workspace

GEO_OPTIMIZER_SKILL = "geo-optimizer-skill"
GENERIC = "generic"

REPORT_NAME = "fix-gaps.json"
PROXY_NOTE = (
    "rank_before/rank_after come from E-GEO's LLM-ranker proxy, not from a live answer engine. "
    "Re-check the queries in `remeasure` with your tracker to confirm real citation changes."
)
_FORMAT_HELP = (
    "Unsupported gaps file. Expected either geo-optimizer-skill output "
    "(`geo citations --format json`: an object with `entries[]` holding `query` and `domain_cited`) "
    "or a generic gaps file (JSON array or CSV with `query` and `cited` fields, optional `sources`)."
)
_TRUE = {"true", "1", "yes", "y"}
_FALSE = {"false", "0", "no", "n"}
_NULLISH = {"", "none", "null", "false", "0", "no", "n"}
_ERROR_STATUSES = {"error", "failed", "fail", "timeout", "timed_out"}


class GapsFormatError(ValueError):
    """Raised when a gaps file matches neither supported format."""


@dataclass
class Gap:
    query: str
    sources: List[str] = field(default_factory=list)


@dataclass
class GapsInput:
    format: str
    gaps: List[Gap]
    skipped: List[Dict[str, str]]
    domain: str = ""
    brand: str = ""


@dataclass
class PagePlan:
    page_id: str
    source: Path
    query: str
    other_gaps: List[str] = field(default_factory=list)
    # Section mode: sources the tracker reported for `query` (the primary gap), from Gap.sources.
    sources: List[str] = field(default_factory=list)


@dataclass
class FixPlan:
    input: GapsInput
    pages: List[PagePlan]
    unmatched: List[Dict[str, str]]

    @property
    def skipped(self) -> List[Dict[str, str]]:
        return self.input.skipped


def normalize_query(text: str) -> str:
    """Lowercase, trim, collapse whitespace and drop trailing punctuation."""
    text = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return re.sub(r"[\s?!.,;:¿¡]+$", "", text)


def _parse_cited(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return None if value != value else value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _FALSE:
            return False
        if text in _TRUE:
            return True
    return None


def _parse_number(text: str) -> Optional[float]:
    try:
        num = float(text)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _has_error_value(value: Any, *, numeric_is_duration: bool = False) -> bool:
    if value is None or isinstance(value, bool):
        return bool(value)
    if isinstance(value, (int, float)):
        return False if numeric_is_duration else (value == value and value != 0)
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _NULLISH:
            return False
        num = _parse_number(text)
        if num is not None:
            return False if numeric_is_duration else num != 0
        return True
    return bool(value)


def _is_error_status(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return 400 <= value <= 599
    text = str(value).strip()
    if not text:
        return False
    if text.isdigit():
        return 400 <= int(text) <= 599
    norm = re.sub(r"[\s_-]+", "_", text.lower()).strip("_")
    return norm in _ERROR_STATUSES


def _has_tracker_error(row: Dict[str, Any]) -> bool:
    if _has_error_value(row.get("error")) or _has_error_value(row.get("timed_out")):
        return True
    if _has_error_value(row.get("timeout"), numeric_is_duration=True):
        return True
    if _is_error_status(row.get("status")):
        return True
    if "ok" in row and _parse_cited(row.get("ok")) is False:
        return True
    return False


def _sources(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    return [s for s in re.split(r"[\s;|]+", str(value or "")) if s]


def _generic_rows(rows: List[Dict[str, Any]]) -> GapsInput:
    found: List[Gap] = []
    skipped: List[Dict[str, str]] = []
    for row in rows:
        query = str(row.get("query") or "")
        if not query.strip():
            continue
        if _has_tracker_error(row):
            skipped.append({"query": query, "reason": "tracker_error"})
            continue
        raw_cited = row.get("cited")
        if "cited" not in row or raw_cited is None or (isinstance(raw_cited, str) and not raw_cited.strip()):
            skipped.append({"query": query, "reason": "missing_cited"})
            continue
        cited = _parse_cited(raw_cited)
        if cited is None:
            skipped.append({"query": query, "reason": "invalid_cited"})
            continue
        if cited is False:
            found.append(Gap(query=query, sources=_sources(row.get("sources"))))
    return GapsInput(format=GENERIC, gaps=found, skipped=skipped)


def load_gaps(path: Path) -> GapsInput:
    """Load and auto-detect a gaps file."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".csv":
        rows = list(csv.DictReader(text.splitlines()))
        if not rows or "query" not in rows[0] or "cited" not in rows[0]:
            raise GapsFormatError(_FORMAT_HELP)
        return _generic_rows(rows)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GapsFormatError(f"{_FORMAT_HELP} ({exc})") from exc

    if isinstance(data, dict) and isinstance(data.get("entries"), list):
        entries = data["entries"]
        has_skill_evidence = (
            any(isinstance(e, dict) and "domain_cited" in e for e in entries)
            or bool(data.get("domain") or data.get("brand"))
            or isinstance(data.get("checked"), bool)
        )
        if has_skill_evidence and all(isinstance(e, dict) and "query" in e for e in entries):
            found: List[Gap] = []
            skipped: List[Dict[str, str]] = []
            for entry in entries:
                query = str(entry.get("query") or "")
                if not query.strip():
                    continue
                if _has_tracker_error(entry):
                    skipped.append({"query": query, "reason": "tracker_error"})
                    continue
                raw_cited = entry.get("domain_cited")
                if "domain_cited" not in entry or raw_cited is None or (isinstance(raw_cited, str) and not raw_cited.strip()):
                    skipped.append({"query": query, "reason": "missing_cited"})
                    continue
                cited = _parse_cited(raw_cited)
                if cited is None:
                    skipped.append({"query": query, "reason": "invalid_cited"})
                    continue
                if cited is False:
                    found.append(Gap(query=query, sources=_sources(entry.get("cited_sources"))))
            return GapsInput(
                format=GEO_OPTIMIZER_SKILL, gaps=found, skipped=skipped,
                domain=str(data.get("domain") or ""), brand=str(data.get("brand") or ""),
            )
    if isinstance(data, list) and data and all(isinstance(r, dict) and "query" in r for r in data):
        return _generic_rows(data)
    raise GapsFormatError(_FORMAT_HELP)


def load_project_file(path: Path) -> Dict[str, Any]:
    """Load and validate a ``project.yaml`` at an explicit path."""
    return workspace.load_project_file(Path(path))


def plan_fixes(gaps_input: GapsInput, project: Dict[str, Any], project_dir: Path) -> FixPlan:
    """Map gaps to pages. Never guesses: unmapped gaps carry a reason."""
    queries = {
        normalize_query(q.get("text", "")): q
        for q in project.get("queries", [])
        if q.get("active", True) and q.get("text")
    }
    pages = {p["id"]: p for p in project.get("pages", []) if p.get("active", True)}
    planned: Dict[str, PagePlan] = {}
    unmatched: List[Dict[str, str]] = []

    for gap in gaps_input.gaps:
        query = queries.get(normalize_query(gap.query))
        if query is None:
            unmatched.append({"query": gap.query, "reason": "query_not_in_project"})
            continue
        target_ids = [pid for pid in query.get("target_pages", []) if pid in pages]
        if not target_ids:
            unmatched.append({"query": gap.query, "reason": "no_target_page"})
            continue
        matched = False
        reason = "page_has_no_source"
        for page_id in target_ids:
            source = pages[page_id].get("source")
            if not source:
                continue
            source_path = (Path(project_dir) / source).resolve()
            if not source_path.is_file():
                reason = "source_not_found"
                continue
            matched = True
            if page_id in planned:
                planned[page_id].other_gaps.append(gap.query)
            else:
                planned[page_id] = PagePlan(page_id=page_id, source=source_path, query=gap.query, sources=list(gap.sources))
        if not matched:
            unmatched.append({"query": gap.query, "reason": reason})
    return FixPlan(input=gaps_input, pages=list(planned.values()), unmatched=unmatched)


def _remeasure(plan: FixPlan) -> Dict[str, Any]:
    queries = [g.query for g in plan.input.gaps]
    command = ""
    if plan.input.format == GEO_OPTIMIZER_SKILL and queries:
        parts = ["geo", "citations"]
        if plan.input.brand:
            parts += ["--brand", plan.input.brand]
        if plan.input.domain:
            parts += ["--domain", plan.input.domain]
        for q in queries:
            parts += ["--query", q]
        parts += ["--format", "json"]
        command = " ".join(shlex.quote(p) for p in parts)
    return {"queries": queries, "command": command}


def run_fix_gaps(
    plan: FixPlan,
    *,
    runtime: Any,
    out_dir: Path,
    export_format: str = "markdown",
    schema_type: str = "Article",
) -> Dict[str, Any]:
    """Optimize each planned page once and write ``fix-gaps.json``."""
    from .pipeline import optimize_content

    out_dir = Path(out_dir)
    results: List[Dict[str, Any]] = []
    for page in plan.pages:
        result = optimize_content(
            runtime=runtime,
            content=page.source.read_text(encoding="utf-8"),
            source=str(page.source),
            output_dir=out_dir / page.page_id,
            query=page.query,
            schema_type=schema_type,
            export_format=export_format,
        )
        summary = result.summary()
        results.append({
            "page_id": page.page_id,
            "source": str(page.source),
            "query": page.query,
            "other_gaps": page.other_gaps,
            "rank_before": summary["rank_before"],
            "rank_after": summary["rank_after"],
            "content_type": summary["content_type"],
            "fidelity": summary["fidelity"],
            "written_files": summary["written_files"],
        })
    report = {
        "format": plan.input.format,
        "pages": results,
        "unmatched": plan.unmatched,
        "skipped": plan.skipped,
        "remeasure": _remeasure(plan),
        "note": PROXY_NOTE,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / REPORT_NAME).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


# --------------------------------------------------------------------------- #
# Section mode — openspec/specs/citation-gap-fixing
# Plan: docs/plans/2026-09-25-fix-gaps-sections-plan.md (+ v2, v3).
# --------------------------------------------------------------------------- #

SECTION_STATUSES = (
    "rewritten",               # accepted rewrite written to disk
    "no_competitor_sources",   # no source text could be fetched
    "no_own_candidates",       # no own section with >= MIN_SECTION_WORDS words
    "no_change_proposed",      # the rewriter returned the section unchanged
    "rejected_fidelity_rules", # deterministic fidelity rules failed
    "rejected_fidelity_judge", # Jev fidelity judge did not accept
    "rejected_worse",          # verification outcome "worse"
    "jev_error",               # TypeSafe failed for this page (JevProviderError / JevConfigError)
    "rewriter_error",          # the rewriter LLM failed for this page (LLMError); nothing written
)

# v4 (openspec update-jev-blind-validation): section mode scores every candidate with an independent Noul
# question under blind ids (c01, c02, ...). Its pre-registered validation (2026-10-15) failed the gate. The
# 2.2.0 number measured a different configuration (single Choice question, ids that revealed ownership,
# full-page excerpts), so it is quoted only as an earlier configuration, never as this version's result.
SECTIONS_NOTE = (
    "Section mode: the Jev comparison between your sections and the sources the tracker says were cited is "
    "EXPERIMENTAL. It scores text competitiveness (how well each candidate's text answers the query) and does "
    "not model authority or links, so it is not a prediction of citation. The configuration this version runs "
    "(an independent score per candidate, neutral ids that hide which text is yours, sections) scored mean AUC "
    "0.56 (95% CI 0.49-0.64, 30 queries, 2026-10-15) in a pre-registered test, below the 0.65 bar "
    "(eval/jev_selection/README.md). Treat the `own_text_already_competitive` warning and the re-check as weak signals. An earlier "
    "configuration (single-choice comparison, ids that revealed ownership, full-page excerpts) scored mean AUC "
    "0.62 (95% CI 0.56-0.67, 30 queries, 2026-09-25). Confirm any change by re-checking the queries in "
    "`remeasure` with your tracker."
)

# Copied verbatim into every section-mode report as "jev_validation". While "status" != "validated", every
# non-null page "diagnosis" and "verification" carries "experimental": True (one switch, flipped only by the
# pre-registered outcome, plan v4 §4). The v4 run failed the gate, so the status stays "experimental".
JEV_VALIDATION = {
    "status": "experimental",
    "protocol": "v4",
    "scorer": "noul",
    "ids": "blind",
    "unit": "sections",
    "mean_auc": 0.559,
    "ci95": [0.489, 0.637],
    "own_accuracy": 0.5625,
    "n_queries": 30,
    "gate_auc": 0.65,
    "gate_min_queries": 25,
    "gate_passed": False,
    "prereg_sha": "56ef2db55125c691bd72c7f350ce8dc3dae31d27",
    "date": "2026-10-15",
    "details": "eval/jev_selection/README.md",
    "previous": {
        "config": "choice, leaky ids, page excerpts",
        "mean_auc": 0.619,
        "ci95": [0.561, 0.674],
        "own_accuracy": 0.167,
        "n_queries": 30,
        "gate_passed": False,
        "date": "2026-09-25",
    },
}


def _flag(d):
    """Add "experimental": True to a diagnosis/verification dict while Jev is not validated."""
    if JEV_VALIDATION["status"] != "validated":
        d["experimental"] = True
    return d


# When Jev scores the best own section strictly above every source (diagnosis "own_leads"), the page is still
# rewritten and gets diagnosis["warning"] = OWN_LEADS_WARNING plus an "offpage" key
#   {"reason": OFFPAGE_REASON, "message": OFFPAGE_MESSAGE, "sources": [url of every ok fetched doc, in fetch order]},
# whatever its final status. Otherwise both are None. The CLI line for a page with the warning is
#   f"{status}: {page_id} (warning: own text already competitive; off-page: {len(sources)} cited sources)".
OWN_LEADS_WARNING = "own_text_already_competitive"
OFFPAGE_REASON = OWN_LEADS_WARNING
OFFPAGE_MESSAGE = (
    "Jev (experimental; it failed its validation) scores your best section above the sources the answer engine "
    "cited. That signal is weak, so the section was still rewritten. If re-measuring shows the query is still not "
    "cited, the gap may be off-page: get your page mentioned or linked by these sources."
)


def mock_enabled() -> bool:
    import os
    return (os.environ.get("GEO_EVAL_MOCK") or "").strip().lower() in {"1", "true", "yes"}


def _section_page(page, *, out_dir, jev_client, rewrite_fn, fetch_fn, exclude_domain, max_sources):
    import difflib
    from . import fidelity, judge
    from llm_client import LLMError
    from .jev import JevConfigError, JevProviderError
    from .pipeline import _derive_title_and_body, _extract_frontmatter
    from .sections import join_sections, replace_section, split_sections

    content = page.source.read_text(encoding="utf-8")
    raw_fm, body, _ = _extract_frontmatter(content)
    title = _derive_title_and_body(content)[0]
    secs = split_sections(body)
    own = judge.own_candidates(secs)
    docs = fetch_fn(page.sources, exclude_domain=exclude_domain, limit=max_sources)
    srcs = judge.source_candidates(docs)
    res = {"page_id": page.page_id, "source": str(page.source), "query": page.query, "other_gaps": list(page.other_gaps),
           "status": "", "sources": [{"url": d.url, "ok": d.ok, "error": d.error} for d in docs],
           "diagnosis": None, "fidelity": None, "verification": None, "output_file": None, "diff_file": None,
           "offpage": None, "reasons": []}
    try:
        diag = judge.diagnose(page.query, own, srcs, jev_client)
        if diag.scored is not None:
            lead = judge.leader(diag.scored, own, srcs)
            res["diagnosis"] = _flag({"status": diag.status, "winner": lead.id, "winner_kind": lead.kind, "scorer": "noul",
                                      "scores": dict(diag.scored.scores), "target_section": None, "warning": None})
        if diag.scored is None:
            res["status"] = diag.status
            return res
        if diag.status == "own_leads":
            res["diagnosis"]["warning"] = OWN_LEADS_WARNING
            res["offpage"] = {"reason": OFFPAGE_REASON, "message": OFFPAGE_MESSAGE,
                              "sources": [d.url for d in docs if d.ok]}
        sid = diag.target_id[len("own_"):]
        sec = next(s for s in secs if s.id == sid)
        res["diagnosis"]["target_section"] = {"id": sid, "heading": sec.heading}
        try:
            new_text = rewrite_fn(page.query, sec.text, title)
        except LLMError as exc:
            res["status"] = "rewriter_error"; res["reasons"] = [str(exc)]; return res
        if new_text == sec.text:
            res["status"] = "no_change_proposed"; return res
        rules = fidelity.check_fidelity(sec.text, new_text)
        res["fidelity"] = {"rules": {"passed": rules.passed, "violations": list(rules.violations)}, "judge": None}
        if not rules.passed:
            res["status"] = "rejected_fidelity_rules"; return res
        v = judge.judge_fidelity(sec.text, new_text, jev_client)
        res["fidelity"]["judge"] = {"verdict": v.verdict, "confidence": v.confidence, "accepted": v.accepted}
        if not v.accepted:
            res["status"] = "rejected_fidelity_judge"; return res
        own_after = [judge.Candidate(c.id, c.kind, c.label, new_text if c.id == diag.target_id else c.text) for c in own]
        ver = judge.verify(page.query, own_after, srcs, diag.target_id, diag.scored, jev_client)
        res["verification"] = _flag({"score_before": ver.score_before, "score_after": ver.score_after,
                                     "winner_after": ver.winner_after, "winner_after_kind": ver.winner_after_kind,
                                     "outcome": ver.outcome})
        if ver.outcome == "worse":
            res["status"] = "rejected_worse"; return res
    except (JevProviderError, JevConfigError) as exc:
        res["status"] = "jev_error"; res["reasons"] = [str(exc)]; return res
    new_content = raw_fm + join_sections(replace_section(secs, sid, new_text))
    pdir = Path(out_dir) / page.page_id; pdir.mkdir(parents=True, exist_ok=True)
    outf = pdir / page.source.name; outf.write_text(new_content, encoding="utf-8")
    name = page.source.name
    diff = "".join(difflib.unified_diff(content.splitlines(keepends=True), new_content.splitlines(keepends=True),
                                        fromfile=f"a/{name}", tofile=f"b/{name}"))
    difff = pdir / "section.diff"; difff.write_text(diff, encoding="utf-8")
    res["status"] = "rewritten"; res["output_file"] = str(outf); res["diff_file"] = str(difff)
    return res


def run_section_fixes(plan, *, out_dir, jev_client, rewrite_fn, fetch_fn, exclude_domain="", max_sources=6):
    from . import judge
    out_dir = Path(out_dir)
    pages = []
    for page in plan.pages:
        r = _section_page(page, out_dir=out_dir, jev_client=jev_client, rewrite_fn=rewrite_fn, fetch_fn=fetch_fn,
                          exclude_domain=exclude_domain, max_sources=max_sources)
        pdir = out_dir / page.page_id; pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "diagnosis.json").write_text(json.dumps(r, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        pages.append(r)
    report = {"format": plan.input.format, "mode": "sections", "pages": pages, "unmatched": plan.unmatched,
              "skipped": plan.skipped, "remeasure": _remeasure(plan), "note": SECTIONS_NOTE,
              "jev_validation": dict(JEV_VALIDATION),
              "jev_model": jev_client.model, "jev_usage": dict(jev_client.totals),
              "thresholds": {"fidelity_gate": judge.FIDELITY_GATE, "improve_delta": judge.IMPROVE_DELTA,
                             "min_section_words": judge.MIN_SECTION_WORDS, "max_candidate_chars": judge.MAX_CANDIDATE_CHARS,
                             "max_sources": max_sources}}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / REPORT_NAME).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def describe_plan(plan: FixPlan) -> str:
    skipped_note = f", {len(plan.skipped)} skipped" if plan.skipped else ""
    lines = [f"Input format: {plan.input.format} — {len(plan.input.gaps)} gap(s){skipped_note}"]
    for page in plan.pages:
        extra = f" (+{len(page.other_gaps)} more: {', '.join(page.other_gaps)})" if page.other_gaps else ""
        lines.append(f"  optimize {page.page_id} ← {page.source} for \"{page.query}\"{extra}")
    for item in plan.unmatched:
        lines.append(f"  unmatched \"{item['query']}\": {item['reason']}")
    for item in plan.skipped:
        lines.append(f"  skipped \"{item['query']}\": {item['reason']}")
    return "\n".join(lines)


def default_project_path() -> Path:
    local = Path("project.yaml")
    return local if local.is_file() else workspace.project_config_path()


def cli(args: Any) -> int:
    import os
    import sys

    try:
        loaded = load_gaps(Path(args.gaps_file))
    except (GapsFormatError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    project_path = Path(args.project) if args.project else default_project_path()
    try:
        project = load_project_file(project_path)
    except (workspace.ProjectConfigError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    plan = plan_fixes(loaded, project, project_path.parent)

    if args.mode == "sections" and not args.dry_run:
        from . import jev as _jev, section_rewriter, sources as _sources
        mock = mock_enabled()
        if not mock and not _jev.key_configured():
            print("ERROR: section mode needs TYPESAFE_API_KEY (or GEO_EVAL_MOCK=1 for an offline run); "
                  "use --mode page (the default) for the whole-page rewrite.", file=sys.stderr)
            return 2
        if not mock and not (os.environ.get("OPENAI_API_KEY") or "").strip():
            print("ERROR: section mode needs OPENAI_API_KEY for the section rewriter (optional OPENAI_BASE_URL), "
                  "or GEO_EVAL_MOCK=1 for an offline run.", file=sys.stderr)
            return 2
        client = _jev.make_client(mock=mock, model=args.jev_model)
        out = Path(args.out_dir)
        if mock:
            fetch_fn = _sources.placeholder_sources
        else:
            def fetch_fn(values, *, exclude_domain, limit):
                return _sources.fetch_sources(values, exclude_domain=exclude_domain, limit=limit, cache_path=out / "sources-cache.json")
        rewrite_fn = lambda q, t, title: section_rewriter.rewrite_section(q, t, page_title=title, model=args.rewriter_model)
        report = run_section_fixes(plan, out_dir=out, jev_client=client, rewrite_fn=rewrite_fn, fetch_fn=fetch_fn,
                                   exclude_domain=str(project["project"].get("canonical_domain") or ""), max_sources=args.max_sources)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            for p in report["pages"]:
                if p.get("offpage"):
                    print(f"{p['status']}: {p['page_id']} (warning: own text already competitive; "
                          f"off-page: {len(p['offpage']['sources'])} cited sources)")
                else:
                    print(f"{p['status']}: {p['page_id']}")
            print(f"Report: {out / REPORT_NAME}")
        return 0

    if args.dry_run:
        if args.json:
            print(json.dumps({
                "format": loaded.format,
                "pages": [{"page_id": p.page_id, "source": str(p.source), "query": p.query,
                           "other_gaps": p.other_gaps} for p in plan.pages],
                "unmatched": plan.unmatched,
                "skipped": plan.skipped,
            }, indent=2, ensure_ascii=False))
        else:
            print(describe_plan(plan))
        return 0

    from .runtimes import get_runtime

    runtime = get_runtime(
        args.runtime, ranker_model=args.ranker_model,
        rewriter_model=args.rewriter_model, temperature=args.temperature,
    )
    if not runtime.executes_in_process:
        print(f"ERROR: runtime '{runtime.name}' does not execute in-process. Use --runtime python.", file=sys.stderr)
        return 2
    import llm_client

    try:  # same client the runtime will build: mock under GEO_EVAL_MOCK, else OpenAI-compatible from env
        llm_client.get_client()
    except llm_client.LLMError:
        print("ERROR: page mode needs OPENAI_API_KEY for the ranker and rewriter (optional OPENAI_BASE_URL), "
              "or GEO_EVAL_MOCK=1 for an offline run.", file=sys.stderr)
        return 2
    report = run_fix_gaps(plan, runtime=runtime, out_dir=Path(args.out_dir), export_format=args.format)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    print(describe_plan(plan))
    for page in report["pages"]:
        fid = page["fidelity"]
        if fid["status"] == "rejected":
            print(f"✗ {page['page_id']}: rewrite rejected by the fidelity rules "
                  f"({len(fid['violations'])} violation(s)); see {page['page_id']}/report.md and rejected/")
        else:
            print(f"✓ {page['page_id']}: rank #{page['rank_before']} → #{page['rank_after']} (proxy), fidelity {fid['status']}")
    print(f"Report: {Path(args.out_dir) / REPORT_NAME}")
    if report["remeasure"]["command"]:
        print(f"Re-measure: {report['remeasure']['command']}")
    return 0


def add_parser(sub: Any) -> None:
    import os

    p = sub.add_parser("fix-gaps", help="Rewrite the pages that lose queries in a tracker's citation report.")
    p.add_argument("gaps_file", help="geo-optimizer-skill `geo citations --format json` output, or a generic JSON/CSV gaps file.")
    p.add_argument("--project", default=None, help="Path to project.yaml (default: ./project.yaml, else $EGEO_HOME/project.yaml).")
    p.add_argument("--out-dir", default="fix-gaps-output", help="Output directory (default: fix-gaps-output).")
    p.add_argument("--format", default="markdown", choices=["markdown", "html"], help="Export format for optimized pages.")
    p.add_argument("--dry-run", action="store_true", help="Print the plan; write nothing and call no model.")
    p.add_argument("--mode", default="page", choices=["page", "sections"],
                   help="page (default): whole-page rewrite via the optimize pipeline. "
                        "sections (experimental): rewrite only the losing section, Jev-judged; needs TYPESAFE_API_KEY.")
    p.add_argument("--max-sources", type=int, default=6)
    p.add_argument("--jev-model", default="jev-latest")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    p.add_argument("--runtime", default="python", help="Runtime to use (default: python).")
    p.add_argument("--ranker-model", default=os.environ.get("RANKER_MODEL", "gpt-4o"))
    p.add_argument("--rewriter-model", default=os.environ.get("REWRITER_MODEL", "gpt-4o"))
    p.add_argument("--temperature", type=float, default=0.0)
