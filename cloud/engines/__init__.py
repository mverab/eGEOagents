"""Engine adapters: ask an AI engine a prompt, get its answer text and cited URLs.

One adapter per engine, all returning :class:`EngineAnswer` (contract in
``cloud/README.md``). Adapters call the providers' HTTPS APIs through an
injectable :data:`Transport`, so tests replay recorded responses and never touch
the network. No SDKs: the default transport is :func:`urllib_transport`.

Failure policy: any transport exception, timeout, non-2xx status, unparseable
body or provider-reported error becomes ``status="missing"`` with a short
``error``. ``ask()`` never raises, and a missing answer is never counted as
"not cited" (see :mod:`cloud.extract` and :mod:`cloud.metrics`). Adapters do
not retry; the caller (worker) decides whether to try again.

Prices: every number used for ``cost_usd`` lives in :data:`DEFAULT_PRICES`, and
each entry can be overridden with ``EGEO_CLOUD_PRICE_<ENGINE>_<FIELD>`` (for
example ``EGEO_CLOUD_PRICE_OPENAI_INPUT_PER_M=0.5``). They are estimates for
budgeting and usage caps, not invoices. A missing answer costs ``0.0``.
"""
from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Protocol, Tuple

from egeo.decide import _normalize_url

#: ``transport(method, url, headers, body, timeout) -> (status_code, response_body)``.
Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Tuple[int, bytes]]

STATUS_OK = "ok"
STATUS_MISSING = "missing"
ENGINE_NAMES = ("openai", "perplexity", "gemini", "ai_overview")

USER_AGENT = "egeo-cloud/1.0 (+https://github.com/mverab/eGEOagents)"
TIMEOUT_ENV = "EGEO_CLOUD_ENGINE_TIMEOUT"
DEFAULT_TIMEOUT = 60.0
PRICE_ENV_PREFIX = "EGEO_CLOUD_PRICE_"

#: USD estimates, in one place. Fields:
#:
#: * ``per_call`` — fixed fee per request: OpenAI's web search tool call
#:   (charged once per request, or once per ``web_search_call`` when the model
#:   searched more than once), Perplexity's request fee (low search context),
#:   Gemini's Google Search grounding fee (charged on every request).
#: * ``input_per_m`` / ``output_per_m`` — per million tokens, from the
#:   response's usage block when present. Defaults are the list prices of the
#:   default models (``gpt-4.1-mini``, ``sonar``, ``gemini-2.5-flash``); Gemini
#:   thinking tokens count as output.
#: * ``per_credit`` / ``credits_per_call`` — GoAnyAPI bills AI Overview calls in
#:   credits and reports ``costCredits`` (3 per call at the time of writing) but
#:   exposes no USD conversion. ``per_credit`` is an assumed constant; set
#:   ``EGEO_CLOUD_PRICE_AI_OVERVIEW_PER_CREDIT`` to your plan's real rate.
#:   ``credits_per_call`` is used when a response reports no credits.
#:
#: Perplexity responses that report ``usage.cost.total_cost`` use that figure
#: instead of the estimate.
DEFAULT_PRICES: Dict[str, Dict[str, float]] = {
    "openai": {"per_call": 0.010, "input_per_m": 0.40, "output_per_m": 1.60},
    "perplexity": {"per_call": 0.005, "input_per_m": 1.00, "output_per_m": 1.00},
    "gemini": {"per_call": 0.014, "input_per_m": 0.30, "output_per_m": 2.50},
    "ai_overview": {"per_credit": 0.001, "credits_per_call": 3.0},
}

_MAX_ERROR_CHARS = 200
_MAX_BODY_SNIPPET = 500


