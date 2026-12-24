"""Gemini adapter: ``generateContent`` grounded with Google Search.

``POST https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent``
with ``{"contents": [{"role": "user", "parts": [{"text": prompt}]}],
"tools": [{"google_search": {}}]}``; the key goes in the ``x-goog-api-key``
header (never in the URL, so it cannot leak into an error message or a log).

Parsing:

* text — the non-thought ``text`` parts of ``candidates[0].content``,
  concatenated (Gemini splits one answer across parts);
* cited URLs — ``candidates[0].groundingMetadata.groundingChunks[].web``, in
  the order Gemini lists them, de-duplicated (see below);
* cost — :data:`cloud.engines.DEFAULT_PRICES` ``["gemini"]``: the grounding fee
  per request plus ``usageMetadata`` tokens (prompt + tool-use prompt tokens as
  input; candidate + thinking tokens as output).

**Redirect URLs.** ``web.uri`` is usually an opaque, expiring redirect
(``https://vertexaisearch.cloud.google.com/grounding-api-redirect/…``) whose
host says nothing about the source, while ``web.title`` usually holds the
source's domain (``"pcmag.com"``). For each chunk this adapter records one
``cited_urls`` entry:

* ``uri`` unchanged when it is not a redirect;
* ``https://<title-domain>/`` when it is a redirect and ``title`` looks like a
  domain, so domain matching in :mod:`cloud.extract` works;
* the redirect ``uri`` itself when the title is not a domain (keeps the
  position count honest; it matches no tracked domain).

The redirect is not followed (that would cost one more request per citation
and the target page is not needed for domain-level metrics). Every chunk's raw
``uri`` and ``title`` and the URL chosen are kept in ``raw["citations"]``.
Because a redirect citation is reduced to its domain, two pages of the same
site collapse into one ``cited_urls`` entry.

No candidates (for example a blocked prompt) or no answer text is a missing
answer.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import quote, urlparse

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

NAME = "gemini"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
API_KEY_ENV = "GEMINI_API_KEY"
MODEL_ENV = "EGEO_CLOUD_GEMINI_MODEL"
DEFAULT_MODEL = "gemini-2.5-flash"
REDIRECT_HOSTS = frozenset({"vertexaisearch.cloud.google.com"})

_DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")


def api_url(model: str) -> str:
    name = model[len("models/"):] if model.startswith("models/") else model
    return f"{API_BASE}/{quote(name, safe='.-_')}:generateContent"


def title_domain(title: Any) -> Optional[str]:
    """The domain a grounding chunk title names (``"www.PCMag.com"`` → ``pcmag.com``), or None."""
    value = str(title or "").strip().lower().rstrip(".")
    if value.startswith("www."):
        value = value[4:]
    return value if _DOMAIN_RE.match(value) else None


def is_redirect(uri: str) -> bool:
    try:
        host = (urlparse(uri).hostname or "").lower()
    except ValueError:
        return False
    return host in REDIRECT_HOSTS


def citation_url(uri: str, title: Any) -> str:
    """The ``cited_urls`` entry for one grounding chunk (see the module docstring)."""
    if uri and not is_redirect(uri):
        return uri
    domain = title_domain(title)
    if domain:
        return f"https://{domain}/"
    return uri


def _grounding(candidate: Dict[str, Any]) -> Tuple[List[str], List[Dict[str, Any]], List[str]]:
    metadata = candidate.get("groundingMetadata")
    if not isinstance(metadata, dict):
        return [], [], []
    urls: List[str] = []
    citations: List[Dict[str, Any]] = []
    for chunk in metadata.get("groundingChunks") or []:
        web = chunk.get("web") if isinstance(chunk, dict) else None
        if not isinstance(web, dict):
            continue
        uri = str(web.get("uri") or "").strip()
        title = web.get("title")
        url = citation_url(uri, title)
        if not url:
            continue
        urls.append(url)
        citations.append({"uri": uri, "title": title, "url": url})
    queries = [q for q in metadata.get("webSearchQueries") or [] if isinstance(q, str)]
    return urls, citations, queries


def parse_response(payload: Dict[str, Any], prompt: str, prices: Mapping[str, float]) -> EngineAnswer:
    """Turn a ``generateContent`` body into an :class:`EngineAnswer`."""
    if payload.get("error"):
        error = payload["error"]
        message = error.get("message") if isinstance(error, dict) else error
        return missing_answer(NAME, prompt, f"Gemini error: {message}", {"error": error})

    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        feedback = payload.get("promptFeedback") if isinstance(payload.get("promptFeedback"), dict) else {}
        reason = feedback.get("blockReason")
        error = f"prompt blocked: {reason}" if reason else "no candidates in response"
        return missing_answer(NAME, prompt, error, {"promptFeedback": feedback or None})

    candidate = candidates[0]
    content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
    text = "".join(
        part["text"]
        for part in content.get("parts") or []
        if isinstance(part, dict) and isinstance(part.get("text"), str) and not part.get("thought")
    ).strip()
    urls, citations, queries = _grounding(candidate)
    usage = payload.get("usageMetadata") if isinstance(payload.get("usageMetadata"), dict) else {}
    raw = {
        "responseId": payload.get("responseId"),
        "modelVersion": payload.get("modelVersion"),
        "finishReason": candidate.get("finishReason"),
        "usageMetadata": usage or None,
        "webSearchQueries": queries,
        "citations": citations,
    }
    if not text:
        return missing_answer(NAME, prompt, f"no answer text (finishReason={candidate.get('finishReason')})", raw)

    cost = prices.get("per_call", 0.0) + token_cost(
        prices,
        number(usage.get("promptTokenCount")) + number(usage.get("toolUsePromptTokenCount")),
        number(usage.get("candidatesTokenCount")) + number(usage.get("thoughtsTokenCount")),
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


class GeminiEngine:
    """Gemini answers grounded with Google Search."""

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
    ) -> Optional["GeminiEngine"]:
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
        return {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "tools": [{"google_search": {}}],
        }

    def ask(self, prompt: str) -> EngineAnswer:
        try:
            result = request_json(
                self.transport,
                "POST",
                api_url(self.model),
                {"x-goog-api-key": self.api_key},
                self.request_body(prompt),
                self.timeout,
            )
            if result.payload is None:
                return missing_answer(NAME, prompt, result.error or "no response", result.debug())
            return parse_response(result.payload, prompt, self.prices)
        except Exception as exc:  # noqa: BLE001 - ask() never raises
            return missing_answer(NAME, prompt, short(f"unexpected error: {type(exc).__name__}: {exc}"))
