"""Perplexity adapter: the Sonar chat completions API.

``POST https://api.perplexity.ai/chat/completions`` with
``{"model": "sonar", "messages": [{"role": "user", "content": prompt}]}``.

Parsing:

* text — ``choices[0].message.content`` (a string, or a list of ``text``
  parts); ``<think>…</think>`` blocks from reasoning models are dropped so
  their scratch work is not read as a mention;
* cited URLs — ``citations`` (list of URLs, older field) followed by
  ``search_results[].url`` (newer field), in order, de-duplicated by page. The
  two usually list the same sources in the same order;
* cost — ``usage.cost.total_cost`` when Perplexity reports it, else
  :data:`cloud.engines.DEFAULT_PRICES` ``["perplexity"]``: the request fee plus
  ``usage.prompt_tokens`` / ``usage.completion_tokens``.

No choices or empty content is a missing answer.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional

from . import (
    DEFAULT_TIMEOUT,
    STATUS_OK,
    EngineAnswer,
    Transport,
    dedupe_urls,
    env_value,
    missing_answer,
    number,
    request_json,
    resolve_prices,
    round_usd,
    short,
    token_cost,
    urllib_transport,
)

NAME = "perplexity"
API_URL = "https://api.perplexity.ai/chat/completions"
API_KEY_ENV = "PERPLEXITY_API_KEY"
MODEL_ENV = "EGEO_CLOUD_PERPLEXITY_MODEL"
DEFAULT_MODEL = "sonar"

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict) and part.get("type", "text") == "text"
        )
    return ""


def _estimate(payload: Dict[str, Any], prices: Mapping[str, float]) -> float:
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    reported = usage.get("cost")
    if isinstance(reported, dict) and number(reported.get("total_cost")) > 0:
        return number(reported["total_cost"])
    return prices.get("per_call", 0.0) + token_cost(
        prices, usage.get("prompt_tokens"), usage.get("completion_tokens")
    )


def parse_response(payload: Dict[str, Any], prompt: str, prices: Mapping[str, float]) -> EngineAnswer:
    """Turn a Sonar chat completion body into an :class:`EngineAnswer`."""
    if payload.get("error"):
        error = payload["error"]
        message = error.get("message") if isinstance(error, dict) else error
        return missing_answer(NAME, prompt, f"Perplexity error: {message}", {"id": payload.get("id"), "error": error})

    choices = payload.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    text = _THINK_RE.sub("", _content_text(message.get("content"))).strip()

    urls: List[str] = []
    for url in payload.get("citations") or []:
        if isinstance(url, str):
            urls.append(url)
    search_results = []
    for result in payload.get("search_results") or []:
        if isinstance(result, dict) and isinstance(result.get("url"), str):
            urls.append(result["url"])
            search_results.append({"url": result["url"], "title": result.get("title"), "date": result.get("date")})

    raw = {
        "id": payload.get("id"),
        "model": payload.get("model"),
        "usage": payload.get("usage"),
        "finish_reason": choice.get("finish_reason"),
        "citations": [url for url in payload.get("citations") or [] if isinstance(url, str)],
        "search_results": search_results,
    }
    if not text:
        return missing_answer(NAME, prompt, "no answer text", raw)
    return EngineAnswer(
        engine=NAME,
        prompt=prompt,
        status=STATUS_OK,
        text=text,
        cited_urls=dedupe_urls(urls),
        error=None,
        cost_usd=round_usd(_estimate(payload, prices)),
        raw=raw,
    )


class PerplexityEngine:
    """Perplexity Sonar answers with their source list."""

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
    ) -> Optional["PerplexityEngine"]:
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
        return {"model": self.model, "messages": [{"role": "user", "content": prompt}]}

    def ask(self, prompt: str) -> EngineAnswer:
        try:
            result = request_json(
                self.transport,
                "POST",
                API_URL,
                {"Authorization": f"Bearer {self.api_key}", "X-Pplx-Integration": "egeoagents"},
                self.request_body(prompt),
                self.timeout,
            )
            if result.payload is None:
                return missing_answer(NAME, prompt, result.error or "no response", result.debug())
            return parse_response(result.payload, prompt, self.prices)
        except Exception as exc:  # noqa: BLE001 - ask() never raises
            return missing_answer(NAME, prompt, short(f"unexpected error: {type(exc).__name__}: {exc}"))
