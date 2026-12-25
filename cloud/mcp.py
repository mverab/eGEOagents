"""MCP server at ``/mcp``: Streamable HTTP transport, stateless, JSON responses only.

Implemented with the standard library on FastAPI (no ``mcp`` SDK in the app). Each
``POST /mcp`` carries one JSON-RPC 2.0 message and is answered with one
``application/json`` response (or ``202 Accepted`` with no body for a notification or a
response). There is no session (no ``Mcp-Session-Id``) and no server-to-client stream:
``GET /mcp`` and ``DELETE /mcp`` answer ``405``.

* Authentication: the same API tokens as the REST API (``Authorization: Bearer
  egeo_...``); a missing or invalid token is a ``401`` with ``WWW-Authenticate``.
* ``Origin``: a request that carries one must come from the app's own base URL
  (DNS-rebinding protection the transport spec requires); others get ``403``.
* Protocol versions: ``initialize`` echoes the client's version when it is in
  :data:`SUPPORTED_PROTOCOL_VERSIONS`, else answers :data:`LATEST_PROTOCOL_VERSION`.
  Later requests may send ``MCP-Protocol-Version``; an unsupported value is a ``400``.
* Methods: ``initialize``, ``ping``, ``tools/list``, ``tools/call``; notifications are
  accepted and ignored. Batches (JSON arrays) are refused.
* Tools mirror the REST endpoints and return the same JSON (see :mod:`cloud.api`) as
  ``structuredContent`` and as one text block. Invalid arguments and API errors
  (404, 402, 409, 429, ...) are tool results with ``isError: true``; an unknown tool
  or malformed params is a JSON-RPC ``-32602``.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple, Union
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from egeo import __version__

from . import api
from .clock import Clock
from .settings import Settings

log = logging.getLogger("egeo.cloud.mcp")

MCP_PATH = "/mcp"
SERVER_NAME = "egeo-cloud"
# Newest first. Streamable HTTP exists from 2025-03-26 on, so older revisions are not offered.
SUPPORTED_PROTOCOL_VERSIONS: Tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26")
LATEST_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]
PROTOCOL_VERSION_HEADER = "mcp-protocol-version"
MAX_BODY_BYTES = 256_000

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
UNAUTHORIZED = -32001  # implementation-defined server error: missing or invalid token

RequestId = Union[str, int]

INSTRUCTIONS = (
    "Read-only access to the AI-search visibility data of the projects in this account, plus "
    "queue_run to start a manual tracking run (it counts against the monthly cap). Rates come "
    "with their sample size n, a 95% Wilson interval and the number of missing answers; a "
    "missing answer is a failed engine call, never 'not cited'. Answers come from the engines' "
    "APIs (source: api)."
)

_PROJECT_ID = {"type": "string", "minLength": 1, "maxLength": 100, "description": "Project id (prj_...)."}

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_projects",
        "title": "List projects",
        "description": "The account's projects: id, name, domain, brand terms and prompt and competitor counts.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_project",
        "title": "Get a project",
        "description": "One project with its competitors and prompts (ids and texts).",
        "inputSchema": {
            "type": "object",
            "properties": {"project_id": _PROJECT_ID},
            "required": ["project_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_visibility",
        "title": "Get visibility metrics",
        "description": (
            "Citation rate, visibility rate (cited or mentioned), share of voice and mean citation position "
            "of the project over the last `days` days, overall and per engine, plus each competitor's "
            "citation rate and share of voice. Each rate is {k, n, value, interval: [low, high], missing}; "
            "value is null when n is 0."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": _PROJECT_ID,
                "days": {"type": "integer", "minimum": api.MIN_DAYS, "maximum": api.MAX_DAYS,
                         "default": api.DEFAULT_DAYS, "description": "Window length in days."},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_prompt_answers",
        "title": "Get answers to a prompt",
        "description": (
            "Every engine's answer to one prompt in the latest finished run: status, error, cited URLs, "
            "per tracked domain whether it was cited (and at which position) or mentioned, and the text."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": _PROJECT_ID,
                "prompt_id": {"type": "string", "minLength": 1, "maxLength": 100,
                              "description": "Prompt id (prm_...), from get_project."},
            },
            "required": ["project_id", "prompt_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "list_runs",
        "title": "List runs",
        "description": "The project's most recent tracking runs with status (queued, running, done, skipped, failed) "
                       "and skip_reason.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": _PROJECT_ID,
                "limit": {"type": "integer", "minimum": 1, "maximum": api.MAX_RUNS_LIMIT,
                          "default": api.DEFAULT_RUNS_LIMIT, "description": "How many runs, newest first."},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "queue_run",
        "title": "Queue a manual run",
        "description": (
            "Queue a manual run of every prompt on every engine. Needs an active plan, counts against the "
            "monthly cap of manual runs, and is refused while a run is already queued or running. Results "
            "appear in a few minutes; check list_runs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"project_id": _PROJECT_ID},
            "required": ["project_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
                        "openWorldHint": False},
    },
]
TOOLS += [
    {
        "name": "list_fixes",
        "title": "List fixes",
        "description": ("Prompts where an engine cites other pages and not the project (fix candidates, with the "
                        "engines and cited URLs), the fixes already requested, and how many are left this month."),
        "inputSchema": {"type": "object", "properties": {"project_id": _PROJECT_ID},
                        "required": ["project_id"], "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_fix",
        "title": "Get a fix",
        "description": ("One fix: its status (queued, running, rewritten, withheld, no_fix, error), the current and "
                        "proposed section text when it passed the fidelity check, the violations when it was withheld, "
                        "and an observational before/after comparison once it is marked deployed."),
        "inputSchema": {"type": "object", "properties": {
            "project_id": _PROJECT_ID,
            "fix_id": {"type": "string", "minLength": 1, "maxLength": 100, "description": "Fix id (fix_...)."}},
            "required": ["project_id", "fix_id"], "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "request_fix",
        "title": "Request a fix",
        "description": ("Queue a fix: rewrite one section of a page on the project's domain for a prompt, kept only "
                        "if it passes the fidelity check (one repair attempt). Counts against the monthly fixes. "
                        "Ready in a few minutes; check get_fix."),
        "inputSchema": {"type": "object", "properties": {
            "project_id": _PROJECT_ID,
            "prompt_id": {"type": "string", "minLength": 1, "maxLength": 100, "description": "Prompt id (prm_...)."},
            "page_url": {"type": "string", "minLength": 1, "maxLength": 2000,
                         "description": "The project's page that should answer the prompt."}},
            "required": ["project_id", "prompt_id", "page_url"], "additionalProperties": False},
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
                        "openWorldHint": True},
    },
]
_TOOLS_BY_NAME = {tool["name"]: tool for tool in TOOLS}


class InvalidArguments(ValueError):
    pass


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def negotiate_version(requested: Any) -> str:
    return requested if requested in SUPPORTED_PROTOCOL_VERSIONS else LATEST_PROTOCOL_VERSION


def validate_arguments(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> Dict[str, Any]:
    """Check arguments against one of the tool schemas above (the subset they use) and
    fill in defaults. Raises InvalidArguments with a message for the model."""
    properties: Mapping[str, Any] = schema.get("properties", {})
    for key in schema.get("required", ()):
        if key not in arguments:
            raise InvalidArguments(f"Missing required argument '{key}'.")
    clean: Dict[str, Any] = {}
    for key, value in arguments.items():
        spec = properties.get(key)
        if spec is None:
            allowed = ", ".join(properties) or "none"
            raise InvalidArguments(f"Unknown argument '{key}' (allowed: {allowed}).")
        if spec["type"] == "string":
            low, high = spec.get("minLength", 0), spec.get("maxLength", 10**6)
            if not isinstance(value, str) or not low <= len(value) <= high:
                raise InvalidArguments(f"'{key}' must be a string of {low} to {high} characters.")
        elif spec["type"] == "integer":
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            if isinstance(value, bool) or not isinstance(value, int):
                raise InvalidArguments(f"'{key}' must be an integer.")
            low, high = spec.get("minimum"), spec.get("maximum")
            if (low is not None and value < low) or (high is not None and value > high):
                raise InvalidArguments(f"'{key}' must be between {low} and {high}.")
        clean[key] = value
    for key, spec in properties.items():
        if key not in clean and "default" in spec:
            clean[key] = spec["default"]
    return clean


def tool_result(data: Dict[str, Any], *, is_error: bool = False) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
        "structuredContent": data,
        "isError": is_error,
    }


def tool_error(code: str, message: str) -> Dict[str, Any]:
    return tool_result(api.error_body(code, message), is_error=True)


def _origin(value: str, *, strict: bool = True) -> Optional[str]:
    """``scheme://host[:port]`` in lower case, default ports dropped; None if not an origin.
    ``strict`` (an ``Origin`` header) refuses a path, query, fragment or credentials;
    otherwise (the base URL) they are ignored."""
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return None
    if strict and (parts.path or parts.query or parts.fragment or "@" in parts.netloc):
        return None
    if ":" in host:
        host = f"[{host}]"
    if port is None or (scheme, port) in (("http", 80), ("https", 443)):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def _accepts_json(accept: Optional[str]) -> bool:
    if not accept:
        return True
    types = {part.split(";", 1)[0].strip().lower() for part in accept.split(",")}
    return bool(types & {"application/json", "application/*", "*/*"})


def build_router(
    *,
    settings: Settings,
    clock: Clock,
    get_db: Callable[[], Iterator[sqlite3.Connection]],
    quotas_for: api.QuotaProvider,
    tracking_allowed: api.TrackingAllowed,
) -> APIRouter:
    router = APIRouter()
    own_origin = _origin(settings.base_url, strict=False)
    server_info = {"name": SERVER_NAME, "title": settings.app_name, "version": __version__}

    def http_error(status: int, code: int, message: str, *, request_id: Optional[RequestId] = None,
                   headers: Optional[Dict[str, str]] = None, data: Any = None) -> Response:
        error: Dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": error}, status_code=status,
                            headers=headers)

    def call_tool(conn: sqlite3.Connection, account_id: str, name: str, args: Dict[str, Any],
                  now: datetime) -> Dict[str, Any]:
        if name == "list_projects":
            return api.list_projects(conn, account_id)
        if name == "get_project":
            return api.get_project(conn, account_id, args["project_id"])
        if name == "get_visibility":
            return api.visibility(conn, account_id, args["project_id"], days=args["days"], now=now)
        if name == "get_prompt_answers":
            return api.prompt_answers(conn, account_id, args["project_id"], args["prompt_id"])
        if name == "list_runs":
            return api.list_runs(conn, account_id, args["project_id"], limit=args["limit"])
        if name == "queue_run":
            return api.queue_run(conn, account_id, args["project_id"], quotas_for=quotas_for,
                                 tracking_allowed=tracking_allowed, now=now)
        if name == "list_fixes":
            return api.list_fix_data(conn, account_id, args["project_id"], quotas_for=quotas_for,
                                     env=settings.env, now=now)
        if name == "get_fix":
            return api.get_fix_data(conn, account_id, args["project_id"], args["fix_id"])
        if name == "request_fix":
            return api.request_fix_data(conn, account_id, args["project_id"], args["prompt_id"], args["page_url"],
                                        quotas_for=quotas_for, env=settings.env, now=now)
        raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")  # pragma: no cover - checked before

    def dispatch(conn: sqlite3.Connection, account: sqlite3.Row, method: str, params: Any) -> Dict[str, Any]:
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise RpcError(INVALID_PARAMS, "params must be an object.")
        if method == "initialize":
            requested = params.get("protocolVersion")
            if not isinstance(requested, str):
                raise RpcError(INVALID_PARAMS, "initialize needs params.protocolVersion (a string).")
            return {
                "protocolVersion": negotiate_version(requested),
                "capabilities": {"tools": {}},
                "serverInfo": dict(server_info),
                "instructions": INSTRUCTIONS,
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in _TOOLS_BY_NAME:
                raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}" if isinstance(name, str)
                               else "tools/call needs params.name (a string).")
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            if not isinstance(arguments, dict):
                raise RpcError(INVALID_PARAMS, "params.arguments must be an object.")
            try:
                args = validate_arguments(_TOOLS_BY_NAME[name]["inputSchema"], arguments)
            except InvalidArguments as exc:
                return tool_error("invalid_arguments", str(exc))
            try:
                return tool_result(call_tool(conn, account["id"], name, args, clock()))
            except api.ApiError as exc:
                return tool_error(exc.code, exc.message)
        raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def handle(conn: sqlite3.Connection, account: sqlite3.Row, request_id: RequestId, method: str,
               params: Any) -> Dict[str, Any]:
        try:
            result = dispatch(conn, account, method, params)
        except RpcError as exc:
            error: Dict[str, Any] = {"code": exc.code, "message": exc.message}
            if exc.data is not None:
                error["data"] = exc.data
            return {"jsonrpc": "2.0", "id": request_id, "error": error}
        except Exception:  # noqa: BLE001 - a bug answers -32603 instead of dropping the request
            log.exception("MCP %s failed", method)
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": INTERNAL_ERROR, "message": "Internal error"}}
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    async def read_body(request: Request) -> Optional[bytes]:
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return None
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY_BYTES:
                return None
        return bytes(body)

    @router.post(MCP_PATH)
    async def mcp_post(request: Request, db: sqlite3.Connection = Depends(get_db)) -> Response:
        origin = request.headers.get("origin")
        if origin is not None and (own_origin is None or _origin(origin) != own_origin):
            return http_error(403, INVALID_REQUEST, "Forbidden: this Origin may not use the MCP endpoint.")
        try:
            account = await run_in_threadpool(api.authenticate, db, request.headers.get("authorization"), clock())
        except api.ApiError as exc:
            return http_error(exc.status, UNAUTHORIZED, exc.message, headers=exc.headers)
        if not _accepts_json(request.headers.get("accept")):
            return http_error(406, INVALID_REQUEST, "Not Acceptable: this server answers with application/json.")
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            return http_error(415, INVALID_REQUEST, "Unsupported Media Type: send application/json.")
        body = await read_body(request)
        if body is None:
            return http_error(413, INVALID_REQUEST, f"Request body over {MAX_BODY_BYTES} bytes.")
        try:
            message = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            return http_error(400, PARSE_ERROR, "Parse error: the body is not valid JSON.")
        if isinstance(message, list):
            return http_error(400, INVALID_REQUEST, "Batch requests are not supported; send one message per POST.")
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return http_error(400, INVALID_REQUEST, "Invalid Request: expected a JSON-RPC 2.0 object.")

        method = message.get("method")
        has_id = "id" in message
        request_id = message.get("id")
        valid_id = isinstance(request_id, (str, int)) and not isinstance(request_id, bool)
        if method is None:
            if has_id and ("result" in message or "error" in message):
                return Response(status_code=202)  # a response to a server request: none are sent
            return http_error(400, INVALID_REQUEST, "Invalid Request: no method.")
        if not isinstance(method, str) or (has_id and not valid_id):
            return http_error(400, INVALID_REQUEST, "Invalid Request: method must be a string and id a "
                              "string or an integer.", request_id=request_id if valid_id else None)

        if method != "initialize":
            version = request.headers.get(PROTOCOL_VERSION_HEADER)
            if version is not None and version not in SUPPORTED_PROTOCOL_VERSIONS:
                return http_error(
                    400, INVALID_REQUEST, f"Unsupported MCP-Protocol-Version: {version}",
                    request_id=request_id if valid_id else None,
                    data={"supported": list(SUPPORTED_PROTOCOL_VERSIONS), "requested": version},
                )
        if not has_id:
            return Response(status_code=202)  # notifications (initialized, cancelled, ...) need no answer

        reply = await run_in_threadpool(handle, db, account, request_id, method, message.get("params"))
        return JSONResponse(reply)

    @router.api_route(MCP_PATH, methods=["GET", "DELETE"])
    def mcp_not_allowed() -> Response:
        return http_error(405, INVALID_REQUEST, "Method Not Allowed: this server has no stream or session; "
                          "POST JSON-RPC messages.", headers={"Allow": "POST"})

    return router


__all__ = [
    "LATEST_PROTOCOL_VERSION",
    "MCP_PATH",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "TOOLS",
    "build_router",
    "negotiate_version",
    "validate_arguments",
]
