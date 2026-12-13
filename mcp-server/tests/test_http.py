"""Streamable HTTP、金鑰、用量限制。"""

from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from tpe_spatial_mcp.config import RateLimit, Settings
from tpe_spatial_mcp.http_app import create_app
from tpe_spatial_mcp.ratelimit import RateLimiter

HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def rpc(method: str, params: dict | None = None, id_: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


INIT = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                          "clientInfo": {"name": "pytest", "version": "0"}})


def make_client(**kw) -> TestClient:
    settings = Settings(api_keys={"tester": "secret-key-123"}, **kw)
    return TestClient(create_app(settings))


def test_refuses_to_start_without_keys():
    with pytest.raises(SystemExit):
        create_app(Settings(api_keys={}, allow_no_auth=False))


def test_missing_or_wrong_key_is_401():
    with make_client() as c:
        r = c.post("/mcp/", json=INIT, headers=HEADERS)
        assert r.status_code == 401
        assert r.json()["code"] == "UNAUTHORIZED"
        r = c.post("/mcp/", json=INIT, headers={**HEADERS, "authorization": "Bearer nope"})
        assert r.status_code == 401


def test_bearer_header_and_query_key_both_work():
    with make_client() as c:
        r = c.post("/mcp/", json=INIT, headers={**HEADERS, "authorization": "Bearer secret-key-123"})
        assert r.status_code == 200, r.text
        assert r.json()["result"]["serverInfo"]["name"] == "taipei-station-spatial"
        r = c.post("/mcp/?key=secret-key-123", json=INIT, headers=HEADERS)
        assert r.status_code == 200


def test_tool_call_over_http_returns_json():
    with make_client() as c:
        h = {**HEADERS, "authorization": "Bearer secret-key-123"}
        call = rpc("tools/call", {"name": "plan_route", "arguments": {"from": "M3", "to": "高鐵月台"}}, 2)
        r = c.post("/mcp/", json=call, headers=h)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/json")
        result = r.json()["result"]
        assert result["isError"] is False
        assert result["structuredContent"]["to"]["id"] == "tpe.poi.thsr-platform"


def test_rate_limit_counts_heavy_calls():
    with make_client(rate_limit=RateLimit(per_minute=5, heavy_cost=3)) as c:
        h = {**HEADERS, "authorization": "Bearer secret-key-123"}
        call = rpc("tools/call", {"name": "plan_route", "arguments": {"from": "M3", "to": "高鐵月台"}}, 2)
        first = c.post("/mcp/", json=call, headers=h).json()["result"]
        assert first["isError"] is False
        second = c.post("/mcp/", json=call, headers=h).json()["result"]
        assert second["isError"] is True
        assert second["structuredContent"]["code"] == "RATE_LIMITED"
        assert second["structuredContent"]["retry_after_s"] > 0


def test_healthz_needs_no_key():
    with make_client() as c:
        r = c.get("/healthz")
        assert r.status_code == 200
        assert r.json()["venues"]["taipei-main-station"].startswith("sample-")


def test_rate_limiter_window():
    now = [0.0]
    rl = RateLimiter(5, clock=lambda: now[0])
    assert rl.take("k", 3) is None
    assert rl.take("k", 2) is None
    wait = rl.take("k", 1)
    assert wait is not None and wait > 0
    now[0] = 61
    assert rl.take("k", 3) is None
