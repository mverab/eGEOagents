"""Google AI Overview adapter, through the same provider as ``collectors/ai_overview.py``.

Provider, endpoint, request and key are the collector's: GoAnyAPI
``POST https://api.goanyapi.com/api/v1/google-ai-overview`` with
``{"query": prompt, "output": "json"}`` and ``Authorization: Bearer
$GOANYAPI_API_KEY``. The difference is that the HTTP call goes through the
injectable :data:`cloud.engines.Transport`. The response is parsed by the
collector's own ``parse_ai_overview_response`` (loaded lazily with
``egeo.loop.load_collector``), so the hosted app and ``egeo loop collect
ai_overview`` read the same answer text and the same ordered, de-duplicated
citation list from a given body.

**No AI Overview is an answer, not a failure.** When Google shows no AI
Overview for the query (``feature_available: false``) the collector records a
valid observation; this adapter likewise returns ``status="ok"`` with empty
``text`` and ``cited_urls`` and ``raw["available"] = False``, so the absence is
counted (nobody was cited) and can be filtered on. Only transport failures,
non-2xx statuses, unparseable bodies and a ``code`` other than ``"ok"`` are
missing answers.

Cost: GoAnyAPI reports ``costCredits`` but no USD conversion, so ``cost_usd``
is ``costCredits × per_credit`` from :data:`cloud.engines.DEFAULT_PRICES`
``["ai_overview"]`` (``credits_per_call`` when the response reports none);
``per_credit`` is an assumed constant documented there.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, Mapping, Optional

from . import (
    DEFAULT_TIMEOUT,
    STATUS_OK,
    EngineAnswer,
    Transport,
    env_value,
    missing_answer,
    number,
    request_json,
    resolve_prices,
    round_usd,
    short,
    urllib_transport,
)

NAME = "ai_overview"
# Same values as collectors/ai_overview.py (API_URL, API_KEY_ENV); a test keeps them in sync.
API_URL = "https://api.goanyapi.com/api/v1/google-ai-overview"
API_KEY_ENV = "GOANYAPI_API_KEY"

_collector_module: Any = None
_collector_lock = threading.Lock()


def collector() -> Any:
    """The ``collectors/ai_overview.py`` module, loaded once."""
    global _collector_module
    if _collector_module is None:
        with _collector_lock:
            if _collector_module is None:
                from egeo.loop import load_collector

                _collector_module = load_collector("ai_overview")
    return _collector_module


def parse_response(payload: Dict[str, Any], prompt: str, prices: Mapping[str, float]) -> EngineAnswer:
    """Turn a GoAnyAPI ``google-ai-overview`` body into an :class:`EngineAnswer`."""
    try:
        record = collector().parse_ai_overview_response(payload, prompt, "")
    except Exception as exc:  # noqa: BLE001 - CollectorError and malformed bodies alike
        return missing_answer(
            NAME, prompt, f"GoAnyAPI: {exc}", {"code": payload.get("code"), "message": payload.get("message")}
        )
    citations = [
        {"position": c.get("position"), "url": c.get("url"), "domain": c.get("domain"), "title": c.get("title")}
        for c in record.get("citations") or []
    ]
    credits = number(record.get("cost_credits")) or prices.get("credits_per_call", 0.0)
    return EngineAnswer(
        engine=NAME,
        prompt=prompt,
        status=STATUS_OK,
        text=str(record.get("answer") or ""),
        cited_urls=tuple(str(c["url"]) for c in citations if c.get("url")),
        error=None,
        cost_usd=round_usd(credits * prices.get("per_credit", 0.0)),
        raw={
            "available": bool(record.get("available")),
            "citations": citations,
            "cost_credits": record.get("cost_credits"),
            "remaining_credits": record.get("remaining_credits"),
        },
    )


class AIOverviewEngine:
    """Google's AI Overview block for a query, via GoAnyAPI."""

    name = NAME

    def __init__(
        self,
        api_key: str,
        *,
        transport: Optional[Transport] = None,
        timeout: float = DEFAULT_TIMEOUT,
        prices: Optional[Mapping[str, float]] = None,
    ) -> None:
        self.api_key = api_key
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
    ) -> Optional["AIOverviewEngine"]:
        key = env_value(env, API_KEY_ENV)
        if not key:
            return None
        return cls(key, transport=transport, timeout=timeout, prices=resolve_prices(NAME, env))

    def request_body(self, prompt: str) -> Dict[str, Any]:
        return {"query": prompt, "output": "json"}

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
