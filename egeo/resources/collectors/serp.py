#!/usr/bin/env python3
"""SERP collector: position history for your queries, from the Brave Search API,
the SerpBase Google Search API, the Serply Google Search API, GoAnyAPI, or
Search1API through Monid.

Deterministic, zero LLM calls. One record per query per pass, appended to
``$EGEO_HOME/data/serp/<query-slug>.jsonl``::

    {"v": 1, "ts": "...Z", "query": "...", "engine": "brave",
     "results": [{"position": 1, "url": "...", "domain": "...", "title": "..."}, ...],
     "target_domain": "example.com", "target_position": 3 | null}

The engine is selected with ``--engine brave|serpbase|serply|goanyapi|monid`` (or
``collectors.serp.engine`` in config.yaml; default ``brave``):

- ``brave`` — Brave Search API over HTTP directly (``BRAVE_API_KEY``).
- ``serpbase`` — SerpBase Google Search API (``SERPBASE_API_KEY``): Google
  organic results (plus AI Overviews on the SERP) as JSON, no browser.
- ``serply`` — Serply Google Search API (``SERPLY_API_KEY``): Google organic
  results as JSON over a GET request, no browser.
- ``goanyapi`` — GoAnyAPI Google SERP API (``GOANYAPI_API_KEY``): structured
  organic results as JSON over a GET request, no browser.
- ``monid`` — Baidu web results from Search1API's ``/search`` endpoint,
  requested through Monid's ``POST /v1/run`` API (``MONID_API_KEY``). Monid is
  a third-party intermediary: it receives each query and forwards it to
  Search1API. No other engine here reports Baidu positions.

All are called over their HTTP API directly (``BRAVE_API_KEY`` /
``SERPBASE_API_KEY`` / ``SERPLY_API_KEY`` / ``GOANYAPI_API_KEY`` /
``MONID_API_KEY``) rather than through an MCP: a cron-launched collector
has no agent, hence no MCP. Live passes are paced at ≤1 query/second and
refuse to exceed ``budgets.queries_per_day``.

Usage::

    python collectors/serp.py                       # queries from config.yaml
    python collectors/serp.py --query "best geo tool"
    python collectors/serp.py --engine serpbase     # Google SERP via SerpBase
    python collectors/serp.py --engine goanyapi     # Google SERP via GoAnyAPI
    python collectors/serp.py --engine monid        # Baidu SERP via Search1API through Monid
    python collectors/serp.py --fixture collectors/fixtures/serp_brave_response.json
    python collectors/serp.py --engine serpbase --fixture collectors/fixtures/serp_serpbase_response.json
    python collectors/serp.py --engine serply --fixture collectors/fixtures/serp_serply_response.json
    python collectors/serp.py --engine goanyapi --fixture collectors/fixtures/serp_goanyapi_response.json
    python collectors/serp.py --engine monid --fixture collectors/fixtures/serp_monid_response.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode, urlparse

if __package__ in (None, ""):  # executed as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _common as common  # noqa: E402
from egeo import workspace  # noqa: E402

SCHEMA_VERSION = 1
COLLECTOR = "serp"
ENGINE = "brave"
API_URL = "https://api.search.brave.com/res/v1/web/search"
API_KEY_ENV = "BRAVE_API_KEY"
SERPBASE_ENGINE = "serpbase"
SERPBASE_API_URL = "https://api.serpbase.dev/google/search"
SERPBASE_API_KEY_ENV = "SERPBASE_API_KEY"
SERPLY_ENGINE = "serply"
SERPLY_API_URL = "https://api.serply.io/v1/search"
SERPLY_API_KEY_ENV = "SERPLY_API_KEY"
GOANYAPI_ENGINE = "goanyapi"
GOANYAPI_API_URL = "https://api.goanyapi.com/api/v1/serp"
GOANYAPI_API_KEY_ENV = "GOANYAPI_API_KEY"
MONID_ENGINE = "monid"
MONID_API_URL = "https://api.monid.ai"
MONID_API_KEY_ENV = "MONID_API_KEY"
MONID_PROVIDER = "search1api"
MONID_ENDPOINT = "/search"
MONID_SEARCH_SERVICE = "baidu"
BAIDU_AD_HOSTS = ("www.baidu.com", "baidu.com")
BAIDU_AD_PATH = "/baidu.php"
MONID_FINAL_STATES = ("COMPLETED", "FAILED", "BLOCKED", "TIMED_OUT", "STOPPED")
MONID_POLL_SECONDS = 2.0
MONID_RUN_TIMEOUT_SECONDS = 60.0
ENGINES = (ENGINE, SERPBASE_ENGINE, SERPLY_ENGINE, GOANYAPI_ENGINE, MONID_ENGINE)
API_KEY_ENVS = {
    ENGINE: API_KEY_ENV,
    SERPBASE_ENGINE: SERPBASE_API_KEY_ENV,
    SERPLY_ENGINE: SERPLY_API_KEY_ENV,
    GOANYAPI_ENGINE: GOANYAPI_API_KEY_ENV,
    MONID_ENGINE: MONID_API_KEY_ENV,
}
MAX_RESULTS = 10
MIN_SECONDS_BETWEEN_QUERIES = 1.0


def _normalize_domain(host: str) -> str:
    host = (host or "").strip().lower().rstrip(".")
    return host[4:] if host.startswith("www.") else host


def _domain_of(url: str) -> str:
    try:
        return _normalize_domain(urlparse(url).hostname or "")
    except ValueError:
        return ""


def parse_brave_response(payload: Dict[str, Any], query: str, target_domain: str) -> Dict[str, Any]:
    """Turn a Brave web-search body into one versioned observation record.

    No interpretation: positions are the order Brave returned, the target
    position is the first result whose domain matches, or ``None``.
    """
    web = payload.get("web") or {}
    raw_results = web.get("results") or []
    if not isinstance(raw_results, list):
        raise common.CollectorError(f"unexpected Brave payload for {query!r}: web.results is not a list")

    results: List[Dict[str, Any]] = []
    for index, item in enumerate(raw_results[:MAX_RESULTS], start=1):
        if not isinstance(item, dict):
            raise common.CollectorError(f"unexpected Brave payload for {query!r}: result is not an object")
        url = str(item.get("url", ""))
        results.append(
            {
                "position": index,
                "url": url,
                "domain": _domain_of(url),
                "title": str(item.get("title", "")),
            }
        )

    target = _normalize_domain(target_domain)
    target_position = None
    if target:
        for result in results:
            if result["domain"] == target or result["domain"].endswith("." + target):
                target_position = result["position"]
                break

    return {
        "v": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query": query,
        "engine": ENGINE,
        "results": results,
        "target_domain": target or None,
        "target_position": target_position,
    }


def parse_serpbase_response(payload: Dict[str, Any], query: str, target_domain: str) -> Dict[str, Any]:
    """Turn a SerpBase ``/google/search`` body into one versioned observation record.

    Same contract as :func:`parse_brave_response`: positions are the rank
    Google returned (``rank``; ``position`` is the normalized alias), the
    target position is the first result whose domain matches, or ``None``.
    """
    if payload.get("status") != 0:
        raise common.CollectorError(
            f"SerpBase API reported status {payload.get('status')!r} for {query!r} "
            f"(request_id={payload.get('request_id')!r})"
        )
    raw_results = payload.get("organic") or []
    if not isinstance(raw_results, list):
        raise common.CollectorError(f"unexpected SerpBase payload for {query!r}: organic is not a list")

    results: List[Dict[str, Any]] = []
    for index, item in enumerate(raw_results[:MAX_RESULTS], start=1):
        if not isinstance(item, dict):
            raise common.CollectorError(f"unexpected SerpBase payload for {query!r}: result is not an object")
        url = str(item.get("link") or item.get("url") or "")
        results.append(
            {
                "position": int(item.get("rank") or index),
                "url": url,
                "domain": _domain_of(url),
                "title": str(item.get("title", "")),
            }
        )

    target = _normalize_domain(target_domain)
    target_position = None
    if target:
        for result in results:
            if result["domain"] == target or result["domain"].endswith("." + target):
                target_position = result["position"]
                break

    return {
        "v": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query": query,
        "engine": SERPBASE_ENGINE,
        "results": results,
        "target_domain": target or None,
        "target_position": target_position,
    }


def parse_serply_response(payload: Dict[str, Any], query: str, target_domain: str) -> Dict[str, Any]:
    """Turn a Serply ``/v1/search`` body into one versioned observation record.

    Same contract as :func:`parse_brave_response`: positions are the rank
    Google returned (``realPosition``), the target position is the first
    result whose domain matches, or ``None``.
    """
    if payload.get("detail"):
        raise common.CollectorError(f"Serply API reported {payload.get('detail')!r} for {query!r}")
    raw_results = payload.get("results") or []
    if not isinstance(raw_results, list):
        raise common.CollectorError(f"unexpected Serply payload for {query!r}: results is not a list")

    results: List[Dict[str, Any]] = []
    for index, item in enumerate(raw_results[:MAX_RESULTS], start=1):
        if not isinstance(item, dict):
            raise common.CollectorError(f"unexpected Serply payload for {query!r}: result is not an object")
        url = str(item.get("link", ""))
        results.append(
            {
                "position": int(item.get("realPosition") or item.get("position") or index),
                "url": url,
                "domain": _domain_of(url),
                "title": str(item.get("title", "")),
            }
        )

    target = _normalize_domain(target_domain)
    target_position = None
    if target:
        for result in results:
            if result["domain"] == target or result["domain"].endswith("." + target):
                target_position = result["position"]
                break

    return {
        "v": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query": query,
        "engine": SERPLY_ENGINE,
        "results": results,
        "target_domain": target or None,
        "target_position": target_position,
    }


def parse_goanyapi_response(payload: Dict[str, Any], query: str, target_domain: str) -> Dict[str, Any]:
    """Normalize GoAnyAPI's documented ``data.result.organic`` module."""
    if payload.get("code") != "ok":
        raise common.CollectorError(f"GoAnyAPI reported {payload.get('code')!r} for {query!r}")
    data = payload.get("data")
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, dict):
        raise common.CollectorError(f"unexpected GoAnyAPI payload for {query!r}: data.result is not an object")
    raw_results = result.get("organic", [])
    if raw_results is None:
        raw_results = []
    if not isinstance(raw_results, list):
        raise common.CollectorError(f"unexpected GoAnyAPI payload for {query!r}: organic is not a list")

    results: List[Dict[str, Any]] = []
    for index, item in enumerate(raw_results[:MAX_RESULTS], start=1):
        if not isinstance(item, dict):
            raise common.CollectorError(f"unexpected GoAnyAPI payload for {query!r}: result is not an object")
        url = item.get("link")
        rank = item.get("rank", index)
        if not isinstance(url, str) or not url:
            raise common.CollectorError(f"unexpected GoAnyAPI payload for {query!r}: organic link is missing")
        try:
            position = int(rank)
        except (TypeError, ValueError) as exc:
            raise common.CollectorError(f"unexpected GoAnyAPI payload for {query!r}: organic rank is invalid") from exc
        if position < 1:
            raise common.CollectorError(f"unexpected GoAnyAPI payload for {query!r}: organic rank is invalid")
        results.append({
            "position": position,
            "url": url,
            "domain": _domain_of(url),
            "title": str(item.get("title") or ""),
        })

    target = _normalize_domain(target_domain)
    target_position = next(
        (item["position"] for item in results if target and (item["domain"] == target or item["domain"].endswith("." + target))),
        None,
    )
    return {
        "v": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query": query,
        "engine": GOANYAPI_ENGINE,
        "results": results,
        "target_domain": target or None,
        "target_position": target_position,
    }


