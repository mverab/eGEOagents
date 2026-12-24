"""Honest visibility metrics over analysed answers: rates with Wilson intervals.

Every helper takes a list of :class:`cloud.extract.AnswerAnalysis` for one
domain (default: each analysis's project domain) and reports counts, not just
a percentage:

* :func:`citation_rate` — answers that cite the domain / usable answers;
* :func:`visibility_rate` — answers that cite **or** mention it / usable answers;
* :func:`share_of_voice` — the domain's citations / citations of all tracked
  domains (project + competitors), one citation per domain per answer;
* :func:`mean_citation_position` — mean 1-based position of the domain's first
  cited URL, over the answers that cite it.

Rules that keep the numbers honest:

* A **missing** answer (failure, timeout, quota) is excluded from ``n`` and
  counted in ``missing``; it is never a "not cited".
* An answer whose analysis does not track the domain (the competitor list
  changed between runs) is excluded from ``n`` and counted in ``untracked``.
* ``value`` is ``None`` when ``n == 0`` (no data is not 0 %), and the Wilson
  interval is then ``(0.0, 1.0)``.
* :func:`compare_windows` puts two windows side by side with their ``n`` and
  ``label="observational"``: no delta, no significance test, no causal claim.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from cloud.extract import AnswerAnalysis, DomainResult, normalize_domain

DEFAULT_Z = 1.96
OBSERVATIONAL_NOTE = (
    "Observational: the windows differ in time, engine and model versions, and possibly prompts; "
    "a difference between them is not evidence that a change caused it."
)


def wilson_interval(k: int, n: int, z: float = DEFAULT_Z) -> Tuple[float, float]:
    """Wilson score interval for ``k`` successes in ``n`` trials (``n == 0`` → ``(0.0, 1.0)``)."""
    if n < 0 or k < 0 or k > n:
        raise ValueError(f"need 0 <= k <= n, got k={k}, n={n}")
    if z <= 0:
        raise ValueError(f"z must be positive, got {z}")
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    z2 = z * z
    denominator = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    low = 0.0 if k == 0 else max(0.0, center - half)
    high = 1.0 if k == n else min(1.0, center + half)
    return (low, high)


@dataclass(frozen=True)
class Rate:
    """``k`` of ``n`` with its Wilson interval; ``value`` is None when ``n == 0``."""

    k: int
    n: int
    value: Optional[float]
    interval: Tuple[float, float]
    missing: int = 0
    untracked: int = 0


@dataclass(frozen=True)
class PositionStat:
    """Mean first-citation position over the ``n`` answers that cite the domain."""

    n: int
    value: Optional[float]
    answers: int
    missing: int = 0
    untracked: int = 0


def _rate(k: int, n: int, missing: int, untracked: int, z: float) -> Rate:
    return Rate(
        k=k,
        n=n,
        value=(k / n) if n else None,
        interval=wilson_interval(k, n, z),
        missing=missing,
        untracked=untracked,
    )


def _usable(
    analyses: Iterable[AnswerAnalysis], domain: Optional[str]
) -> Tuple[List[Tuple[AnswerAnalysis, DomainResult]], int, int]:
    """(analysis, result) pairs for the domain, plus missing and untracked counts."""
    key = normalize_domain(domain) if domain else None
    usable: List[Tuple[AnswerAnalysis, DomainResult]] = []
    missing = untracked = 0
    for analysis in analyses:
        if analysis.missing:
            missing += 1
            continue
        result = analysis.get(key) if key else analysis.project
        if result is None:
            untracked += 1
            continue
        usable.append((analysis, result))
    return usable, missing, untracked


def citation_rate(analyses: Sequence[AnswerAnalysis], domain: Optional[str] = None, z: float = DEFAULT_Z) -> Rate:
    """Share of usable answers that cite ``domain`` (default: the project)."""
    usable, missing, untracked = _usable(analyses, domain)
    return _rate(sum(1 for _, r in usable if r.cited), len(usable), missing, untracked, z)


def visibility_rate(analyses: Sequence[AnswerAnalysis], domain: Optional[str] = None, z: float = DEFAULT_Z) -> Rate:
    """Share of usable answers that cite or mention ``domain`` (default: the project)."""
    usable, missing, untracked = _usable(analyses, domain)
    return _rate(sum(1 for _, r in usable if r.visible), len(usable), missing, untracked, z)


def share_of_voice(analyses: Sequence[AnswerAnalysis], domain: Optional[str] = None, z: float = DEFAULT_Z) -> Rate:
    """``domain``'s citations / citations of every tracked domain, one per domain per answer.

    ``n`` counts citation events, not answers: an answer citing the project and
    two competitors adds 3 to ``n``. Answers that cite no tracked domain add
    nothing. The Wilson interval treats citation events as independent, which
    they are not within one answer, so read it as approximate.
    """
    usable, missing, untracked = _usable(analyses, domain)
    k = sum(1 for _, r in usable if r.cited)
    n = sum(sum(1 for other in analysis.results if other.cited) for analysis, _ in usable)
    return _rate(k, n, missing, untracked, z)


def mean_citation_position(analyses: Sequence[AnswerAnalysis], domain: Optional[str] = None) -> PositionStat:
    """Mean 1-based position of ``domain``'s first cited URL, over answers that cite it."""
    usable, missing, untracked = _usable(analyses, domain)
    positions = [r.first_position for _, r in usable if r.cited and r.first_position is not None]
    return PositionStat(
        n=len(positions),
        value=(sum(positions) / len(positions)) if positions else None,
        answers=len(usable),
        missing=missing,
        untracked=untracked,
    )


@dataclass(frozen=True)
class WindowMetrics:
    """All metrics for one window of answers."""

    answers: int
    n: int
    missing: int
    untracked: int
    citation_rate: Rate
    visibility_rate: Rate
    share_of_voice: Rate
    mean_position: PositionStat


@dataclass(frozen=True)
class WindowComparison:
    before: WindowMetrics
    after: WindowMetrics
    domain: Optional[str]
    label: str = "observational"
    note: str = OBSERVATIONAL_NOTE

    def to_dict(self) -> Dict[str, Any]:
        """JSON-serialisable form (intervals as two-item lists)."""
        return asdict(self)


def window_metrics(analyses: Sequence[AnswerAnalysis], domain: Optional[str] = None, z: float = DEFAULT_Z) -> WindowMetrics:
    items = list(analyses)
    citation = citation_rate(items, domain, z)
    return WindowMetrics(
        answers=len(items),
        n=citation.n,
        missing=citation.missing,
        untracked=citation.untracked,
        citation_rate=citation,
        visibility_rate=visibility_rate(items, domain, z),
        share_of_voice=share_of_voice(items, domain, z),
        mean_position=mean_citation_position(items, domain),
    )


def compare_windows(
    before: Sequence[AnswerAnalysis],
    after: Sequence[AnswerAnalysis],
    domain: Optional[str] = None,
    z: float = DEFAULT_Z,
) -> WindowComparison:
    """Both windows' metrics with their ``n``, labelled observational (no delta, no causal claim)."""
    return WindowComparison(
        before=window_metrics(before, domain, z),
        after=window_metrics(after, domain, z),
        domain=normalize_domain(domain) if domain else None,
    )


__all__ = [
    "DEFAULT_Z",
    "PositionStat",
    "Rate",
    "WindowComparison",
    "WindowMetrics",
    "citation_rate",
    "compare_windows",
    "mean_citation_position",
    "share_of_voice",
    "visibility_rate",
    "wilson_interval",
    "window_metrics",
]
