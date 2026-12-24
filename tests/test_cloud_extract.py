"""Citations and mentions per tracked domain (cloud/extract.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

import pytest

from cloud.engines import EngineAnswer, GeminiEngine, OpenAISearchEngine
from cloud.extract import (
    analyze_answer,
    analyze_answers,
    domain_matches,
    mentions,
    normalize_domain,
    tracked_domains,
)

FIXTURES = Path(__file__).resolve().parent / "cloud_fixtures" / "engines"


def ok(text: str = "", urls: Sequence[str] = (), engine: str = "openai") -> EngineAnswer:
    return EngineAnswer(engine=engine, prompt="q", status="ok", text=text, cited_urls=tuple(urls))


def missing(error: str = "timeout after 60s") -> EngineAnswer:
    return EngineAnswer(engine="gemini", prompt="q", status="missing", text="", cited_urls=(), error=error)


def replayed(engine_cls, name: str) -> EngineAnswer:
    body = (FIXTURES / name).read_bytes()
    return engine_cls("k", transport=lambda *args: (200, body)).ask("best CRM for small business")


@pytest.mark.parametrize(
    "value, expected",
    [
        ("example.com", "example.com"),
        ("Example.COM", "example.com"),
        ("www.example.com", "example.com"),
        ("https://www.Example.com:443/pricing?x=1#top", "example.com"),
        ("http://docs.example.com/a/b", "docs.example.com"),
        ("//cdn.example.com/x.js", "cdn.example.com"),
        ("example.com/blog", "example.com"),
        ("example.com:8080", "example.com"),
        ("https://user:pass@www.example.com/", "example.com"),
        ("  https://example.com.  ", "example.com"),
        ("www2.example.com", "www2.example.com"),
        ("https://[::1]:8080/x", "[::1]"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_domain(value, expected) -> None:
    assert normalize_domain(value) == expected


@pytest.mark.parametrize(
    "host, domain, expected",
    [
        ("example.com", "example.com", True),
        ("www.example.com", "example.com", True),
        ("blog.example.com", "example.com", True),
        ("https://a.b.example.com/x", "https://www.example.com", True),
        ("notexample.com", "example.com", False),
        ("example.com.evil.net", "example.com", False),
        ("example.com", "blog.example.com", False),
        ("", "example.com", False),
        ("example.com", "", False),
    ],
)
def test_domain_matches(host: str, domain: str, expected: bool) -> None:
    assert domain_matches(host, domain) is expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Try example.com today.", True),
        ("See www.example.com for pricing", True),
        ("Docs live at docs.example.com", True),
        ("EXAMPLE.COM is popular", True),
        ("Visit myexample.com", False),
        ("Visit my-example.com", False),
        ("The Australian site example.com.au", False),
        ("example.company is different", False),
        ("", False),
    ],
)
def test_domain_mention_is_whole_word(text: str, expected: bool) -> None:
    assert mentions(text, [], "example.com") is expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Acme is great", True),
        ("I like ACME's pipeline", True),
        ("acme-powered teams", True),
        ("(Acme)", True),
        ("Acmelytics is a different product", False),
        ("SuperAcme", False),
    ],
)
def test_brand_term_mention_is_whole_word_case_insensitive(text: str, expected: bool) -> None:
    assert mentions(text, ["Acme"]) is expected


def test_mentions_ignores_blank_terms_and_escapes_regex() -> None:
    assert mentions("anything", ["", "  "]) is False
    assert mentions("We use C++ daily", ["C++"]) is True
    assert mentions("We use monday.com boards", ["monday.com"]) is True


def test_analyze_openai_fixture() -> None:
    answer = replayed(OpenAISearchEngine, "openai_ok.json")
    analysis = analyze_answer(
        answer, "pipedrive.com", ["hubspot.com", "zoho.com", "salesforce.com"], brand_terms=["Pipedrive"]
    )

    assert analysis.missing is False and analysis.error is None
    assert analysis.engine == "openai"
    assert analysis.cited_url_count == 4
    assert analysis.domains == ("pipedrive.com", "hubspot.com", "zoho.com", "salesforce.com")

    project = analysis.project
    assert project is not None and project.is_project
    assert (project.cited, project.first_position, project.mentioned) == (True, 2, True)

    hubspot = analysis.get("hubspot.com")
    assert (hubspot.cited, hubspot.first_position, hubspot.mentioned) == (True, 1, True)  # "hubspot.com" in the text
    assert hubspot.is_project is False

    zoho = analysis.get("https://www.zoho.com/")
    assert (zoho.cited, zoho.first_position, zoho.mentioned) == (False, None, False)  # "Zoho" is not a term for it

    salesforce = analysis.get("salesforce.com")
    assert (salesforce.cited, salesforce.mentioned, salesforce.visible) == (False, False, False)


def test_brand_terms_mapping_covers_competitors() -> None:
    answer = replayed(OpenAISearchEngine, "openai_ok.json")
    analysis = analyze_answer(
        answer,
        "pipedrive.com",
        ["hubspot.com", "zoho.com"],
        brand_terms={"https://www.Zoho.com": ["Zoho"], "pipedrive.com": "Pipedrive"},
    )

    assert analysis.get("zoho.com").mentioned is True
    assert analysis.get("zoho.com").visible is True
    assert analysis.project.mentioned is True


def test_analyze_gemini_redirect_citations_by_title_domain() -> None:
    answer = replayed(GeminiEngine, "gemini_ok.json")
    analysis = analyze_answer(answer, "pipedrive.com", ["hubspot.com", "zoho.com", "g2.com"])

    assert analysis.project.first_position == 2
    assert analysis.get("hubspot.com").first_position == 3
    assert analysis.get("zoho.com").first_position == 5  # after the page-title redirect at 4
    assert analysis.get("g2.com").cited is False


def test_subdomain_citation_counts_and_position_is_one_based_over_all_urls() -> None:
    answer = ok(
        "Compare options.",
        ["https://www.forbes.com/x", "https://www.reddit.com/r/crm", "https://blog.hubspot.com/sales/crm"],
    )
    analysis = analyze_answer(answer, "hubspot.com")

    assert analysis.project.cited is True
    assert analysis.project.first_position == 3
    assert analysis.project.mentioned is False


def test_first_position_is_the_first_matching_url() -> None:
    answer = ok("", ["https://a.example/", "https://example.com/1", "https://example.com/2"])

    assert analyze_answer(answer, "example.com").project.first_position == 2


def test_mention_without_citation() -> None:
    analysis = analyze_answer(ok("Many teams pick Pipedrive.", []), "pipedrive.com", brand_terms="Pipedrive")

    assert analysis.project.cited is False
    assert analysis.project.mentioned is True
    assert analysis.project.visible is True


def test_sequence_brand_terms_apply_to_the_project_only() -> None:
    analysis = analyze_answer(ok("Acme and Globex both work."), "acme.com", ["globex.com"], brand_terms=["Acme", "Globex"])

    assert analysis.project.mentioned is True
    assert analysis.get("globex.com").mentioned is False


def test_empty_answer_text_is_still_a_valid_observation() -> None:
    analysis = analyze_answer(ok("", [], engine="ai_overview"), "example.com", ["other.com"])

    assert analysis.missing is False
    assert analysis.project.cited is False and analysis.project.mentioned is False


def test_missing_answer_is_flagged_and_has_no_results() -> None:
    analysis = analyze_answer(missing("HTTP 429"), "example.com", ["other.com"], brand_terms=["Example"])

    assert analysis.missing is True
    assert analysis.error == "HTTP 429"
    assert analysis.engine == "gemini"
    assert analysis.results == ()
    assert analysis.project is None
    assert analysis.get("other.com") is None


def test_none_answer_is_missing() -> None:
    analysis = analyze_answer(None, "Example.com", [])

    assert analysis.missing is True
    assert analysis.error == "no answer"
    assert analysis.project_domain == "example.com"


def test_tracked_domains_dedupes_and_keeps_project_first() -> None:
    assert tracked_domains("https://www.Example.com/", ["other.com", "", "example.com", "www.other.com", "third.io"]) == [
        "example.com",
        "other.com",
        "third.io",
    ]


def test_analyze_answers_and_hashable_analysis() -> None:
    analyses = analyze_answers([ok("x", ["https://example.com/"]), missing(), None], "example.com", iter(["b.com"]))

    assert [a.missing for a in analyses] == [False, True, True]
    assert analyses[0].domains == ("example.com", "b.com")
    hash(analyses[0])  # frozen, tuple-backed: usable as a dict key or in a set
    json.dumps([r.__dict__ for r in analyses[0].results])
