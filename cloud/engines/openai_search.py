"""OpenAI adapter: the Responses API with the ``web_search`` tool.

``POST https://api.openai.com/v1/responses`` with
``{"model": ..., "input": prompt, "tools": [{"type": "web_search"}]}``. The
model decides whether to search (``tool_choice`` is left at ``auto``, as in
ChatGPT); an answer given without searching is a valid answer with no
citations.

Parsing (raw HTTP JSON, not the SDK's convenience ``output_text`` property,
though a top-level ``output_text`` string is honoured when present):

* text — the ``output_text`` parts of the ``message`` items in ``output``,
  joined with blank lines (a ``refusal`` part counts as the answer text);
* cited URLs — the ``url_citation`` annotations of those parts, in order,
  de-duplicated by page (OpenAI appends ``?utm_source=openai``, which the
  page key ignores);
* cost — :data:`cloud.engines.DEFAULT_PRICES` ``["openai"]``: the search fee
  once per request (or per ``web_search_call`` when there were several) plus
  ``usage.input_tokens`` / ``usage.output_tokens``.

A response with ``error`` set, ``status`` ``failed``/``cancelled``, or no
answer text is a missing answer.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from . import (
    DEFAULT_TIMEOUT,
    STATUS_OK,
    EngineAnswer,
    Transport,
    dedupe_urls,
    env_value,
    missing_answer,
    request_json,
    resolve_prices,
    round_usd,
    short,
    token_cost,
    urllib_transport,
)

NAME = "openai"
API_URL = "https://api.openai.com/v1/responses"
API_KEY_ENV = "OPENAI_API_KEY"
MODEL_ENV = "EGEO_CLOUD_OPENAI_MODEL"
DEFAULT_MODEL = "gpt-4.1-mini"


def parse_response(payload: Dict[str, Any], prompt: str, prices: Mapping[str, float]) -> EngineAnswer:
    """Turn a Responses API body into an :class:`EngineAnswer`."""
    error = payload.get("error")
    if error:
        message = error.get("message") if isinstance(error, dict) else error
        return missing_answer(NAME, prompt, f"OpenAI error: {message}", {"id": payload.get("id"), "error": error})
    status = payload.get("status")
    if status in ("failed", "cancelled"):
        return missing_answer(NAME, prompt, f"OpenAI response {status}", {"id": payload.get("id"), "status": status})

    texts: List[str] = []
    urls: List[str] = []
    citations: List[Dict[str, Any]] = []
    queries: List[str] = []
    searches = 0
    for item in payload.get("output") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "web_search_call":
            searches += 1
            action = item.get("action") or {}
            query = action.get("query") if isinstance(action, dict) else None
            if isinstance(query, str) and query:
                queries.append(query)
            continue
        if kind != "message":
            continue
        for part in item.get("content") or []:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "refusal" and isinstance(part.get("refusal"), str):
                texts.append(part["refusal"])
                continue
            if part.get("type") != "output_text":
                continue
            if isinstance(part.get("text"), str):
                texts.append(part["text"])
            for annotation in part.get("annotations") or []:
                if not isinstance(annotation, dict) or annotation.get("type") != "url_citation":
                    continue
                url = str(annotation.get("url") or "").strip()
                if url:
                    urls.append(url)
                    citations.append({"url": url, "title": annotation.get("title")})

    text = "\n\n".join(chunk for chunk in texts if chunk.strip()).strip()
    if not text and isinstance(payload.get("output_text"), str):
        text = payload["output_text"].strip()
    raw = {
        "id": payload.get("id"),
        "model": payload.get("model"),
        "status": status,
        "usage": payload.get("usage"),
        "web_search_calls": searches,
        "web_search_queries": queries,
        "citations": citations,
        "incomplete_details": payload.get("incomplete_details"),
    }
    if not text:
        return missing_answer(NAME, prompt, f"no answer text (status={status or 'unknown'})", raw)

    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    cost = max(1, searches) * prices.get("per_call", 0.0) + token_cost(
        prices, usage.get("input_tokens"), usage.get("output_tokens")
    )
    return EngineAnswer(
        engine=NAME,
        prompt=prompt,
        status=STATUS_OK,
        text=text,
        cited_urls=dedupe_urls(urls),
        error=None,
        cost_usd=round_usd(cost),
        raw=raw,
    )


class OpenAISearchEngine:
    """ChatGPT-style answers with web search (OpenAI Responses API)."""

    name = NAME

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        transport: Optional[Transport] = None,
        timeout: float = DEFAULT_TIMEOUT,
        prices: Optional[Mapping[str, float]] = None,
    ) -> None:
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.transport: Transport = transport or urllib_transport
        self.timeout = timeout
        self.prices = dict(prices) if prices is not None else resolve_prices(NAME)

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str],
        *,
        transport: Optional[Transport] = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> Optional["OpenAISearchEngine"]:
        key = env_value(env, API_KEY_ENV)
        if not key:
            return None
        return cls(
            key,
            model=env_value(env, MODEL_ENV) or DEFAULT_MODEL,
            transport=transport,
            timeout=timeout,
            prices=resolve_prices(NAME, env),
        )

    def request_body(self, prompt: str) -> Dict[str, Any]:
        return {"model": self.model, "input": prompt, "tools": [{"type": "web_search"}]}

    def ask(self, prompt: str) -> EngineAnswer:
        try:
            result = request_json(
                self.transport,
                "POST",
                API_URL,
                {"Authorization": f"Bearer {self.api_key}"},
                self.request_body(prompt),
                self.timeout,
            )
            if result.payload is None:
                return missing_answer(NAME, prompt, result.error or "no response", result.debug())
            return parse_response(result.payload, prompt, self.prices)
        except Exception as exc:  # noqa: BLE001 - ask() never raises
            return missing_answer(NAME, prompt, short(f"unexpected error: {type(exc).__name__}: {exc}"))