@dataclass(frozen=True)
class EngineAnswer:
    """One engine's answer to one prompt.

    ``status`` is ``"ok"`` or ``"missing"`` (failure, timeout, quota). A
    missing answer has ``text == ""``, no ``cited_urls`` and a short ``error``;
    it is never counted as "not cited".
    """

    engine: str
    prompt: str
    status: str
    text: str
    cited_urls: Tuple[str, ...]
    error: Optional[str] = None
    cost_usd: float = 0.0
    raw: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in (STATUS_OK, STATUS_MISSING):
            raise ValueError(f"status must be 'ok' or 'missing', not {self.status!r}")
        object.__setattr__(self, "cited_urls", tuple(str(url) for url in self.cited_urls))

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    def to_dict(self) -> Dict[str, Any]:
        """JSON-serialisable form (``cited_urls`` as a list)."""
        return {
            "engine": self.engine,
            "prompt": self.prompt,
            "status": self.status,
            "text": self.text,
            "cited_urls": list(self.cited_urls),
            "error": self.error,
            "cost_usd": self.cost_usd,
            "raw": self.raw,
        }


class Engine(Protocol):
    name: str

    def ask(self, prompt: str) -> EngineAnswer: ...


# --------------------------------------------------------------------------- #
# transport
# --------------------------------------------------------------------------- #
def urllib_transport(
    method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float
) -> Tuple[int, bytes]:
    """Default :data:`Transport` over ``urllib.request`` (honours ``HTTPS_PROXY``).

    HTTP error responses are returned with their status and body; network
    failures and timeouts raise (``urllib.error.URLError``, ``TimeoutError``,
    ``OSError``) and the adapters turn them into missing answers.
    """
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as exc:
        try:
            data = exc.read() if exc.fp else b""
        except OSError:
            data = b""
        return int(exc.code), data or b""


@dataclass(frozen=True)
class HttpResult:
    """Outcome of :func:`request_json`: a JSON object, or a short error."""

    payload: Optional[Dict[str, Any]]
    error: Optional[str]
    status: int = 0
    body_snippet: str = ""

    def debug(self) -> Dict[str, Any]:
        """``raw`` for a missing answer: HTTP status and the start of the body."""
        return {"http_status": self.status, "body": self.body_snippet}


def short(text: Any, limit: int = _MAX_ERROR_CHARS) -> str:
    """Collapse whitespace and cut to ``limit`` characters."""
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _provider_message(payload: Any) -> str:
    """Best-effort error message from an OpenAI/Gemini/Perplexity/GoAnyAPI body."""
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error.get("status") or error.get("code") or "")
    if isinstance(error, str):
        return error
    detail = payload.get("detail")
    if isinstance(detail, str):
        return detail
    message = payload.get("message")
    return str(message) if isinstance(message, str) else ""


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in str(exc).lower()


def request_json(
    transport: Transport,
    method: str,
    url: str,
    headers: Dict[str, str],
    payload: Optional[Dict[str, Any]],
    timeout: float,
) -> HttpResult:
    """Send ``payload`` as JSON and decode a JSON object back. Never raises."""
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    sent_headers = {"User-Agent": USER_AGENT, "Accept": "application/json", **headers}
    if body is not None:
        sent_headers.setdefault("Content-Type", "application/json")
    try:
        status, raw = transport(method, url, sent_headers, body, timeout)
    except Exception as exc:  # noqa: BLE001 - every transport failure is a missing answer
        if _is_timeout(exc):
            return HttpResult(None, f"timeout after {timeout:g}s")
        reason = getattr(exc, "reason", None) or exc
        return HttpResult(None, short(f"network error: {type(exc).__name__}: {reason}"))

    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    raw = raw or b""
    text = raw.decode("utf-8", errors="replace")
    snippet = text[:_MAX_BODY_SNIPPET]
    try:
        decoded: Any = json.loads(text) if text.strip() else None
        parse_error = None if text.strip() else "empty response body"
    except ValueError:
        decoded, parse_error = None, "invalid JSON response"

    if not 200 <= int(status) < 300:
        message = _provider_message(decoded)
        error = f"HTTP {status}" + (f": {message}" if message else "")
        return HttpResult(None, short(error), int(status), snippet)
    if parse_error:
        return HttpResult(None, parse_error, int(status), snippet)
    if not isinstance(decoded, dict):
        return HttpResult(None, "unexpected response: not a JSON object", int(status), snippet)
    return HttpResult(decoded, None, int(status), snippet)


# --------------------------------------------------------------------------- #
# helpers shared by the adapters
# --------------------------------------------------------------------------- #
def missing_answer(
    engine: str, prompt: str, error: str, raw: Optional[Dict[str, Any]] = None
) -> EngineAnswer:
    return EngineAnswer(
        engine=engine,
        prompt=prompt,
        status=STATUS_MISSING,
        text="",
        cited_urls=(),
        error=short(error) or "unknown error",
        cost_usd=0.0,
        raw=raw or {},
    )


