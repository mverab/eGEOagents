"""REST API under ``/api/v1``: the account's projects, visibility, answers and runs as JSON.

Authentication is an API token (``Authorization: Bearer egeo_...``, see
:mod:`cloud.tokens`); the session cookie is never read here, so these routes need no
CSRF token. Every lookup is scoped to the token's account: another account's project
is a 404 with no data.

The data functions below are shared with the MCP server (:mod:`cloud.mcp`), so both
return the same JSON for the same question.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Iterator, Mapping, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute

from . import dashboard, fixes, projects, tokens, worker
from .clock import Clock, iso
from .metrics import PositionStat, Rate, WindowMetrics, citation_rate, share_of_voice, window_metrics
from .runtime import load_analyses
from .settings import Settings

API_PREFIX = "/api/v1"
DEFAULT_DAYS, MIN_DAYS, MAX_DAYS = 28, 1, 365
DEFAULT_RUNS_LIMIT, MAX_RUNS_LIMIT = 20, 100
SOURCE = "api"
SOURCE_NOTE = (
    "Answers come from the engines' APIs (source: api), which can differ from what their consumer "
    "apps show. Missing answers (failed or timed-out calls) are left out of n and counted in missing; "
    "they are never counted as 'not cited'. Intervals are 95% Wilson intervals."
)

QuotaProvider = Callable[[sqlite3.Connection, str], Mapping[str, int]]
TrackingAllowed = Callable[[sqlite3.Connection, str], bool]

_LABEL_TO_ENGINE = {label: name for name, label in dashboard.ENGINE_LABELS.items()}
_ENGINE_ORDER = list(dashboard.ENGINE_LABELS)


class ApiError(Exception):
    """An error answered as ``{"error": {"code": ..., "message": ...}}`` with ``status``."""

    def __init__(self, status: int, code: str, message: str, headers: Optional[Dict[str, str]] = None) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.headers = headers or {}

    def body(self) -> Dict[str, Any]:
        return error_body(self.code, self.message)


def error_body(code: str, message: str) -> Dict[str, Any]:
    return {"error": {"code": code, "message": message}}


# ---- authentication ------------------------------------------------------------------------


def bearer_token(authorization: Optional[str]) -> Optional[str]:
    """The token of an ``Authorization: Bearer <token>`` header, else None."""
    scheme, _, value = (authorization or "").strip().partition(" ")
    value = value.strip()
    if scheme.lower() != "bearer" or not value or " " in value:
        return None
    return value


def www_authenticate(error: Optional[str] = None) -> Dict[str, str]:
    value = 'Bearer realm="egeo"'
    if error:
        value += f', error="{error}"'
    return {"WWW-Authenticate": value}


def authenticate(conn: sqlite3.Connection, authorization: Optional[str], now: datetime) -> sqlite3.Row:
    """The account of the request's bearer token. Raises ApiError(401) otherwise."""
    raw = bearer_token(authorization)
    if raw is None:
        raise ApiError(401, "unauthorized", "Send an API token as 'Authorization: Bearer <token>'.",
                       www_authenticate())
    account = tokens.account_for_token(conn, raw, now)
    if account is None:
        raise ApiError(401, "invalid_token", "The API token is invalid or was revoked.",
                       www_authenticate("invalid_token"))
    return account


# ---- shared data functions (REST and MCP) ----------------------------------------------------


