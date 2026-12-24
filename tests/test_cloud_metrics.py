"""Rates, Wilson intervals and window comparison (cloud/metrics.py)."""
from __future__ import annotations

import json
import math
from typing import List, Sequence

import pytest

from cloud.engines import EngineAnswer
from cloud.extract import AnswerAnalysis, analyze_answer
from cloud.metrics import (
    Rate,
    citation_rate,
    compare_windows,
    mean_citation_position,
    share_of_voice,
    visibility_rate,
    wilson_interval,
    window_metrics,
)

PROJECT = "pipedrive.com"
COMPETITORS = ["hubspot.com", "zoho.com"]


def analysis(urls: Sequence[str] = (), text: str = "", competitors: Sequence[str] = COMPETITORS) -> AnswerAnalysis:
    answer = EngineAnswer(engine="openai", prompt="q", status="ok", text=text, cited_urls=tuple(urls))
    return analyze_answer(answer, PROJECT, competitors, brand_terms=["Pipedrive"])


def failed() -> AnswerAnalysis:
    answer = EngineAnswer(engine="openai", prompt="q", status="missing", text="", cited_urls=(), error="timeout")
    return analyze_answer(answer, PROJECT, COMPETITORS)


P = "https://www.pipedrive.com/en/blog/crm"
H = "https://blog.hubspot.com/sales/crm"
Z = "https://www.zoho.com/crm/"
F = "https://www.forbes.com/advisor/crm/"


def sample() -> List[AnswerAnalysis]:
    return [
        analysis([F, P, H]),  # project cited at 2, hubspot at 3
        analysis([H]),  # hubspot only
        analysis([F], text="Pipedrive is popular."),  # project mentioned, not cited
        analysis([F, Z, H, P]),  # project cited at 4, zoho and hubspot too
        failed(),
    ]


# --------------------------------------------------------------------------- #
# Wilson interval
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "k, n, low, high",
    [
        (0, 10, 0.0, 0.2775),
        (5, 10, 0.2366, 0.7634),
        (10, 10, 0.7225, 1.0),
        (1, 20, 0.0089, 0.2361),
        (81, 263, 0.2553, 0.3662),
    ],
)
def test_wilson_interval_known_values(k: int, n: int, low: float, high: float) -> None:
    got_low, got_high = wilson_interval(k, n)
    assert got_low == pytest.approx(low, abs=1e-4)
    assert got_high == pytest.approx(high, abs=1e-4)


def test_wilson_interval_no_data_is_uninformative() -> None:
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_wilson_interval_contains_the_estimate_and_narrows_with_n() -> None:
    for k, n in [(1, 3), (3, 7), (30, 70), (300, 700)]:
        low, high = wilson_interval(k, n)
        assert 0.0 <= low <= k / n <= high <= 1.0
    assert (wilson_interval(300, 700)[1] - wilson_interval(300, 700)[0]) < (
        wilson_interval(3, 7)[1] - wilson_interval(3, 7)[0]
    )


def test_wilson_interval_z_controls_width() -> None:
    narrow = wilson_interval(5, 10, z=1.0)
    wide = wilson_interval(5, 10, z=2.576)
    assert narrow[0] > wide[0] and narrow[1] < wide[1]


@pytest.mark.parametrize("k, n, z", [(-1, 5, 1.96), (6, 5, 1.96), (0, -1, 1.96), (1, 2, 0.0)])
def test_wilson_interval_rejects_bad_input(k: int, n: int, z: float) -> None:
    with pytest.raises(ValueError):
        wilson_interval(k, n, z)


# --------------------------------------------------------------------------- #
# rates
# --------------------------------------------------------------------------- #
def test_citation_rate_excludes_missing_from_n() -> None:
    rate = citation_rate(sample())

    assert (rate.k, rate.n, rate.missing, rate.untracked) == (2, 4, 1, 0)
    assert rate.value == pytest.approx(0.5)
    assert rate.interval == wilson_interval(2, 4)


def test_citation_rate_for_a_competitor() -> None:
    rate = citation_rate(sample(), "www.hubspot.com")

    assert (rate.k, rate.n) == (3, 4)