def dedupe_urls(urls: Iterable[Any]) -> Tuple[str, ...]:
    """Keep the first occurrence of each cited page, in order.

    Page identity is ``egeo.decide._normalize_url`` (the collectors' citation
    key): case-insensitive host, no ``www.``, no tracking parameters such as
    ``utm_source=openai``, no trailing slash. The URL kept is the one given.
    """
    seen = set()
    kept: List[str] = []
    for url in urls:
        text = str(url or "").strip()
        if not text:
            continue
        key = _normalize_url(text) or text
        if key in seen:
            continue
        seen.add(key)
        kept.append(text)
    return tuple(kept)


def env_value(env: Mapping[str, str], name: str) -> str:
    return str(env.get(name) or "").strip()


def env_float(env: Mapping[str, str], name: str, default: float) -> float:
    value = env_value(env, name)
    if not value:
        return default
    try:
        number = float(value)
    except ValueError:
        return default
    return number if number >= 0 else default


def resolve_prices(engine: str, env: Optional[Mapping[str, str]] = None) -> Dict[str, float]:
    """:data:`DEFAULT_PRICES` for ``engine`` with ``EGEO_CLOUD_PRICE_*`` overrides."""
    prices = dict(DEFAULT_PRICES[engine])
    for key, default in list(prices.items()):
        prices[key] = env_float(env or {}, f"{PRICE_ENV_PREFIX}{engine}_{key}".upper(), default)
    return prices


def number(value: Any) -> float:
    """A non-negative number from a usage field, else 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value) if value > 0 else 0.0


def token_cost(prices: Mapping[str, float], input_tokens: Any, output_tokens: Any) -> float:
    return (
        number(input_tokens) * prices.get("input_per_m", 0.0)
        + number(output_tokens) * prices.get("output_per_m", 0.0)
    ) / 1_000_000


def round_usd(value: float) -> float:
    return round(value, 6)


# --------------------------------------------------------------------------- #
# factory
# --------------------------------------------------------------------------- #
from .ai_overview import AIOverviewEngine  # noqa: E402  (adapters import the helpers above)
from .gemini import GeminiEngine  # noqa: E402
from .openai_search import OpenAISearchEngine  # noqa: E402
from .perplexity import PerplexityEngine  # noqa: E402

_ADAPTERS = (OpenAISearchEngine, PerplexityEngine, GeminiEngine, AIOverviewEngine)


def build_engines(env: Mapping[str, str], transport: Optional[Transport] = None) -> Dict[str, Engine]:
    """Only engines whose keys are present in env.

    Keys: ``OPENAI_API_KEY``, ``PERPLEXITY_API_KEY``, ``GEMINI_API_KEY``,
    ``GOANYAPI_API_KEY`` (Google AI Overview). Models come from
    ``EGEO_CLOUD_<ENGINE>_MODEL``; the request timeout from
    ``EGEO_CLOUD_ENGINE_TIMEOUT`` (seconds, default 60). Result keys follow
    :data:`ENGINE_NAMES` order.
    """
    timeout = env_float(env, TIMEOUT_ENV, DEFAULT_TIMEOUT) or DEFAULT_TIMEOUT
    engines: Dict[str, Engine] = {}
    for adapter in _ADAPTERS:
        engine = adapter.from_env(env, transport=transport, timeout=timeout)
        if engine is not None:
            engines[engine.name] = engine
    return engines


__all__ = [
    "AIOverviewEngine",
    "DEFAULT_PRICES",
    "DEFAULT_TIMEOUT",
    "ENGINE_NAMES",
    "Engine",
    "EngineAnswer",
    "GeminiEngine",
    "HttpResult",
    "OpenAISearchEngine",
    "PerplexityEngine",
    "STATUS_MISSING",
    "STATUS_OK",
    "Transport",
    "build_engines",
    "dedupe_urls",
    "missing_answer",
    "request_json",
    "resolve_prices",
    "token_cost",
    "urllib_transport",
]