def check_int(name: str, value: Any, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ApiError(400, "invalid_parameter", f"{name} must be an integer between {low} and {high}.")
    return value


def _project(conn: sqlite3.Connection, account_id: str, project_id: str) -> Dict[str, Any]:
    project = projects.get_project(conn, account_id, str(project_id))
    if project is None:
        raise ApiError(404, "not_found", "Project not found.")
    return project


def _project_summary(project: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "id": project["id"],
        "name": project["name"],
        "domain": project["domain"],
        "brand_terms": list(project["brand_terms"]),
        "created_at": project["created_at"],
    }


def rate_dict(rate: Rate) -> Dict[str, Any]:
    return {"k": rate.k, "n": rate.n, "value": rate.value, "interval": [rate.interval[0], rate.interval[1]],
            "missing": rate.missing}


def position_dict(position: PositionStat) -> Dict[str, Any]:
    return {"n": position.n, "value": position.value, "answers": position.answers, "missing": position.missing}


def metrics_dict(metrics: WindowMetrics) -> Dict[str, Any]:
    return {
        "answers": metrics.answers,
        "n": metrics.n,
        "missing": metrics.missing,
        "citation_rate": rate_dict(metrics.citation_rate),
        "visibility_rate": rate_dict(metrics.visibility_rate),
        "share_of_voice": rate_dict(metrics.share_of_voice),
        "mean_position": position_dict(metrics.mean_position),
    }


def _engine_sort_key(name: str) -> Any:
    return (_ENGINE_ORDER.index(name) if name in _ENGINE_ORDER else len(_ENGINE_ORDER), name)


def list_projects(conn: sqlite3.Connection, account_id: str) -> Dict[str, Any]:
    items = []
    for project in projects.list_projects(conn, account_id):
        items.append({**_project_summary(project), "prompt_count": project["prompt_count"],
                      "competitor_count": project["competitor_count"]})
    return {"projects": items}


def get_project(conn: sqlite3.Connection, account_id: str, project_id: str) -> Dict[str, Any]:
    project = _project(conn, account_id, project_id)
    return {
        **_project_summary(project),
        "competitors": [{"id": c["id"], "domain": c["domain"], "created_at": c["created_at"]}
                        for c in project["competitors"]],
        "prompts": [{"id": p["id"], "text": p["text"], "created_at": p["created_at"]} for p in project["prompts"]],
    }


def visibility(conn: sqlite3.Connection, account_id: str, project_id: str, *, days: Any = DEFAULT_DAYS,
               now: datetime) -> Dict[str, Any]:
    """Citation rate, visibility rate, share of voice and mean position of the project over
    the last ``days`` days, overall and per engine, plus each competitor's citation rate
    and share of voice."""
    days = check_int("days", days, MIN_DAYS, MAX_DAYS)
    project = _project(conn, account_id, project_id)
    since = iso(now - timedelta(days=days))
    window = load_analyses(conn, project["id"], since=since)
    engines = sorted({a.engine for a in window}, key=_engine_sort_key)
    return {
        "project_id": project["id"],
        "domain": project["domain"],
        "source": SOURCE,
        "window": {"days": days, "since": since, "until": iso(now)},
        "overall": metrics_dict(window_metrics(window)),
        "engines": [
            {"engine": e, "label": dashboard.engine_label(e),
             **metrics_dict(window_metrics([a for a in window if a.engine == e]))}
            for e in engines
        ],
        "competitors": [
            {"domain": c["domain"], "citation_rate": rate_dict(citation_rate(window, c["domain"])),
             "share_of_voice": rate_dict(share_of_voice(window, c["domain"]))}
            for c in project["competitors"]
        ],
        "note": SOURCE_NOTE,
    }


def prompt_answers(conn: sqlite3.Connection, account_id: str, project_id: str, prompt_id: str) -> Dict[str, Any]:
    """Every engine's answer to one prompt in the latest finished run that asked it."""
    project = _project(conn, account_id, project_id)
    detail = dashboard.prompt_detail(conn, project, str(prompt_id))
    if detail is None:
        raise ApiError(404, "not_found", "Prompt not found in this project.")
    answers = []
    for answer in detail["answers"]:
        answers.append({
            "engine": _LABEL_TO_ENGINE.get(answer["engine"], answer["engine"]),
            "label": answer["engine"],
            "status": answer["status"],
            "error": answer["error"],
            "cited_urls": list(answer["cited_urls"]),
            "domains": [
                {"domain": d["domain"], "is_project": bool(d["is_project"]), "cited": bool(d["cited"]),
                 "position": d["first_position"], "mentioned": bool(d["mentioned"])}
                for d in answer["domains"]
            ],
            "text": answer["text"],
        })
    prompt = detail["prompt"]
    run = detail["run"]
    return {
        "project_id": project["id"],
        "prompt": {"id": prompt["id"], "text": prompt["text"], "created_at": prompt["created_at"]},
        "run": {"id": run["id"], "finished_at": run["finished_at"]} if run else None,
        "source": SOURCE,
        "answers": answers,
    }


def list_runs(conn: sqlite3.Connection, account_id: str, project_id: str, *,
              limit: Any = DEFAULT_RUNS_LIMIT) -> Dict[str, Any]:
    limit = check_int("limit", limit, 1, MAX_RUNS_LIMIT)
    project = _project(conn, account_id, project_id)
    rows = conn.execute(
        """SELECT r.id, r.kind, r.status, r.skip_reason, r.created_at, r.started_at, r.finished_at,
                  (SELECT COUNT(*) FROM answers a WHERE a.run_id = r.id) AS answers,
                  (SELECT COUNT(*) FROM answers a WHERE a.run_id = r.id AND a.status != 'ok') AS missing
           FROM runs r WHERE r.project_id = ? ORDER BY r.created_at DESC, r.rowid DESC LIMIT ?""",
        (project["id"], limit),
    ).fetchall()
    return {"project_id": project["id"], "runs": [dict(r) for r in rows]}


def queue_run(conn: sqlite3.Connection, account_id: str, project_id: str, *, quotas_for: QuotaProvider,
              tracking_allowed: TrackingAllowed, now: datetime) -> Dict[str, Any]:
    """Queue a manual run: 402 without an active plan, 409 when one is already queued
    or running, 429 at the monthly cap of manual runs."""
    project = _project(conn, account_id, project_id)
    if not tracking_allowed(conn, account_id):
        raise ApiError(402, "plan_required", "Runs need an active plan.")
    quotas = quotas_for(conn, account_id)
    try:
        run_id = worker.enqueue_manual(conn, account_id, project["id"], quotas=quotas, now=now)
    except projects.NotFound:
        raise ApiError(404, "not_found", "Project not found.") from None
    except projects.QuotaExceeded as exc:
        if exc.what == "busy":
            raise ApiError(409, "run_in_progress", exc.message) from None
        raise ApiError(429, "manual_run_limit", exc.message) from None
    left = max(int(quotas.get("manual_runs_per_month", 0)) - worker.manual_runs_this_month(conn, account_id, now), 0)
    return {
        "run": {"id": run_id, "project_id": project["id"], "kind": "manual", "status": "queued",
                "created_at": iso(now)},
        "manual_runs_left": left,
    }


# ---- fixes ---------------------------------------------------------------------------------


def _fix_public(fix: Mapping[str, Any]) -> Dict[str, Any]:
    """A fix as the API shows it: the proposed text only for an offered fix."""
    offered = fix["status"] == fixes.OFFERED
    return {
        "id": fix["id"], "prompt_id": fix.get("prompt_id"), "prompt": fix.get("prompt"), "page_url": fix["page_url"],
        "status": fix["status"], "outcome": fix.get("outcome"), "created_at": fix["created_at"],
        "finished_at": fix.get("finished_at"), "deployed_at": fix.get("deployed_at"),
        "section_heading": fix.get("section_heading") if offered else None,
        "original_text": fix.get("original_text") if offered else None,
        "rewritten_text": fix.get("rewritten_text") if offered else None,
        "attempts": fix.get("attempts"),
        "violations": list(fix.get("violations") or []) if fix["status"] == fixes.WITHHELD else [],
        "sources": list(fix.get("sources") or []),
    }


def list_fix_data(conn: sqlite3.Connection, account_id: str, project_id: str, *, quotas_for: QuotaProvider,
                  env: Mapping[str, str], now: datetime) -> Dict[str, Any]:
    project = _project(conn, account_id, project_id)
    limit = int(quotas_for(conn, account_id).get("fixes_per_month", 0))
    return {
        "project_id": project["id"],
        "available": fixes.fixes_available(env),
        "fixes_left": max(limit - fixes.fixes_this_month(conn, account_id, now), 0),
        "candidates": fixes.candidates(conn, project),
        "fixes": [{"id": f["id"], "prompt": f["prompt"], "page_url": f["page_url"], "status": f["status"],
                   "created_at": f["created_at"], "deployed_at": f["deployed_at"]}
                  for f in fixes.list_fixes(conn, account_id, project["id"])],
    }


def get_fix_data(conn: sqlite3.Connection, account_id: str, project_id: str, fix_id: str) -> Dict[str, Any]:
    project = _project(conn, account_id, project_id)
    fix = fixes.get_fix(conn, account_id, project["id"], str(fix_id))
    if fix is None:
        raise ApiError(404, "not_found", "Fix not found.")
    out = {"fix": _fix_public(fix), "comparison": None}
    comparison = fixes.remeasure(conn, fix, project["domain"])
    if comparison is not None:
        out["comparison"] = {
            "label": "observational", "note": comparison.note,
            "before": {"answers": comparison.before.n, "citation_rate": rate_dict(comparison.before.citation_rate),
                       "visibility_rate": rate_dict(comparison.before.visibility_rate)},
            "after": {"answers": comparison.after.n, "citation_rate": rate_dict(comparison.after.citation_rate),
                      "visibility_rate": rate_dict(comparison.after.visibility_rate)},
        }
    return out


def request_fix_data(conn: sqlite3.Connection, account_id: str, project_id: str, prompt_id: Any, page_url: Any, *,
                     quotas_for: QuotaProvider, env: Mapping[str, str], now: datetime) -> Dict[str, Any]:
    """Queue a fix: 503 when fixes are not configured, 402 without a plan, 429 at the cap."""
    project = _project(conn, account_id, project_id)
    if not isinstance(prompt_id, str) or not prompt_id or not isinstance(page_url, str) or not page_url:
        raise ApiError(400, "invalid_parameter", "prompt_id and page_url are required strings.")
    if not fixes.fixes_available(env):
        raise ApiError(503, "fixes_unavailable", "Fixes are not configured on this instance.")
    quotas = quotas_for(conn, account_id)
    try:
        fix_id = fixes.request_fix(conn, account_id, project["id"], prompt_id, page_url, quotas=quotas, now=now)
    except projects.QuotaExceeded as exc:
        if not int(quotas.get("fixes_per_month", 0)):
            raise ApiError(402, "plan_required", "Fixes need an active plan.") from None
        raise ApiError(429, "fix_limit", exc.message) from None
    except projects.InvalidInput as exc:
        raise ApiError(400, "invalid_parameter", str(exc)) from None
    return get_fix_data(conn, account_id, project["id"], fix_id)


# ---- router -------------------------------------------------------------------------------


def _validation_message(exc: RequestValidationError) -> str:
    for error in exc.errors():
        loc = [str(part) for part in error.get("loc", ()) if part not in ("query", "path", "body")]
        name = ".".join(loc) or "request"
        return f"{name}: {error.get('msg', 'invalid value')}"
    return "Invalid request."


class _ApiRoute(APIRoute):
    """Answers ApiError, NotFound and parameter errors as JSON ``{"error": ...}``,
    including when a dependency (the token check) raises them."""

    def get_route_handler(self) -> Callable[[Request], Any]:
        handler = super().get_route_handler()

        async def wrapped(request: Request) -> Response:
            try:
                return await handler(request)
            except ApiError as exc:
                return JSONResponse(exc.body(), status_code=exc.status, headers=exc.headers)
            except projects.NotFound:
                return JSONResponse(error_body("not_found", "Not found."), status_code=404)
            except RequestValidationError as exc:
                return JSONResponse(error_body("invalid_parameter", _validation_message(exc)), status_code=400)

        return wrapped


def build_router(
    *,
    settings: Settings,
    clock: Clock,
    get_db: Callable[[], Iterator[sqlite3.Connection]],
    quotas_for: QuotaProvider,
    tracking_allowed: TrackingAllowed,
) -> APIRouter:
    router = APIRouter(prefix=API_PREFIX, route_class=_ApiRoute)

    def token_account(request: Request, db: sqlite3.Connection = Depends(get_db)) -> sqlite3.Row:
        return authenticate(db, request.headers.get("authorization"), clock())

    @router.get("/projects")
    def api_list_projects(account: sqlite3.Row = Depends(token_account),
                          db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return list_projects(db, account["id"])

    @router.get("/projects/{project_id}")
    def api_get_project(project_id: str, account: sqlite3.Row = Depends(token_account),
                        db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return get_project(db, account["id"], project_id)

    @router.get("/projects/{project_id}/visibility")
    def api_visibility(project_id: str, days: int = DEFAULT_DAYS, account: sqlite3.Row = Depends(token_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return visibility(db, account["id"], project_id, days=days, now=clock())

    @router.get("/projects/{project_id}/prompts/{prompt_id}/answers")
    def api_prompt_answers(project_id: str, prompt_id: str, account: sqlite3.Row = Depends(token_account),
                           db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return prompt_answers(db, account["id"], project_id, prompt_id)

    @router.get("/projects/{project_id}/runs")
    def api_list_runs(project_id: str, limit: int = DEFAULT_RUNS_LIMIT, account: sqlite3.Row = Depends(token_account),
                      db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return list_runs(db, account["id"], project_id, limit=limit)

    @router.post("/projects/{project_id}/runs", status_code=202)
    def api_queue_run(project_id: str, account: sqlite3.Row = Depends(token_account),
                      db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return queue_run(db, account["id"], project_id, quotas_for=quotas_for,
                         tracking_allowed=tracking_allowed, now=clock())

    @router.get("/projects/{project_id}/fixes")
    def api_list_fixes(project_id: str, account: sqlite3.Row = Depends(token_account),
                       db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return list_fix_data(db, account["id"], project_id, quotas_for=quotas_for, env=settings.env, now=clock())

    @router.get("/projects/{project_id}/fixes/{fix_id}")
    def api_get_fix(project_id: str, fix_id: str, account: sqlite3.Row = Depends(token_account),
                    db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        return get_fix_data(db, account["id"], project_id, fix_id)

    @router.post("/projects/{project_id}/fixes", status_code=202)
    async def api_request_fix(project_id: str, request: Request, account: sqlite3.Row = Depends(token_account),
                              db: sqlite3.Connection = Depends(get_db)) -> Dict[str, Any]:
        try:
            body = await request.json()
        except ValueError:
            raise ApiError(400, "invalid_parameter", "The body must be JSON: {\"prompt_id\": ..., \"page_url\": ...}.") from None
        if not isinstance(body, dict):
            raise ApiError(400, "invalid_parameter", "The body must be a JSON object.")
        return await run_in_threadpool(request_fix_data, db, account["id"], project_id, body.get("prompt_id"),
                                       body.get("page_url"), quotas_for=quotas_for, env=settings.env, now=clock())

    return router


__all__ = [
    "API_PREFIX",
    "ApiError",
    "authenticate",
    "bearer_token",
    "build_router",
    "get_fix_data",
    "get_project",
    "list_fix_data",
    "list_projects",
    "list_runs",
    "prompt_answers",
    "queue_run",
    "request_fix_data",
    "visibility",
]
