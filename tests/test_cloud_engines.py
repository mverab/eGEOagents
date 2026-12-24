"""Engine adapters (cloud/engines/): request shape, parsing, failures and cost. No network."""
from __future__ import annotations

import io
import json
import socket
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from cloud import engines
from cloud.engines import (
    DEFAULT_PRICES,
    AIOverviewEngine,
    EngineAnswer,
    GeminiEngine,
    OpenAISearchEngine,
    PerplexityEngine,
    build_engines,
    dedupe_urls,
    resolve_prices,
    urllib_transport,
)
from cloud.engines import ai_overview as ai_overview_module
from cloud.engines import gemini as gemini_module

FIXTURES = Path(__file__).resolve().parent / "cloud_fixtures" / "engines"
PROMPT = "best CRM for small business"
KEY = "sk-test-SECRET-1234567890"


class FakeTransport:
    """Records each request and replays one canned response (or raises)."""

    def __init__(self, status: Any = 200, body: Any = b"", exc: Optional[BaseException] = None) -> None:
        self.status = status
        self.body = body
        self.exc = exc
        self.calls: List[Dict[str, Any]] = []

    def __call__(
        self, method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float
    ) -> Tuple[int, bytes]:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "json": json.loads(body.decode("utf-8")) if body else None,
                "timeout": timeout,
            }
        )
        if self.exc is not None:
            raise self.exc
        return self.status, self.body


def replay(name: str, status: int = 200) -> FakeTransport:
    return FakeTransport(status, (FIXTURES / name).read_bytes())


def make(engine_cls: Any, transport: FakeTransport, **kwargs: Any) -> Any:
    return engine_cls(KEY, transport=transport, **kwargs)


ALL_ENGINES = [OpenAISearchEngine, PerplexityEngine, GeminiEngine, AIOverviewEngine]


# --------------------------------------------------------------------------- #
# OpenAI
# --------------------------------------------------------------------------- #
def test_openai_request_shape() -> None:
    transport = replay("openai_ok.json")
    make(OpenAISearchEngine, transport, timeout=12.5).ask(PROMPT)

    (call,) = transport.calls
    assert call["method"] == "POST"
    assert call["url"] == "https://api.openai.com/v1/responses"
    assert call["headers"]["Authorization"] == f"Bearer {KEY}"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["json"] == {"model": "gpt-4.1-mini", "input": PROMPT, "tools": [{"type": "web_search"}]}
    assert call["timeout"] == 12.5


def test_openai_parses_text_and_citations_in_order_deduplicated() -> None:
    answer = make(OpenAISearchEngine, replay("openai_ok.json")).ask(PROMPT)

    assert answer.status == "ok" and answer.ok
    assert answer.engine == "openai" and answer.prompt == PROMPT
    assert answer.error is None
    assert answer.text.startswith("For most small businesses, three CRMs")
    assert answer.cited_urls == (
        "https://www.hubspot.com/products/crm?utm_source=openai",
        "https://www.pipedrive.com/en/products/sales-pipeline-software?utm_source=openai",
        "https://www.forbes.com/advisor/business/software/best-crm-small-business/?utm_source=openai",
        "https://www.g2.com/categories/crm?utm_source=openai",
    )
    assert answer.raw["web_search_queries"] == ["best CRM for small business 2026"]
    assert answer.raw["model"] == "gpt-4.1-mini-2025-04-14"
    assert len(answer.raw["citations"]) == 5


def test_openai_cost_is_search_fee_plus_tokens() -> None:
    answer = make(OpenAISearchEngine, replay("openai_ok.json")).ask(PROMPT)

    expected = 0.010 + 1820 * 0.40 / 1e6 + 412 * 1.60 / 1e6
    assert answer.cost_usd == pytest.approx(expected, abs=1e-6)


def test_openai_charges_each_search_when_there_were_several() -> None:
    payload = json.loads((FIXTURES / "openai_ok.json").read_text(encoding="utf-8"))
    payload["output"].insert(1, {"type": "web_search_call", "id": "ws_2", "status": "completed", "action": {"type": "search"}})
    payload["usage"] = None
    answer = make(OpenAISearchEngine, FakeTransport(200, json.dumps(payload).encode())).ask(PROMPT)

    assert answer.cost_usd == pytest.approx(0.020)


