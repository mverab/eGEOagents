"""Hosted app MCP server (POST /mcp, Streamable HTTP, stateless JSON-RPC): version
negotiation, tools, errors, bearer auth, account scoping and the Origin check.

The last tests drive the server with the official ``mcp`` Python SDK client when it is
installed (it is not a dependency of the app); they are skipped otherwise."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("jinja2")
from fastapi.testclient import TestClient  # noqa: E402

from cloud import mcp as cloud_mcp  # noqa: E402
from cloud import tokens  # noqa: E402

from test_cloud_api import Seeded, account_id_of, bearer, seed, token_for  # noqa: E402
from test_cloud_app import Env as QuotaEnv  # noqa: E402
from test_cloud_app import new_project, sign_in  # noqa: E402
from test_cloud_integration import tracked_project  # noqa: E402

ACCEPT = "application/json, text/event-stream"
TOOL_NAMES = ["list_projects", "get_project", "get_visibility", "get_prompt_answers", "list_runs", "queue_run",
              "list_fixes", "get_fix", "request_fix"]


def post_mcp(client: TestClient, token: Optional[str], body: Any, **headers: str):
    sent = {"Accept": ACCEPT, "Content-Type": "application/json"}
    if token is not None:
        sent.update(bearer(token))
    sent.update({k.replace("_", "-"): v for k, v in headers.items()})
    content = body if isinstance(body, (bytes, str)) else json.dumps(body)
    return client.post("/mcp", content=content, headers=sent)


def rpc(seeded: Seeded, method: str, params: Optional[Dict[str, Any]] = None, *, token: str = "",
        request_id: Any = 1, **headers: str):
    message: Dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return post_mcp(seeded.env.client(), token or seeded.token, message, **headers)


def call_tool(seeded: Seeded, name: str, arguments: Optional[Dict[str, Any]] = None, token: str = "") -> Dict[str, Any]:
    response = rpc(seeded, "tools/call", {"name": name, "arguments": arguments or {}}, token=token)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["jsonrpc"] == "2.0" and body["id"] == 1 and "result" in body, body
    result = body["result"]
    assert [c["type"] for c in result["content"]] == ["text"]
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result


def initialize(seeded: Seeded, version: str, **headers: str):
    return rpc(seeded, "initialize", {"protocolVersion": version, "capabilities": {},
                                      "clientInfo": {"name": "pytest", "version": "1.0"}}, **headers)


@pytest.fixture
def seeded(tmp_path: Path) -> Seeded:
    return seed(tmp_path)


# ---- lifecycle ------------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["2025-03-26", "2025-06-18", "2025-11-25"])
def test_initialize_echoes_a_supported_version(seeded: Seeded, version: str) -> None:
    response = initialize(seeded, version)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in response.headers  # stateless
    body = response.json()
    assert body["id"] == 1 and "error" not in body
    result = body["result"]
    assert result["protocolVersion"] == version
    assert result["capabilities"] == {"tools": {}}
    assert result["serverInfo"]["name"] == "egeo-cloud" and result["serverInfo"]["version"]
    assert "missing" in result["instructions"]


@pytest.mark.parametrize("version", ["2024-11-05", "2099-01-01", "not-a-version"])
def test_initialize_counter_offers_the_latest_version(seeded: Seeded, version: str) -> None:
    result = initialize(seeded, version).json()["result"]
    assert result["protocolVersion"] == cloud_mcp.LATEST_PROTOCOL_VERSION
    assert {"2025-03-26", "2025-06-18"} <= set(cloud_mcp.SUPPORTED_PROTOCOL_VERSIONS)


def test_initialize_needs_a_protocol_version(seeded: Seeded) -> None:
    body = rpc(seeded, "initialize", {"capabilities": {}}).json()
    assert body["error"]["code"] == -32602 and body["id"] == 1


def test_initialize_ignores_a_stale_version_header(seeded: Seeded) -> None:
    response = initialize(seeded, "2025-06-18", mcp_protocol_version="2026-07-28")
    assert response.status_code == 200 and response.json()["result"]["protocolVersion"] == "2025-06-18"


def test_notifications_and_responses_get_202_without_body(seeded: Seeded) -> None:
    client = seeded.env.client()
    for message in (
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 3}},
        {"jsonrpc": "2.0", "id": 7, "result": {}},
    ):
        response = post_mcp(client, seeded.token, message)
        assert response.status_code == 202 and response.content == b""


def test_ping(seeded: Seeded) -> None:
    body = rpc(seeded, "ping", request_id="abc").json()
    assert body == {"jsonrpc": "2.0", "id": "abc", "result": {}}


def test_protocol_version_header_is_checked_after_initialize(seeded: Seeded) -> None:
    for version in cloud_mcp.SUPPORTED_PROTOCOL_VERSIONS:
        assert rpc(seeded, "ping", mcp_protocol_version=version).status_code == 200
    response = rpc(seeded, "tools/list", mcp_protocol_version="2026-07-28")
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == -32600 and "2026-07-28" in error["message"]
    assert error["data"]["supported"] == list(cloud_mcp.SUPPORTED_PROTOCOL_VERSIONS)
    assert rpc(seeded, "tools/list").status_code == 200  # no header: assumed 2025-03-26


# ---- tools ----------------------------------------------------------------------------------


def test_tools_list(seeded: Seeded) -> None:
    tools = rpc(seeded, "tools/list").json()["result"]["tools"]
    assert [t["name"] for t in tools] == TOOL_NAMES
    for tool in tools:
        schema = tool["inputSchema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False
        assert tool["description"] and tool["title"]
        if tool["name"] != "list_projects":
            assert "project_id" in schema["required"]
    by_name = {t["name"]: t for t in tools}
    assert by_name["get_visibility"]["inputSchema"]["properties"]["days"] == {
        "type": "integer", "minimum": 1, "maximum": 365, "default": 28, "description": "Window length in days."}
    assert by_name["get_prompt_answers"]["inputSchema"]["required"] == ["project_id", "prompt_id"]
    assert by_name["queue_run"]["annotations"]["readOnlyHint"] is False
    writes = {"queue_run", "request_fix"}
    assert all(by_name[n]["annotations"]["readOnlyHint"] is (n not in writes) for n in TOOL_NAMES)


def test_tools_return_the_same_json_as_the_rest_api(seeded: Seeded) -> None:
    pid, prompt_id = seeded.project_id, seeded.prompt_id
    pairs = [
        ("list_projects", {}, "/api/v1/projects"),
        ("get_project", {"project_id": pid}, f"/api/v1/projects/{pid}"),
        ("get_visibility", {"project_id": pid}, f"/api/v1/projects/{pid}/visibility"),
        ("get_visibility", {"project_id": pid, "days": 7}, f"/api/v1/projects/{pid}/visibility?days=7"),
        ("get_prompt_answers", {"project_id": pid, "prompt_id": prompt_id},
         f"/api/v1/projects/{pid}/prompts/{prompt_id}/answers"),
        ("list_runs", {"project_id": pid}, f"/api/v1/projects/{pid}/runs"),
        ("list_runs", {"project_id": pid, "limit": 1}, f"/api/v1/projects/{pid}/runs?limit=1"),
    ]
    for name, arguments, path in pairs:
        result = call_tool(seeded, name, arguments)
        assert result["isError"] is False
        assert result["structuredContent"] == seeded.get(path).json(), name
    visibility = call_tool(seeded, "get_visibility", {"project_id": pid})["structuredContent"]
    assert visibility["source"] == "api" and visibility["overall"]["citation_rate"]["n"] == 2
    assert visibility["overall"]["citation_rate"]["missing"] == 2
    answers = call_tool(seeded, "get_prompt_answers", {"project_id": pid, "prompt_id": prompt_id})
    assert {a["engine"] for a in answers["structuredContent"]["answers"]} == {"openai", "perplexity"}


def test_queue_run_tool(tmp_path: Path) -> None:
    quotas = {"projects": 3, "prompts": 50, "competitors_per_project": 5, "manual_runs_per_month": 1}
    env = QuotaEnv(tmp_path, quotas=quotas)
    client = env.client()
    sign_in(env, client)
    project_id = tracked_project(env, client)
    seeded = Seeded(env, client, project_id, "", token_for(env))

    first = call_tool(seeded, "queue_run", {"project_id": project_id})
    assert first["isError"] is False
    run = first["structuredContent"]["run"]
    assert run["status"] == "queued" and run["kind"] == "manual"
    listed = call_tool(seeded, "list_runs", {"project_id": project_id})["structuredContent"]["runs"]
    assert listed[0]["id"] == run["id"] and listed[0]["status"] == "queued"

    busy = call_tool(seeded, "queue_run", {"project_id": project_id})
    assert busy["isError"] is True and busy["structuredContent"]["error"]["code"] == "run_in_progress"
    with env.db() as conn:
        conn.execute("UPDATE runs SET status = 'done'")
    capped = call_tool(seeded, "queue_run", {"project_id": project_id})
    assert capped["isError"] is True and capped["structuredContent"]["error"]["code"] == "manual_run_limit"


def test_queue_run_tool_needs_a_plan(tmp_path: Path) -> None:
    seeded = seed(tmp_path, billing_on=True)
    with seeded.env.db() as conn:
        conn.execute("UPDATE subscriptions SET status = 'canceled'")
    result = call_tool(seeded, "queue_run", {"project_id": seeded.project_id})
    assert result["isError"] is True
    assert result["structuredContent"] == {"error": {"code": "plan_required", "message": "Runs need an active plan."}}


@pytest.mark.parametrize("name,arguments,needle", [
    ("get_project", {}, "Missing required argument 'project_id'"),
    ("get_project", {"project_id": 42}, "'project_id' must be a string"),
    ("get_project", {"project_id": ""}, "'project_id' must be a string"),
    ("get_project", {"project_id": "x", "extra": 1}, "Unknown argument 'extra'"),
    ("get_visibility", {"project_id": "x", "days": 0}, "'days' must be between 1 and 365"),
    ("get_visibility", {"project_id": "x", "days": 366}, "'days' must be between 1 and 365"),
    ("get_visibility", {"project_id": "x", "days": "7"}, "'days' must be an integer"),
    ("get_visibility", {"project_id": "x", "days": True}, "'days' must be an integer"),
    ("list_runs", {"project_id": "x", "limit": 101}, "'limit' must be between 1 and 100"),
    ("get_prompt_answers", {"project_id": "x"}, "Missing required argument 'prompt_id'"),
])
def test_invalid_arguments_are_tool_errors(seeded: Seeded, name: str, arguments: Dict[str, Any], needle: str) -> None:
    result = call_tool(seeded, name, arguments)
    assert result["isError"] is True
    assert result["structuredContent"]["error"]["code"] == "invalid_arguments"
    assert needle in result["structuredContent"]["error"]["message"]


def test_integral_float_arguments_are_accepted(seeded: Seeded) -> None:
    result = call_tool(seeded, "get_visibility", {"project_id": seeded.project_id, "days": 7.0})
    assert result["isError"] is False and result["structuredContent"]["window"]["days"] == 7


def test_another_accounts_project_is_a_not_found_tool_error(seeded: Seeded) -> None:
    env = seeded.env
    stranger = env.client()
    sign_in(env, stranger, "stranger@example.com")
    new_project(stranger, "other.io")
    token = token_for(env, "stranger@example.com")
    listed = call_tool(seeded, "list_projects", token=token)["structuredContent"]["projects"]
    assert [p["domain"] for p in listed] == ["other.io"]
    pid = seeded.project_id
    for name, arguments in (
        ("get_project", {"project_id": pid}),
        ("get_visibility", {"project_id": pid}),
        ("get_prompt_answers", {"project_id": pid, "prompt_id": seeded.prompt_id}),
        ("list_runs", {"project_id": pid}),
        ("queue_run", {"project_id": pid}),
    ):
        result = call_tool(seeded, name, arguments, token=token)
        assert result["isError"] is True
        assert result["structuredContent"] == {"error": {"code": "not_found", "message": "Project not found."}}
        text = json.dumps(result)
        for secret in ("acme.io", "rival.com", "best crm", pid, seeded.prompt_id):
            assert secret not in text, (name, secret)
    with env.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM runs WHERE kind = 'manual'").fetchone()[0] == 0


# ---- protocol errors ------------------------------------------------------------------------


def test_unknown_method_and_tool_and_bad_params(seeded: Seeded) -> None:
    assert rpc(seeded, "resources/list").json()["error"]["code"] == -32601
    assert rpc(seeded, "notifications/initialized").json()["error"]["code"] == -32601  # sent as a request
    unknown = rpc(seeded, "tools/call", {"name": "drop_tables", "arguments": {}})
    assert unknown.status_code == 200
    assert unknown.json()["error"] == {"code": -32602, "message": "Unknown tool: drop_tables"}
    assert rpc(seeded, "tools/call", {"arguments": {}}).json()["error"]["code"] == -32602
    assert rpc(seeded, "tools/call", {"name": "list_projects", "arguments": [1]}).json()["error"]["code"] == -32602
    no_args = rpc(seeded, "tools/call", {"name": "list_projects"}).json()
    assert no_args["result"]["isError"] is False
    client = seeded.env.client()
    params_list = post_mcp(client, seeded.token, {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": [1]})
    assert params_list.json() == {"jsonrpc": "2.0", "id": 2, "error": {"code": -32602, "message": "params must be an object."}}


def test_malformed_messages(seeded: Seeded) -> None:
    client = seeded.env.client()
    cases = [
        (b"{not json", -32700, None),
        (b"\xff\xfe", -32700, None),
        (json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}]), -32600, None),  # batches are refused
        (json.dumps({"id": 1, "method": "ping"}), -32600, None),                       # no jsonrpc
        (json.dumps({"jsonrpc": "1.0", "id": 1, "method": "ping"}), -32600, None),
        (json.dumps({"jsonrpc": "2.0", "id": None, "method": "ping"}), -32600, None),  # null id
        (json.dumps({"jsonrpc": "2.0", "id": True, "method": "ping"}), -32600, None),
        (json.dumps({"jsonrpc": "2.0", "id": 1, "method": 5}), -32600, 1),             # the id is known
        (json.dumps({"jsonrpc": "2.0", "id": 1}), -32600, None),
        (json.dumps("ping"), -32600, None),
    ]
    for body, code, request_id in cases:
        response = post_mcp(client, seeded.token, body)
        assert response.status_code == 400, body
        error = response.json()
        assert error["jsonrpc"] == "2.0" and error["error"]["code"] == code, body
        assert error["id"] == request_id, body


def test_http_level_checks(seeded: Seeded) -> None:
    client = seeded.env.client()
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    wrong_type = client.post("/mcp", content=json.dumps(ping),
                             headers={**bearer(seeded.token), "Content-Type": "text/plain", "Accept": ACCEPT})
    assert wrong_type.status_code == 415
    sse_only = post_mcp(client, seeded.token, ping, Accept="text/event-stream")
    assert sse_only.status_code == 406
    assert post_mcp(client, seeded.token, ping, Accept="*/*").status_code == 200
    assert client.post("/mcp", content=json.dumps(ping),
                       headers={**bearer(seeded.token), "Content-Type": "application/json"}).status_code == 200
    huge = json.dumps({**ping, "params": {"pad": "x" * (cloud_mcp.MAX_BODY_BYTES + 1)}})
    assert post_mcp(client, seeded.token, huge).status_code == 413
    for method in ("GET", "DELETE"):
        response = client.request(method, "/mcp", headers=bearer(seeded.token))
        assert response.status_code == 405 and response.headers["allow"] == "POST"


# ---- auth and origin -------------------------------------------------------------------------


def test_missing_invalid_and_revoked_tokens_get_401(seeded: Seeded) -> None:
    client = seeded.env.client()
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    missing = post_mcp(client, None, ping)
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"].startswith("Bearer")
    assert missing.json()["error"]["code"] == -32001 and missing.json()["id"] is None
    invalid = post_mcp(client, "egeo_nope", ping)
    assert invalid.status_code == 401 and 'error="invalid_token"' in invalid.headers["www-authenticate"]
    # Every method needs the token, notifications and initialize included.
    assert post_mcp(client, None, {"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 401
    assert post_mcp(client, None, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                   "params": {"protocolVersion": "2025-06-18"}}).status_code == 401
    with seeded.env.db() as conn:
        token_id = conn.execute("SELECT id FROM api_tokens").fetchone()[0]
        tokens.revoke_token(conn, account_id_of(seeded.env), token_id, seeded.env.clock())
    assert post_mcp(client, seeded.token, ping).status_code == 401


def test_the_session_cookie_is_not_accepted(seeded: Seeded) -> None:
    response = post_mcp(seeded.client, None, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401


def test_origin_must_be_the_apps_own(seeded: Seeded) -> None:
    client = seeded.env.client()
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    for allowed in ("http://testserver", "HTTP://TestServer", "http://testserver:80"):
        assert post_mcp(client, seeded.token, ping, Origin=allowed).status_code == 200, allowed
    for refused in ("https://evil.example", "http://testserver.evil.example", "http://testserver:8080",
                    "https://testserver", "null", "file://", "garbage", "http://testserver/path",
                    "http://user@testserver", "http://testserver:99999"):
        response = post_mcp(client, seeded.token, ping, Origin=refused)
        assert response.status_code == 403, refused
        assert response.json()["error"]["code"] == -32600 and response.json()["id"] is None
    # The check comes before the token check: a cross-origin page learns nothing.
    assert post_mcp(client, None, ping, Origin="https://evil.example").status_code == 403


def test_tool_calls_record_last_use(seeded: Seeded) -> None:
    with seeded.env.db() as conn:
        assert conn.execute("SELECT last_used_at FROM api_tokens").fetchone()[0] is None
    call_tool(seeded, "list_projects")
    with seeded.env.db() as conn:
        assert conn.execute("SELECT last_used_at FROM api_tokens").fetchone()[0] is not None


# ---- the official SDK client (optional) ----------------------------------------------------


def _sdk_v2():
    """``(Client, streamable_http_client, httpx2)`` for mcp 2.x, else None."""
    try:
        import httpx2
        from mcp import Client
        from mcp.client.streamable_http import streamable_http_client
    except ImportError:
        return None
    return Client, streamable_http_client, httpx2


def _sdk_v1():
    """``(ClientSession, streamable_http_client or None, streamablehttp_client or None)`` for mcp 1.x."""
    try:
        from mcp import ClientSession
        from mcp.client import streamable_http
    except ImportError:
        return None
    current = getattr(streamable_http, "streamable_http_client", None)  # 1.2x+
    legacy = getattr(streamable_http, "streamablehttp_client", None)
    if current is None and legacy is None:
        return None
    return ClientSession, current, legacy


def _check_round_trip(seeded: Seeded, version: str, server_name: str, tool_names: Any, results: Dict[str, Any]) -> None:
    assert version in cloud_mcp.SUPPORTED_PROTOCOL_VERSIONS
    assert server_name == "egeo-cloud"
    assert list(tool_names) == TOOL_NAMES
    assert results["list_projects"] == seeded.get("/api/v1/projects").json()
    assert results["get_visibility"] == seeded.get(f"/api/v1/projects/{seeded.project_id}/visibility").json()
    missing_error, missing_data = results["missing"]
    assert missing_error is True and missing_data["error"]["code"] == "not_found"


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_official_sdk_client_round_trip(seeded: Seeded, mode: str) -> None:
    pytest.importorskip("mcp")
    v2, v1 = _sdk_v2(), _sdk_v1()
    if v2 is None and v1 is None:
        pytest.skip("unrecognised mcp SDK version")
    app, headers = seeded.env.app, bearer(seeded.token)
    url = "http://testserver/mcp"

    async def with_v2() -> None:
        Client, streamable_http_client, httpx2 = v2
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://testserver",
                                  headers=headers)
        async with http:
            async with Client(streamable_http_client(url, http_client=http), mode=mode) as client:
                tools = await client.list_tools()
                results = {}
                for name, args in (("list_projects", {}), ("get_visibility", {"project_id": seeded.project_id})):
                    result = await client.call_tool(name, args)
                    assert not result.is_error
                    results[name] = result.structured_content
                missing = await client.call_tool("get_project", {"project_id": "prj_missing"})
                results["missing"] = (missing.is_error, missing.structured_content)
                _check_round_trip(seeded, client.protocol_version, client.server_info.name,
                                  [t.name for t in tools.tools], results)

    async def with_v1() -> None:
        import httpx
        from contextlib import AsyncExitStack
        ClientSession, current, legacy = v1

        def factory(headers: Any = None, timeout: Any = None, auth: Any = None) -> httpx.AsyncClient:
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver",
                                     headers=headers, timeout=timeout, auth=auth)

        async with AsyncExitStack() as stack:
            if current is not None:
                http = await stack.enter_async_context(factory(headers=headers))
                streams = await stack.enter_async_context(current(url, http_client=http))
            else:
                streams = await stack.enter_async_context(legacy(url, headers=headers, httpx_client_factory=factory))
            async with ClientSession(streams[0], streams[1]) as session:
                init = await session.initialize()
                tools = await session.list_tools()
                results = {}
                for name, args in (("list_projects", {}), ("get_visibility", {"project_id": seeded.project_id})):
                    result = await session.call_tool(name, args)
                    assert not result.isError
                    results[name] = result.structuredContent
                missing = await session.call_tool("get_project", {"project_id": "prj_missing"})
                results["missing"] = (missing.isError, missing.structuredContent)
                _check_round_trip(seeded, init.protocolVersion, init.serverInfo.name,
                                  [t.name for t in tools.tools], results)

    if v2 is not None:
        asyncio.run(with_v2())
    else:
        if mode == "auto":
            pytest.skip("mcp 1.x has no auto mode")
        asyncio.run(with_v1())


def test_fix_tools_mirror_the_rest_endpoints(seeded: Seeded) -> None:
    from test_cloud_api import with_fixes

    with_fixes(seeded)
    pid = seeded.project_id
    listed = call_tool(seeded, "list_fixes", {"project_id": pid})
    assert listed["isError"] is False
    assert listed["structuredContent"] == seeded.get(f"/api/v1/projects/{pid}/fixes").json()
    requested = call_tool(seeded, "request_fix", {"project_id": pid, "prompt_id": seeded.prompt_id,
                                                  "page_url": "https://acme.io/"})
    fix_id = requested["structuredContent"]["fix"]["id"]
    got = call_tool(seeded, "get_fix", {"project_id": pid, "fix_id": fix_id})
    assert got["structuredContent"] == seeded.get(f"/api/v1/projects/{pid}/fixes/{fix_id}").json()
    refused = call_tool(seeded, "request_fix", {"project_id": pid, "prompt_id": seeded.prompt_id,
                                                "page_url": "https://evil.example/"})
    assert refused["isError"] is True and refused["structuredContent"]["error"]["code"] == "invalid_parameter"