def _is_baidu_ad(url: str) -> bool:
    """A Baidu sponsored result: its link goes through ``www.baidu.com/baidu.php``."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return (parsed.hostname or "").lower() in BAIDU_AD_HOSTS and parsed.path == BAIDU_AD_PATH


def parse_monid_response(payload: Dict[str, Any], query: str, target_domain: str) -> Dict[str, Any]:
    """Normalize a finished Monid run of Search1API's ``/search`` endpoint.

    The results sit under ``output.results`` in rank order with no rank field,
    so a result's position is its order among the organic results, as with
    Brave. Baidu's sponsored results (links through ``www.baidu.com/baidu.php``)
    are dropped before counting. A run that did not complete, or that
    Search1API answered with an HTTP error, is rejected.
    """
    run_status = payload.get("status")
    if run_status != "COMPLETED":
        reason = payload.get("reason") or payload.get("error") or payload.get("message")
        raise common.CollectorError(
            f"Monid run {payload.get('runId')!r} ended {run_status!r} for {query!r}"
            + (f": {str(reason)[:300]}" if reason else "")
        )
    provider = payload.get("providerResponse")
    if provider is None:
        provider = {}
    if not isinstance(provider, dict):
        raise common.CollectorError(f"unexpected Monid payload for {query!r}: providerResponse is not an object")
    http_status = provider.get("httpStatus")
    if http_status is not None and (isinstance(http_status, bool) or not isinstance(http_status, int)):
        raise common.CollectorError(
            f"unexpected Monid payload for {query!r}: providerResponse.httpStatus is not an integer"
        )
    if http_status == 429:
        raise common.CollectorError("Search1API rate limit hit through Monid (HTTP 429); retry later or lower the cadence.")
    if http_status is not None and http_status >= 400:
        error = provider.get("error")
        raise common.CollectorError(
            f"Search1API returned HTTP {http_status} through Monid for {query!r}"
            + (f": {str(error)[:300]}" if error else "")
        )
    output = payload.get("output")
    if not isinstance(output, dict):
        raise common.CollectorError(f"unexpected Monid payload for {query!r}: output is not an object")
    raw_results = output.get("results")
    if raw_results is None:
        raw_results = []
    if not isinstance(raw_results, list):
        raise common.CollectorError(f"unexpected Monid payload for {query!r}: output.results is not a list")

    results: List[Dict[str, Any]] = []
    for item in raw_results:
        if not isinstance(item, dict):
            raise common.CollectorError(f"unexpected Monid payload for {query!r}: result is not an object")
        url = item.get("link")
        if not isinstance(url, str) or not url:
            raise common.CollectorError(f"unexpected Monid payload for {query!r}: result link is missing")
        if _is_baidu_ad(url):
            continue
        results.append({"position": len(results) + 1, "url": url, "domain": _domain_of(url), "title": str(item.get("title") or "")})
        if len(results) == MAX_RESULTS:
            break

    target = _normalize_domain(target_domain)
    target_position = next(
        (item["position"] for item in results if target and (item["domain"] == target or item["domain"].endswith("." + target))),
        None,
    )
    return {
        "v": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query": query,
        "engine": MONID_ENGINE,
        "results": results,
        "target_domain": target or None,
        "target_position": target_position,
    }


def fetch_brave(query: str, api_key: str, count: int = MAX_RESULTS) -> Dict[str, Any]:
    """Call the Brave Search API and return the parsed JSON body."""
    url = f"{API_URL}?{urlencode({'q': query, 'count': count})}"
    status, body = common.http_get(
        url,
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
    )
    if status == 401 or status == 403:
        raise common.CollectorError(
            f"Brave API rejected the request (HTTP {status}). Check ${API_KEY_ENV}."
        )
    if status == 429:
        raise common.CollectorError("Brave API rate limit hit (HTTP 429); retry later or lower the cadence.")
    if status != 200:
        raise common.CollectorError(f"Brave API returned HTTP {status} for {query!r}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise common.CollectorError(f"Brave API returned invalid JSON for {query!r}: {exc}") from exc
    if not isinstance(payload, dict):
        raise common.CollectorError(f"Brave API returned a non-object body for {query!r}")
    return payload


def fetch_serpbase(query: str, api_key: str, count: int = MAX_RESULTS) -> Dict[str, Any]:
    """Call the SerpBase Google Search API and return the parsed JSON body.

    SerpBase is a POST JSON API (``X-API-Key`` header); the response envelope
    is ``{"status": 0, "request_id": "...", "organic": [...]}``.
    """
    url = SERPBASE_API_URL
    status, body = common.http_post(
        url,
        headers={"Content-Type": "application/json", "X-API-Key": api_key},
        payload={"q": query, "hl": "en", "gl": "us", "device": "default"},
    )
    if status == 401 or status == 403:
        raise common.CollectorError(
            f"SerpBase API rejected the request (HTTP {status}). Check ${SERPBASE_API_KEY_ENV}."
        )
    if status == 429:
        raise common.CollectorError("SerpBase API rate limit hit (HTTP 429); retry later or lower the cadence.")
    if status != 200:
        raise common.CollectorError(f"SerpBase API returned HTTP {status} for {query!r}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise common.CollectorError(f"SerpBase API returned invalid JSON for {query!r}: {exc}") from exc
    if not isinstance(payload, dict):
        raise common.CollectorError(f"SerpBase API returned a non-object body for {query!r}")
    return payload


def fetch_serply(query: str, api_key: str, count: int = MAX_RESULTS) -> Dict[str, Any]:
    """Call the Serply Google Search API and return the parsed JSON body.

    Serply is a GET API (``X-Api-Key`` header, so the key never appears in a
    URL); the response envelope is ``{"results": [...], ...}`` and errors
    carry a ``detail`` string. One call returns one Google page (``num`` <= 10).
    """
    url = f"{SERPLY_API_URL}?{urlencode({'q': query, 'num': min(count, MAX_RESULTS), 'gl': 'us'})}"
    status, body = common.http_get(
        url,
        headers={"Accept": "application/json", "X-Api-Key": api_key},
    )
    if status == 401 or status == 403:
        raise common.CollectorError(
            f"Serply API rejected the request (HTTP {status}). Check ${SERPLY_API_KEY_ENV}."
        )
    if status == 429:
        raise common.CollectorError("Serply API rate limit hit (HTTP 429); retry later or lower the cadence.")
    if status != 200:
        raise common.CollectorError(f"Serply API returned HTTP {status} for {query!r}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise common.CollectorError(f"Serply API returned invalid JSON for {query!r}: {exc}") from exc
    if not isinstance(payload, dict):
        raise common.CollectorError(f"Serply API returned a non-object body for {query!r}")
    return payload


def fetch_goanyapi(query: str, api_key: str) -> Dict[str, Any]:
    """Call the documented GoAnyAPI Google web SERP endpoint."""
    url = f"{GOANYAPI_API_URL}?{urlencode({'q': query, 'gl': 'us', 'hl': 'en', 'search_type': 'web'})}"
    status, body = common.http_get(
        url,
        headers={"Accept": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    if status in (401, 403):
        raise common.CollectorError(f"GoAnyAPI rejected the request (HTTP {status}). Check ${GOANYAPI_API_KEY_ENV}.")
    if status == 402:
        raise common.CollectorError("GoAnyAPI credits are insufficient (HTTP 402). Check the account balance.")
    if status == 429:
        raise common.CollectorError("GoAnyAPI rate limit hit (HTTP 429); retry later or lower the cadence.")
    if status != 200:
        raise common.CollectorError(f"GoAnyAPI returned HTTP {status} for {query!r}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise common.CollectorError(f"GoAnyAPI returned invalid JSON for {query!r}: {exc}") from exc
    if not isinstance(payload, dict):
        raise common.CollectorError(f"GoAnyAPI returned a non-object body for {query!r}")
    return payload


def _monid_body(status: int, body: str, query: str) -> Dict[str, Any]:
    """Check one Monid API answer and return its JSON object."""
    if status in (401, 403):
        raise common.CollectorError(f"Monid API rejected the request (HTTP {status}). Check ${MONID_API_KEY_ENV}.")
    if status == 429:
        raise common.CollectorError("Monid API rate limit hit (HTTP 429); retry later or lower the cadence.")
    if status not in (200, 202):
        raise common.CollectorError(f"Monid API returned HTTP {status} for {query!r}: {body[:300]}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise common.CollectorError(f"Monid API returned invalid JSON for {query!r}: {exc}") from exc
    if not isinstance(payload, dict):
        raise common.CollectorError(f"Monid API returned a non-object body for {query!r}")
    return payload


def fetch_monid(query: str, api_key: str, count: int = MAX_RESULTS) -> Dict[str, Any]:
    """Run Search1API's ``/search`` (Baidu web results) through Monid and return the run body.

    ``POST /v1/run`` usually answers with the finished run. A run still going
    is read again from ``GET /v1/runs/<runId>`` every ``MONID_POLL_SECONDS``
    until it ends; after ``MONID_RUN_TIMEOUT_SECONDS`` the pass fails.
    """
    headers = {"Accept": "application/json", "Authorization": f"Bearer {api_key}"}
    status, body = common.http_post(
        f"{MONID_API_URL}/v1/run",
        headers=headers,
        payload={
            "provider": MONID_PROVIDER,
            "endpoint": MONID_ENDPOINT,
            "input": {"body": {"query": query, "max_results": count, "search_service": MONID_SEARCH_SERVICE}},
        },
    )
    run = _monid_body(status, body, query)
    if run.get("status") in MONID_FINAL_STATES:
        return run
    run_id = run.get("runId")
    if not isinstance(run_id, str) or not run_id:
        raise common.CollectorError(f"Monid API returned an unfinished run without a runId for {query!r}")
    deadline = time.monotonic() + MONID_RUN_TIMEOUT_SECONDS
    while run.get("status") not in MONID_FINAL_STATES:
        if time.monotonic() >= deadline:
            raise common.CollectorError(
                f"Monid run {run_id!r} did not finish within {MONID_RUN_TIMEOUT_SECONDS:.0f}s for {query!r}"
            )
        time.sleep(MONID_POLL_SECONDS)
        status, body = common.http_get(f"{MONID_API_URL}/v1/runs/{quote(run_id, safe='')}", headers=headers)
        run = _monid_body(status, body, query)
    return run


def load_fixture(path: Path) -> Dict[str, Any]:
    """Read a recorded Brave response body from disk (fixture mode)."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise common.CollectorError(f"fixture not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise common.CollectorError(f"fixture is not valid JSON: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise common.CollectorError(f"fixture must contain a JSON object: {path}")
    return payload


def collect(
    *,
    queries: List[str],
    target_domain: str,
    home: Path,
    fixture: Optional[Path] = None,
    budget: Optional[int] = None,
    engine: str = ENGINE,
) -> Dict[str, Any]:
    """Run one pass over ``queries``. Returns a machine-readable summary."""
    if not queries:
        raise common.CollectorError(
            "no queries configured: add collectors.serp.queries to "
            f"{home / workspace.CONFIG_NAME} or pass --query"
        )
    if engine not in ENGINES:
        raise common.CollectorError(
            f"unknown SERP engine {engine!r}: choose from " + ", ".join(f"'{name}'" for name in ENGINES)
        )

    key_env = API_KEY_ENVS[engine]
    api_key = os.environ.get(key_env, "").strip()
    if fixture is None and not api_key:
        raise common.CollectorError(
            f"${key_env} is not set. Export a {engine} API key, or run with "
            "--fixture <recorded-response.json> for an offline pass."
        )

    paths = {query: common.stream_path(COLLECTOR, common.slugify(query), home) for query in queries}
    if budget:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        already = common.count_today(sorted(workspace.data_dir(COLLECTOR, home).glob("*.jsonl")), today)
        if already + len(queries) > budget:
            raise common.CollectorError(
                f"budgets.queries_per_day={budget} would be exceeded: "
                f"{already} recorded today + {len(queries)} requested. "
                "Raise the budget in config.yaml or shorten the query list."
            )

    payload_cache = load_fixture(fixture) if fixture is not None else None
    written: List[Dict[str, Any]] = []
    for index, query in enumerate(queries):
        if payload_cache is not None:
            payload = payload_cache
        else:
            if index:
                time.sleep(MIN_SECONDS_BETWEEN_QUERIES)
            if engine == SERPBASE_ENGINE:
                payload = fetch_serpbase(query, api_key)
            elif engine == SERPLY_ENGINE:
                payload = fetch_serply(query, api_key)
            elif engine == GOANYAPI_ENGINE:
                payload = fetch_goanyapi(query, api_key)
            elif engine == MONID_ENGINE:
                payload = fetch_monid(query, api_key)
            else:
                payload = fetch_brave(query, api_key)
        if engine == SERPBASE_ENGINE:
            record = parse_serpbase_response(payload, query, target_domain)
        elif engine == SERPLY_ENGINE:
            record = parse_serply_response(payload, query, target_domain)
        elif engine == GOANYAPI_ENGINE:
            record = parse_goanyapi_response(payload, query, target_domain)
        elif engine == MONID_ENGINE:
            record = parse_monid_response(payload, query, target_domain)
        else:
            record = parse_brave_response(payload, query, target_domain)
        common.append_record(paths[query], record)
        written.append({"query": query, "stream": str(paths[query]), "target_position": record["target_position"]})

    positions = [item["target_position"] for item in written]
    found = sum(1 for value in positions if value is not None)
    summary = (
        f"{len(written)} query observation(s), target ranked in {found}/{len(written)}"
        f"{' (fixture mode)' if fixture is not None else ''}, outcome=success"
    )
    log_line = common.log_pass(COLLECTOR, summary, home=home)
    return {"collector": COLLECTOR, "observations": written, "log": log_line}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--query",
        action="append",
        dest="queries",
        help="Query to collect (repeatable). Default: collectors.serp.queries from config.yaml.",
    )
    parser.add_argument(
        "--target-domain",
        default=None,
        help="Domain to report a position for. Default: collectors.serp.target_domain.",
    )
    parser.add_argument(
        "--engine",
        choices=list(ENGINES),
        default=None,
        help=f"SERP source engine: '{ENGINE}' (Brave Search API), '{SERPBASE_ENGINE}' "
        f"(SerpBase Google Search API), '{SERPLY_ENGINE}' (Serply Google Search API), "
        f"'{GOANYAPI_ENGINE}' (GoAnyAPI Google SERP API), "
        f"or '{MONID_ENGINE}' (Search1API Baidu web results through Monid, MONID_API_KEY). "
        f"Default: collectors.serp.engine from config.yaml, else '{ENGINE}'.",
    )
    parser.add_argument(
        "--fixture",
        default=None,
        help="Replay a recorded response JSON file instead of calling the API (offline). "
        "Use a matching serp_<engine>_response.json fixture for an offline pass.",
    )
    parser.add_argument("--json", action="store_true", help="Print the machine-readable summary.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    home = common.ensure_workspace()
    try:
        config = workspace.load_config(home)
        project = workspace.load_project_config(home)
    except (OSError, ValueError) as exc:
        return common.fail(str(exc))

    inputs = workspace.project_inputs(project, config)
    queries = args.queries or inputs["queries"]
    target_domain = args.target_domain or str(inputs["target_domain"] or "")
    engine = args.engine or str(workspace.config_get(config, "collectors.serp.engine", ENGINE) or ENGINE)
    budget = workspace.config_get(config, "budgets.queries_per_day", None)

    try:
        result = collect(
            queries=[str(query) for query in queries],
            target_domain=target_domain,
            home=home,
            fixture=Path(args.fixture).expanduser() if args.fixture else None,
            budget=int(budget) if budget else None,
            engine=engine,
        )
    except common.CollectorError as exc:
        return common.fail(str(exc))

    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for item in result["observations"]:
            position = item["target_position"]
            print(f"✓ {item['query']}: target position {position if position else '—'} → {item['stream']}")
        print(result["log"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