def test_visibility_rate_counts_mentions() -> None:
    rate = visibility_rate(sample())

    assert (rate.k, rate.n, rate.missing) == (3, 4, 1)
    assert rate.value == pytest.approx(0.75)


def test_share_of_voice_counts_citation_events() -> None:
    project = share_of_voice(sample())
    hubspot = share_of_voice(sample(), "hubspot.com")
    zoho = share_of_voice(sample(), "zoho.com")

    # tracked citations per usable answer: 2, 1, 0, 3 → n = 6
    assert (project.k, project.n, project.missing) == (2, 6, 1)
    assert project.value == pytest.approx(2 / 6)
    assert (hubspot.k, hubspot.n) == (3, 6)
    assert (zoho.k, zoho.n) == (1, 6)
    assert project.k + hubspot.k + zoho.k == project.n
    assert project.interval == wilson_interval(2, 6)


def test_share_of_voice_with_no_tracked_citations_is_unknown() -> None:
    rate = share_of_voice([analysis([F]), failed()])

    assert (rate.k, rate.n, rate.value, rate.interval, rate.missing) == (0, 0, None, (0.0, 1.0), 1)


def test_mean_citation_position() -> None:
    stat = mean_citation_position(sample())

    assert (stat.n, stat.answers, stat.missing) == (2, 4, 1)
    assert stat.value == pytest.approx(3.0)  # positions 2 and 4
    assert mean_citation_position(sample(), "hubspot.com").value == pytest.approx((3 + 1 + 3) / 3)
    assert mean_citation_position([analysis([F])]).value is None


def test_no_data_is_none_not_zero() -> None:
    for rate in (citation_rate([]), visibility_rate([failed(), failed()])):
        assert isinstance(rate, Rate)
        assert rate.n == 0 and rate.value is None and rate.interval == (0.0, 1.0)
    assert visibility_rate([failed(), failed()]).missing == 2


def test_all_missing_never_reads_as_not_cited() -> None:
    rate = citation_rate([failed(), failed(), failed()])

    assert rate.k == 0 and rate.n == 0 and rate.missing == 3
    assert rate.value is None


def test_untracked_domain_is_skipped_and_counted() -> None:
    analyses = [analysis([P], competitors=["hubspot.com"]), analysis([P], competitors=["hubspot.com", "zoho.com"])]
    rate = citation_rate(analyses, "zoho.com")

    assert (rate.k, rate.n, rate.untracked) == (0, 1, 1)


# --------------------------------------------------------------------------- #
# windows
# --------------------------------------------------------------------------- #
def test_compare_windows_is_observational_with_n() -> None:
    before = [analysis([F]), analysis([H]), analysis([F, P]), failed()]
    after = sample()
    comparison = compare_windows(before, after)

    assert comparison.label == "observational"
    assert "not evidence" in comparison.note
    assert comparison.domain is None
    assert (comparison.before.answers, comparison.before.n, comparison.before.missing) == (4, 3, 1)
    assert (comparison.after.answers, comparison.after.n, comparison.after.missing) == (5, 4, 1)
    assert comparison.before.citation_rate.k == 1
    assert comparison.after.citation_rate.k == 2
    assert comparison.after.visibility_rate.k == 3
    assert comparison.after.share_of_voice.n == 6
    assert comparison.after.mean_position.value == pytest.approx(3.0)

    data = comparison.to_dict()
    json.dumps(data)
    assert data["label"] == "observational"
    assert data["before"]["n"] == 3
    assert "delta" not in json.dumps(data)


def test_compare_windows_for_a_competitor_and_empty_window() -> None:
    comparison = compare_windows([], sample(), "https://www.hubspot.com")

    assert comparison.domain == "hubspot.com"
    assert comparison.before.n == 0
    assert comparison.before.citation_rate.value is None
    assert comparison.after.citation_rate.k == 3


def test_window_metrics_matches_the_helpers() -> None:
    items = sample()
    metrics = window_metrics(items)

    assert metrics.citation_rate == citation_rate(items)
    assert metrics.visibility_rate == visibility_rate(items)
    assert metrics.share_of_voice == share_of_voice(items)
    assert metrics.mean_position == mean_citation_position(items)
    assert not math.isnan(metrics.citation_rate.value)