def test_openai_answer_without_search_has_no_citations() -> None:
    answer = make(OpenAISearchEngine, replay("openai_no_citations.json")).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.cited_urls == ()
    assert "customer relationship management" in answer.text
    assert answer.cost_usd == pytest.approx(0.010 + 312 * 0.40 / 1e6 + 58 * 1.60 / 1e6, abs=1e-6)


def test_openai_rate_limit_is_missing_not_uncited() -> None:
    answer = make(OpenAISearchEngine, replay("openai_error_429.json", status=429)).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error.startswith("HTTP 429: Rate limit reached")
    assert answer.text == "" and answer.cited_urls == ()
    assert answer.cost_usd == 0.0
    assert answer.raw["http_status"] == 429


@pytest.mark.parametrize("status", ["failed", "cancelled"])
def test_openai_failed_response_in_a_200_is_missing(status: str) -> None:
    body = json.dumps({"id": "resp_1", "status": status, "output": []}).encode()
    answer = make(OpenAISearchEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.status == "missing"
    assert status in answer.error


def test_openai_error_object_in_a_200_is_missing() -> None:
    body = json.dumps({"id": "resp_1", "status": "failed", "error": {"code": "server_error", "message": "boom"}}).encode()
    answer = make(OpenAISearchEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error == "OpenAI error: boom"


def test_openai_incomplete_without_text_is_missing() -> None:
    body = json.dumps(
        {
            "status": "incomplete",
            "incomplete_details": {"reason": "max_output_tokens"},
            "output": [{"type": "web_search_call", "status": "completed"}],
        }
    ).encode()
    answer = make(OpenAISearchEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.status == "missing"
    assert "no answer text" in answer.error


def test_openai_honours_top_level_output_text() -> None:
    body = json.dumps({"status": "completed", "output": [], "output_text": "Use Pipedrive."}).encode()
    answer = make(OpenAISearchEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.text == "Use Pipedrive."


# --------------------------------------------------------------------------- #
# Perplexity
# --------------------------------------------------------------------------- #
def test_perplexity_request_shape() -> None:
    transport = replay("perplexity_ok.json")
    make(PerplexityEngine, transport).ask(PROMPT)

    (call,) = transport.calls
    assert call["method"] == "POST"
    assert call["url"] == "https://api.perplexity.ai/chat/completions"
    assert call["headers"]["Authorization"] == f"Bearer {KEY}"
    assert call["json"] == {"model": "sonar", "messages": [{"role": "user", "content": PROMPT}]}


def test_perplexity_merges_citations_and_search_results() -> None:
    answer = make(PerplexityEngine, replay("perplexity_ok.json")).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.text.startswith("The best CRM for a small business")
    assert answer.cited_urls == (
        "https://www.forbes.com/advisor/business/software/best-crm-small-business/",
        "https://www.pipedrive.com/en/blog/best-crm-small-business",
        "https://blog.hubspot.com/sales/small-business-crm",
        "https://www.reddit.com/r/smallbusiness/comments/1h2k3l4/which_crm_do_you_use/",
        "https://www.zoho.com/crm/small-business.html",
        "https://www.techradar.com/reviews/capsule-crm",
    )
    assert len(answer.raw["search_results"]) == 6


def test_perplexity_uses_reported_cost_when_present() -> None:
    answer = make(PerplexityEngine, replay("perplexity_ok.json")).ask(PROMPT)

    assert answer.cost_usd == pytest.approx(0.005)


def test_perplexity_empty_citations_is_an_ok_answer() -> None:
    answer = make(PerplexityEngine, replay("perplexity_empty_citations.json")).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.cited_urls == ()
    assert answer.cost_usd == pytest.approx(0.005 + (7 + 64) * 1.0 / 1e6, abs=1e-6)


def test_perplexity_search_results_only() -> None:
    body = json.dumps(
        {
            "choices": [{"message": {"role": "assistant", "content": "See [1]."}}],
            "search_results": [{"title": "A", "url": "https://a.example/x"}, {"title": "B", "url": "https://b.example/"}],
        }
    ).encode()
    answer = make(PerplexityEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.cited_urls == ("https://a.example/x", "https://b.example/")


def test_perplexity_drops_think_blocks() -> None:
    body = json.dumps(
        {"choices": [{"message": {"content": "<think>maybe hubspot.com?</think>\nPipedrive fits small teams."}}]}
    ).encode()
    answer = make(PerplexityEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.text == "Pipedrive fits small teams."


def test_perplexity_invalid_key_is_missing() -> None:
    answer = make(PerplexityEngine, replay("perplexity_error_401.json", status=401)).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error.startswith("HTTP 401: Invalid API key provided")


def test_perplexity_no_choices_is_missing() -> None:
    answer = make(PerplexityEngine, FakeTransport(200, b'{"id": "x", "choices": []}')).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error == "no answer text"


# --------------------------------------------------------------------------- #
# Gemini
# --------------------------------------------------------------------------- #
def test_gemini_request_shape_keeps_key_out_of_url() -> None:
    transport = replay("gemini_ok.json")
    make(GeminiEngine, transport).ask(PROMPT)

    (call,) = transport.calls
    assert call["method"] == "POST"
    assert call["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert KEY not in call["url"]
    assert call["headers"]["x-goog-api-key"] == KEY
    assert call["json"] == {
        "contents": [{"role": "user", "parts": [{"text": PROMPT}]}],
        "tools": [{"google_search": {}}],
    }


def test_gemini_redirect_citations_become_title_domains() -> None:
    answer = make(GeminiEngine, replay("gemini_ok.json")).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.text.startswith("For a small business, the most frequently recommended CRMs")
    assert "HubSpot's free CRM" in answer.text  # parts concatenated
    page_title_redirect = (
        "https://vertexaisearch.cloud.google.com/grounding-api-redirect/"
        "AUZIYQDa9s8D7f6G5h4J3k2L1z0X9c8V7b6N5m4Q3w2E1r0T9y8U7i6O5p4A3s2D1f0G9h8"
    )
    assert answer.cited_urls == (
        "https://forbes.com/",
        "https://pipedrive.com/",
        "https://hubspot.com/",
        page_title_redirect,
        "https://www.zoho.com/crm/small-business.html",
    )
    citations = answer.raw["citations"]
    assert len(citations) == 6
    assert citations[0]["uri"].startswith("https://vertexaisearch.cloud.google.com/grounding-api-redirect/")
    assert citations[0]["title"] == "forbes.com"
    assert citations[0]["url"] == "https://forbes.com/"
    assert answer.raw["webSearchQueries"] == ["best CRM for small business", "small business CRM comparison 2026"]
    assert "searchEntryPoint" not in json.dumps(answer.raw)


def test_gemini_cost_is_grounding_fee_plus_tokens() -> None:
    answer = make(GeminiEngine, replay("gemini_ok.json")).ask(PROMPT)

    expected = 0.014 + (9 + 110) * 0.30 / 1e6 + (96 + 1080) * 2.50 / 1e6
    assert answer.cost_usd == pytest.approx(expected, abs=1e-6)


def test_gemini_without_grounding_has_no_citations() -> None:
    answer = make(GeminiEngine, replay("gemini_no_grounding.json")).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.cited_urls == ()


def test_gemini_overloaded_is_missing() -> None:
    answer = make(GeminiEngine, replay("gemini_error_503.json", status=503)).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error == "HTTP 503: The model is overloaded. Please try again later."


def test_gemini_blocked_prompt_is_missing() -> None:
    answer = make(GeminiEngine, replay("gemini_blocked.json")).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error == "prompt blocked: SAFETY"


def test_gemini_skips_thought_parts() -> None:
    body = json.dumps(
        {"candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True}, {"text": "Answer."}]}}]}
    ).encode()
    answer = make(GeminiEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.text == "Answer."


def test_gemini_safety_stop_without_text_is_missing() -> None:
    body = json.dumps({"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]}).encode()
    answer = make(GeminiEngine, FakeTransport(200, body)).ask(PROMPT)

    assert answer.status == "missing"
    assert "finishReason=SAFETY" in answer.error


@pytest.mark.parametrize(
    "title, expected",
    [
        ("pcmag.com", "pcmag.com"),
        ("www.PCMag.com", "pcmag.com"),
        ("en.wikipedia.org", "en.wikipedia.org"),
        ("example.co.uk.", "example.co.uk"),
        ("The 9 Best CRM Software Tools", None),
        ("", None),
        (None, None),
        ("localhost", None),
        ("pcmag.com/reviews", None),
    ],
)
def test_gemini_title_domain(title: Any, expected: Optional[str]) -> None:
    assert gemini_module.title_domain(title) == expected


def test_gemini_citation_url_rules() -> None:
    redirect = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc"
    assert gemini_module.citation_url(redirect, "g2.com") == "https://g2.com/"
    assert gemini_module.citation_url(redirect, "A page title") == redirect
    assert gemini_module.citation_url("https://www.g2.com/crm", "something else") == "https://www.g2.com/crm"
    assert gemini_module.citation_url("", "g2.com") == "https://g2.com/"


def test_gemini_model_path() -> None:
    assert gemini_module.api_url("models/gemini-2.5-pro").endswith("/models/gemini-2.5-pro:generateContent")


# --------------------------------------------------------------------------- #
# Google AI Overview (GoAnyAPI)
# --------------------------------------------------------------------------- #
def test_ai_overview_uses_the_collector_provider() -> None:
    collector = ai_overview_module.collector()

    assert ai_overview_module.API_URL == collector.API_URL
    assert ai_overview_module.API_KEY_ENV == collector.API_KEY_ENV == "GOANYAPI_API_KEY"


def test_ai_overview_request_shape() -> None:
    transport = replay("ai_overview_ok.json")
    make(AIOverviewEngine, transport).ask(PROMPT)

    (call,) = transport.calls
    assert call["method"] == "POST"
    assert call["url"] == "https://api.goanyapi.com/api/v1/google-ai-overview"
    assert call["headers"]["Authorization"] == f"Bearer {KEY}"
    assert call["headers"]["Accept"] == "application/json"
    assert call["json"] == {"query": PROMPT, "output": "json"}


def test_ai_overview_parses_like_the_collector() -> None:
    answer = make(AIOverviewEngine, replay("ai_overview_ok.json")).ask(PROMPT)

    assert answer.status == "ok"
    assert answer.cited_urls == (
        "https://www.forbes.com/advisor/business/software/best-crm-small-business/",
        "https://www.hubspot.com/products/crm",
        "https://www.reddit.com/r/smallbusiness/comments/1h2k3l4/which_crm_do_you_use/",
        "https://www.pipedrive.com/en/blog/best-crm-small-business",
    )
    assert "HubSpot CRM" in answer.text and "compare pricing per user" in answer.text
    assert answer.raw["available"] is True
    assert answer.raw["remaining_credits"] == 4817

    payload = json.loads((FIXTURES / "ai_overview_ok.json").read_text(encoding="utf-8"))
    record = ai_overview_module.collector().parse_ai_overview_response(payload, PROMPT, "")
    assert answer.cited_urls == tuple(c["url"] for c in record["citations"])
    assert answer.text == record["answer"]


def test_ai_overview_cost_from_reported_credits() -> None:
    answer = make(AIOverviewEngine, replay("ai_overview_ok.json")).ask(PROMPT)

    assert answer.cost_usd == pytest.approx(3 * DEFAULT_PRICES["ai_overview"]["per_credit"])


def test_ai_overview_cost_falls_back_to_credits_per_call() -> None:
    payload = json.loads((FIXTURES / "ai_overview_ok.json").read_text(encoding="utf-8"))
    del payload["data"]["costCredits"]
    prices = {"per_credit": 0.002, "credits_per_call": 5.0}
    answer = AIOverviewEngine(KEY, transport=FakeTransport(200, json.dumps(payload).encode()), prices=prices).ask(PROMPT)

    assert answer.cost_usd == pytest.approx(0.010)


def test_ai_overview_absent_is_an_observation_not_a_failure() -> None:
    answer = make(AIOverviewEngine, replay("ai_overview_no_overview.json")).ask("pipedrive login")

    assert answer.status == "ok"
    assert answer.text == "" and answer.cited_urls == ()
    assert answer.raw["available"] is False
    assert answer.cost_usd == pytest.approx(0.003)


def test_ai_overview_balance_exhausted_is_missing() -> None:
    answer = make(AIOverviewEngine, replay("ai_overview_error_402.json", status=402)).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error.startswith("HTTP 402: Your balance is not enough")


def test_ai_overview_error_code_in_a_200_is_missing() -> None:
    answer = make(AIOverviewEngine, replay("ai_overview_bad_code.json")).ask(PROMPT)

    assert answer.status == "missing"
    assert "upstream_error" in answer.error
    assert answer.raw["code"] == "upstream_error"


# --------------------------------------------------------------------------- #
# failures shared by every adapter
# --------------------------------------------------------------------------- #
def _assert_missing(answer: EngineAnswer, engine_cls: Any) -> None:
    assert isinstance(answer, EngineAnswer)
    assert answer.engine == engine_cls.name
    assert answer.status == "missing"
    assert answer.text == ""
    assert answer.cited_urls == ()
    assert answer.cost_usd == 0.0
    assert answer.error
    assert KEY not in answer.error
    assert KEY not in json.dumps(answer.raw)


@pytest.mark.parametrize("engine_cls", ALL_ENGINES)
@pytest.mark.parametrize("exc", [socket.timeout("timed out"), TimeoutError(), urllib.error.URLError(socket.timeout("timed out"))])
def test_timeout_is_missing(engine_cls: Any, exc: BaseException) -> None:
    answer = make(engine_cls, FakeTransport(exc=exc), timeout=7).ask(PROMPT)

    _assert_missing(answer, engine_cls)
    assert answer.error == "timeout after 7s"


@pytest.mark.parametrize("engine_cls", ALL_ENGINES)
def test_connection_failure_is_missing(engine_cls: Any) -> None:
    exc = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    answer = make(engine_cls, FakeTransport(exc=exc)).ask(PROMPT)

    _assert_missing(answer, engine_cls)
    assert answer.error.startswith("network error: URLError")


@pytest.mark.parametrize("engine_cls", ALL_ENGINES)
def test_gateway_html_is_missing(engine_cls: Any) -> None:
    answer = make(engine_cls, replay("gateway_timeout_504.html", status=504)).ask(PROMPT)

    _assert_missing(answer, engine_cls)
    assert answer.error == "HTTP 504"
    assert answer.raw["http_status"] == 504
    assert "504 Gateway Time-out" in answer.raw["body"]


@pytest.mark.parametrize("engine_cls", ALL_ENGINES)
@pytest.mark.parametrize(
    "body, error",
    [
        (b"<html>maintenance</html>", "invalid JSON response"),
        (b"", "empty response body"),
        (b"[1, 2, 3]", "unexpected response: not a JSON object"),
    ],
)
def test_unparseable_200_is_missing(engine_cls: Any, body: bytes, error: str) -> None:
    answer = make(engine_cls, FakeTransport(200, body)).ask(PROMPT)

    _assert_missing(answer, engine_cls)
    assert answer.error == error


@pytest.mark.parametrize("engine_cls", ALL_ENGINES)
def test_ask_never_raises_on_a_broken_transport(engine_cls: Any) -> None:
    answer = make(engine_cls, FakeTransport(status="not-a-status", body=b"{}")).ask(PROMPT)

    _assert_missing(answer, engine_cls)
    assert answer.error.startswith("unexpected error: ValueError")


@pytest.mark.parametrize("engine_cls", ALL_ENGINES)
def test_ask_never_raises_on_odd_json(engine_cls: Any) -> None:
    body = json.dumps({"output": "x", "choices": "x", "candidates": "x", "code": "ok", "data": "x"}).encode()
    answer = make(engine_cls, FakeTransport(200, body)).ask(PROMPT)

    _assert_missing(answer, engine_cls)


# --------------------------------------------------------------------------- #
# build_engines, prices, EngineAnswer, default transport
# --------------------------------------------------------------------------- #
def test_build_engines_only_with_keys() -> None:
    assert build_engines({}) == {}
    assert list(build_engines({"PERPLEXITY_API_KEY": "p", "OPENAI_API_KEY": "  "})) == ["perplexity"]


def test_build_engines_all_keys_in_contract_order() -> None:
    transport = FakeTransport()
    env = {"OPENAI_API_KEY": "o", "PERPLEXITY_API_KEY": "p", "GEMINI_API_KEY": "g", "GOANYAPI_API_KEY": "a"}
    built = build_engines(env, transport=transport)

    assert list(built) == list(engines.ENGINE_NAMES)
    for name, engine in built.items():
        assert engine.name == name
        assert engine.transport is transport
        assert callable(engine.ask)


def test_build_engines_reads_models_timeout_and_prices_from_env() -> None:
    env = {
        "OPENAI_API_KEY": "o",
        "PERPLEXITY_API_KEY": "p",
        "GEMINI_API_KEY": "g",
        "EGEO_CLOUD_OPENAI_MODEL": "gpt-4.1",
        "EGEO_CLOUD_PERPLEXITY_MODEL": "sonar-pro",
        "EGEO_CLOUD_GEMINI_MODEL": "gemini-2.5-pro",
        "EGEO_CLOUD_ENGINE_TIMEOUT": "20",
        "EGEO_CLOUD_PRICE_OPENAI_INPUT_PER_M": "2.0",
    }
    built = build_engines(env)

    assert built["openai"].model == "gpt-4.1"
    assert built["perplexity"].model == "sonar-pro"
    assert built["gemini"].model == "gemini-2.5-pro"
    assert all(engine.timeout == 20.0 for engine in built.values())
    assert built["openai"].prices["input_per_m"] == 2.0
    assert built["openai"].prices["output_per_m"] == DEFAULT_PRICES["openai"]["output_per_m"]
    assert built["openai"].transport is urllib_transport


def test_resolve_prices_ignores_invalid_overrides() -> None:
    env = {"EGEO_CLOUD_PRICE_GEMINI_PER_CALL": "abc", "EGEO_CLOUD_PRICE_PERPLEXITY_PER_CALL": "-1"}

    assert resolve_prices("gemini", env) == DEFAULT_PRICES["gemini"]
    assert resolve_prices("perplexity", env) == DEFAULT_PRICES["perplexity"]
    assert resolve_prices("ai_overview", {"EGEO_CLOUD_PRICE_AI_OVERVIEW_PER_CREDIT": "0.0005"})["per_credit"] == 0.0005


def test_default_prices_match_the_documented_numbers() -> None:
    assert DEFAULT_PRICES["openai"] == {"per_call": 0.010, "input_per_m": 0.40, "output_per_m": 1.60}
    assert DEFAULT_PRICES["perplexity"]["per_call"] == 0.005
    assert DEFAULT_PRICES["perplexity"]["input_per_m"] == DEFAULT_PRICES["perplexity"]["output_per_m"] == 1.0
    assert DEFAULT_PRICES["gemini"]["per_call"] == 0.014


def test_engine_answer_contract() -> None:
    answer = EngineAnswer(engine="openai", prompt="p", status="ok", text="t", cited_urls=["https://a.example/"])  # type: ignore[arg-type]

    assert answer.cited_urls == ("https://a.example/",)
    assert answer.error is None and answer.cost_usd == 0.0 and answer.raw == {}
    assert json.loads(json.dumps(answer.to_dict()))["cited_urls"] == ["https://a.example/"]
    with pytest.raises(ValueError):
        EngineAnswer(engine="openai", prompt="p", status="error", text="", cited_urls=())


def test_dedupe_urls_by_page_identity_keeps_first_spelling() -> None:
    urls = [
        "https://www.Example.com/a/?utm_source=openai",
        "https://example.com/a",
        "",
        "https://example.com/b",
        "https://example.com/a?ref=2",
    ]
    assert dedupe_urls(urls) == (
        "https://www.Example.com/a/?utm_source=openai",
        "https://example.com/b",
        "https://example.com/a?ref=2",
    )


class _FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def test_urllib_transport_success(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: Dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float) -> _FakeResponse:
        seen.update(
            method=request.get_method(),
            url=request.full_url,
            data=request.data,
            auth=request.get_header("Authorization"),
            timeout=timeout,
        )
        return _FakeResponse(b'{"ok": true}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    status, body = urllib_transport("POST", "https://api.example/x", {"Authorization": "Bearer k"}, b"{}", 3.0)

    assert (status, body) == (200, b'{"ok": true}')
    assert seen == {"method": "POST", "url": "https://api.example/x", "data": b"{}", "auth": "Bearer k", "timeout": 3.0}


def test_urllib_transport_returns_http_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: urllib.request.Request, timeout: float) -> Any:
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b'{"error": "slow"}'))  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert urllib_transport("GET", "https://api.example/x", {}, None, 3.0) == (429, b'{"error": "slow"}')


def test_default_transport_failure_becomes_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: urllib.request.Request, timeout: float) -> Any:
        raise urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    answer = PerplexityEngine(KEY).ask(PROMPT)

    assert answer.status == "missing"
    assert answer.error.startswith("network error: URLError")
