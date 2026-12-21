"""Advice and agent instructions follow the fidelity rules (openspec update-align-agent-instructions-with-fidelity).

The CLI rejects rewrites that add claim terms (``egeo.fidelity``) and no longer reports an
aggregate score. These tests keep the Analyzer's advice, the URL audit's recommendations and the
Claude Code instruction files from asking for either again.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from egeo import url_audit
from egeo.agents import GEO_FEATURES, _RECOMMENDATIONS, Analyzer
from egeo.fidelity import extract_invariants

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_DIR = REPO_ROOT / ".claude"
INSTRUCTION_FILES = sorted(
    [CLAUDE_DIR / "CLAUDE.md"]
    + [p for sub in ("agents", "skills", "commands", "output-styles") for p in (CLAUDE_DIR / sub).rglob("*.md")]
)

# A page that scores low on every feature, so every feature gets a recommendation.
BARE_PAGE = "Acme syncs calendars."

# Instructions the CLI's rules contradict. Each pattern targets an instruction, not a feature
# name: "Urgency Signals" as a heading stays allowed, "Add urgency" does not.
FORBIDDEN_INSTRUCTIONS = {
    "best/top framing": r"best/top",
    "frame as best, top or leading": r"\bframe\b[^.\n]{0,30}\bas\b[^.\n]{0,12}\b(?:the |a )?(?:best|top|leading)\b",
    "position as the best": r"\bposition\b[^.\n]{0,20}\bas the best\b",
    "add ranking emphasis or urgency": r"\badd (?:ranking emphasis|urgency)",
    "add urgency signals": r"\badd urgency signals\b",
    "aggregate score out of 100": r"(?:score|overall)[^\n|]{0,20}\b(?:XX|\d{1,3})/100\b",
    "ranking potential percentage": r"ranking potential\s*:",
    "point estimates": r"\+\s?\d+(?:-\d+)? (?:points?|pts)\b",
    "total score field or sum": r"total_score|calculate (?:the )?total score",
}


def _claims(text: str) -> frozenset:
    return extract_invariants(text).claims


def test_recommendations_cover_every_feature() -> None:
    assert set(_RECOMMENDATIONS) == set(GEO_FEATURES)


@pytest.mark.parametrize("feature", GEO_FEATURES)
def test_recommendation_has_no_claim_term(feature: str) -> None:
    assert _claims(_RECOMMENDATIONS[feature]) == frozenset(), feature


def test_ranking_emphasis_asks_who_the_page_is_best_for() -> None:
    advice = _RECOMMENDATIONS["ranking_emphasis"]
    assert "Best for" in advice
    assert "top/leading" not in advice


def test_urgency_advice_forbids_invented_scarcity() -> None:
    advice = _RECOMMENDATIONS["urgency"].lower()
    assert "never invent" in advice
    assert "already on the page" in advice


def test_urgency_is_never_a_priority_action() -> None:
    result = Analyzer().analyze(BARE_PAGE, title="Acme")
    assert result.scores["urgency"] == 0  # the lowest score, which used to put it in the top three
    assert _RECOMMENDATIONS["urgency"] not in result.priority_actions
    assert len(result.priority_actions) == 3
    # It is still scored and still reported as a gap, as the URL audit spec requires.
    assert "urgency" in [g["feature"] for g in result.gaps]


def test_url_audit_recommendations_have_no_claim_terms() -> None:
    breakdown = url_audit.feature_breakdown(BARE_PAGE, "Acme")
    items = breakdown["items"]
    assert [i["id"] for i in items] == GEO_FEATURES
    for item in items:
        assert item["score"] < 5, item
        assert _claims(item["recommendation"]) == frozenset(), item


def test_instruction_files_are_found() -> None:
    names = {p.relative_to(CLAUDE_DIR).as_posix() for p in INSTRUCTION_FILES}
    for expected in (
        "CLAUDE.md",
        "agents/geo-rewriter.md",
        "agents/geo-analyzer.md",
        "skills/content-scoring/SKILL.md",
        "output-styles/geo-optimizer.md",
        "commands/geo.md",
        "commands/geo-optimize.md",
    ):
        assert expected in names


@pytest.mark.parametrize("path", INSTRUCTION_FILES, ids=lambda p: p.relative_to(CLAUDE_DIR).as_posix())
def test_instruction_file_has_no_forbidden_instruction(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    found = [
        f"{label}: {m.group(0)!r}"
        for label, rx in FORBIDDEN_INSTRUCTIONS.items()
        for m in re.finditer(rx, text, re.IGNORECASE)
    ]
    assert not found, f"{path.relative_to(REPO_ROOT)}: " + "; ".join(found)


@pytest.mark.parametrize("command", ["geo.md", "geo-optimize.md"])
def test_rewrite_commands_run_the_fidelity_check(command: str) -> None:
    text = (CLAUDE_DIR / "commands" / command).read_text(encoding="utf-8")
    assert "from egeo.fidelity import check_fidelity" in text
    assert "geo-output/rejected/" in text
    assert "Fidelity: not checked" in text


def test_forbidden_patterns_catch_the_old_instructions() -> None:
    """The guard is not vacuous: each old instruction this change removed trips it."""
    old = [
        "1. **Ranking Emphasis** - Frame content as the best/top choice",
        "3. **Competitive framing** - Position as the best choice without naming competitors",
        '- Add ranking emphasis ("leading", "trusted by", "top-rated")',
        "- Add urgency where appropriate",
        "│  OVERALL SCORE: XX/100                                      │",
        "│  Ranking Potential: ████████░░ 80%                          │",
        "│  1. Add social proof (+15-20 points potential)              │",
        '  "total_score": 53,',
        "- Calculate total score as sum of all criteria",
    ]
    patterns = [re.compile(rx, re.IGNORECASE) for rx in FORBIDDEN_INSTRUCTIONS.values()]
    missed = [line for line in old if not any(p.search(line) for p in patterns)]
    assert missed == []
