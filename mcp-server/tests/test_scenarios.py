"""規格「測試情境」10 題，透過真正的 MCP 用戶端呼叫（用戶端會用 outputSchema 檢查回傳）。"""

from __future__ import annotations

import re
from typing import Any

import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from tpe_spatial_mcp.config import Settings
from tpe_spatial_mcp.server import build_server
from tpe_spatial_mcp.service import SpatialService
from tpe_spatial_mcp.data import load_venues

from conftest import edit_geojson

pytestmark = pytest.mark.anyio


async def call(server, name: str, **args: Any):
    async with create_connected_server_and_client_session(server) as client:
        result = await client.call_tool(name, args)
    return result


@pytest.fixture
def server(settings, service):
    return build_server(settings, service)


async def ok(server, name, **args) -> dict:
    r = await call(server, name, **args)
    assert not r.isError, r.content[0].text
    return r.structuredContent


async def err(server, name, **args) -> dict:
    r = await call(server, name, **args)
    assert r.isError, r.structuredContent
    return r.structuredContent


async def test_lists_five_read_only_tools(server):
    async with create_connected_server_and_client_session(server) as client:
        tools = (await client.list_tools()).tools
    assert [t.name for t in tools] == ["get_venue", "search_poi", "get_poi", "find_nearby", "plan_route"]
    for t in tools:
        assert t.annotations.readOnlyHint is True and t.annotations.destructiveHint is False
        assert t.outputSchema is not None


# 1. 我在 M3 出口，40 分鐘後搭高鐵，附近吃什麼、怎麼去月台
async def test_1_food_then_thsr(server):
    data = await ok(server, "find_nearby", near="M3", category="food", then_to="高鐵月台")
    assert data["near"]["id"] == "tpe.poi.exit-m3"
    assert data["then_to"]["id"] == "tpe.poi.thsr-platform"
    rows = data["results"]
    assert rows, "示意資料至少有一家餐飲"
    totals = [r["total_walk_min"] for r in rows]
    assert totals == sorted(totals)
    for r in rows:
        assert r["total_walk_min"] <= 40
        assert r["place"]["category"] == "food"
        assert r["place"]["hours"] is None
        assert r["route_url"].startswith("https://")
    assert any("營業時間" in n for n in data["notes"])

    route = await ok(server, "plan_route", **{"from": "M3", "to": "高鐵月台"})
    assert route["map_url"]
    assert [g["id"] for g in route["gates"]] == ["tpe.poi.thsr-gate"]
    assert route["gates"][0]["action"] == "enter"
    assert "高鐵" in route["gates"][0]["note"]

    # 一致性：find_nearby 的步行時間要和 plan_route 算出來一樣
    first = rows[0]
    leg1 = await ok(server, "plan_route", **{"from": "M3", "to": first["place"]["id"]})
    leg2 = await ok(server, "plan_route", **{"from": first["place"]["id"], "to": "高鐵月台"})
    assert leg1["distance_m"] == first["walk_from_near_m"]
    assert leg1["duration_min"] == first["walk_from_near_min"]
    assert leg2["duration_min"] == first["walk_to_then_min"]


# 2. 從板南線月台到台鐵售票處怎麼走
async def test_2_bannan_to_tra_tickets_exits_metro_gate(server):
    route = await ok(server, "plan_route", **{"from": "板南線月台", "to": "台鐵售票處"})
    assert route["gates"], "要出捷運閘門"
    assert route["gates"][0]["id"] == "tpe.poi.metro-gate"
    assert route["gates"][0]["action"] == "exit"
    assert any("出站" in s["instruction"] for s in route["steps"])


# 3. 我推嬰兒車，從 M3 到高鐵月台
async def test_3_stroller_uses_elevators_only(server):
    normal = await ok(server, "plan_route", **{"from": "M3", "to": "高鐵月台"})
    acc = await ok(server, "plan_route", **{"from": "M3", "to": "高鐵月台", "accessible": True})
    kinds = {s.get("connector_kind") for s in acc["steps"] if s.get("connector_kind")}
    assert kinds == {"elevator"}
    assert acc["duration_s"] > normal["duration_s"]
    assert "acc=1" in acc["map_url"]


# 4. Where is the nearest toilet from Exit M3?
async def test_4_english_nearest_toilet(server):
    data = await ok(server, "find_nearby", near="Exit M3", category="toilet", locale="en")
    assert data["results"]
    top = data["results"][0]["place"]
    assert top["name_locale"] == "en" and "Toilet" in top["name"]
    assert "lang=en" in top["view_url"]


# 5. M3出口から台湾高鉄の改札まで
async def test_5_japanese_steps(server):
    route = await ok(server, "plan_route", **{"from": "M3出口", "to": "台湾高鉄の改札", "locale": "ja"})
    assert route["to"]["id"] == "tpe.poi.thsr-gate"
    assert route["to"]["name"] == "台湾高鉄改札口"
    assert any(re.search(r"[ぁ-んァ-ン]", s["instruction"]) for s in route["steps"])
    # 沒有日文名的地點退回英文，並標出實際語言
    aed = await ok(server, "search_poi", query="AED", locale="ja")
    assert aed["results"][0]["name_locale"] == "en"


# 6. 我在廁所旁邊，要去淡水信義線
async def test_6_ambiguous_origin(server):
    e = await err(server, "plan_route", **{"from": "我在廁所旁邊", "to": "淡水信義線"})
    assert e["code"] == "AMBIGUOUS_PLACE"
    assert len(e["candidates"]) == 3
    assert {c["category"] for c in e["candidates"]} == {"toilet", "accessible_toilet"}


# 7. 怎麼去 Y12 出口
async def test_7_out_of_coverage(server):
    e = await err(server, "plan_route", **{"from": "M3", "to": "Y12 出口"})
    assert e["code"] == "OUT_OF_COVERAGE"
    assert "地下街" in e["area"]


# 8. 我坐輪椅，從淡水信義線月台到台鐵月台
async def test_8_wheelchair_red_line_to_tra(server):
    route = await ok(server, "plan_route", **{"from": "淡水信義線月台", "to": "台鐵月台", "accessible": True})
    kinds = {s.get("connector_kind") for s in route["steps"] if s.get("connector_kind")}
    assert kinds == {"elevator"}
    assert [g["action"] for g in route["gates"]] == ["exit", "enter"]


async def test_8b_no_route_when_elevator_missing(data_copy, settings):
    def drop(obj):
        obj["features"] = [f for f in obj["features"] if f["id"] != "tpe.c.elev-bl-r"]
    edit_geojson(data_copy / "taipei-main-station" / "connectors.geojson", drop)
    svc = SpatialService(settings, load_venues(data_copy))
    srv = build_server(settings, svc)
    e = await err(srv, "plan_route", **{"from": "淡水信義線月台", "to": "台鐵月台", "accessible": True})
    assert e["code"] == "NO_ROUTE"
    assert e["blocked_by"] == "accessible"


# 9. 高鐵售票處在哪
async def test_9_search_thsr_ticket(server):
    data = await ok(server, "search_poi", query="高鐵售票處")
    ids = [p["id"] for p in data["results"]]
    assert set(ids[:2]) == {"tpe.poi.thsr-ticket-1f", "tpe.poi.thsr-ticket-b1"}
    assert all(p["view_url"] for p in data["results"])
    assert "steps" not in data


# 10. 10:15 那班高鐵在哪個月台：沒有時刻資料，tool 說明要 AI 引導看官方資訊
async def test_10_no_timetable(server):
    venue = await ok(server, "get_venue")
    assert any("時刻表" in n for n in venue["notes"])
    async with create_connected_server_and_client_session(server) as client:
        tools = (await client.list_tools()).tools
    assert all("時刻表" in t.description for t in tools)


# ---- 其他規格行為 ----

async def test_group_destination_picks_nearest(server):
    route = await ok(server, "plan_route", **{"from": "M3", "to": "廁所"})
    assert route["to"]["group"] == "廁所"
    assert len(route["alternatives"]) == 2
    assert route["to"]["id"] not in [a["id"] for a in route["alternatives"]]


async def test_get_venue(server):
    v = await ok(server, "get_venue", locale="en")
    assert [f["label"] for f in v["floors"]] == ["1F", "B1", "B2", "B3", "B4"]
    assert "Q Square" in v["not_covered"]
    assert v["data_status"] == "sample_schematic"


async def test_get_poi_details(server):
    p = await ok(server, "get_poi", poi_id="tpe.poi.toilet-b1")
    assert p["hours"] is None
    assert len(p["nearby"]) == 5
    assert {c["kind"] for c in p["connectors"]} == {"elevator", "escalator"}
    assert "B1 廁所" in p["aliases"]["zh-TW"]


async def test_search_narrow_by(server):
    data = await ok(server, "search_poi", limit=3)
    assert data["total"] > 3 and len(data["results"]) == 3
    assert "floor_id" in data["narrow_by"]


async def test_search_filters(server):
    data = await ok(server, "search_poi", category="platform", operator="metro")
    assert {p["id"] for p in data["results"]} == {"tpe.poi.metro-bl-platform", "tpe.poi.metro-r-platform"}
    data = await ok(server, "search_poi", query="トイレ")
    assert data["total"] == 3


async def test_search_empty_is_not_error(server):
    data = await ok(server, "search_poi", query="火星基地")
    assert data["total"] == 0


@pytest.mark.parametrize("args,code", [
    ({"from": "M3", "to": "高鐵月台", "locale": "fr"}, "INVALID_ARGUMENT"),
    ({"from": "M3", "to": "高鐵月台", "venue_id": "taoyuan-airport"}, "VENUE_NOT_FOUND"),
    ({"from": "火星基地", "to": "高鐵月台"}, "PLACE_NOT_FOUND"),
])
async def test_errors(server, args, code):
    e = await err(server, "plan_route", **args)
    assert e["code"] == code
    assert e["message"] and "hint" in e


async def test_invalid_category(server):
    e = await err(server, "find_nearby", near="M3", category="shop")
    assert e["code"] == "INVALID_ARGUMENT"
    assert "food" in e["valid_values"]


async def test_avoid_escalator(server):
    route = await ok(server, "plan_route", **{"from": "M3", "to": "高鐵月台", "avoid": ["escalator", "stairs"]})
    kinds = {s.get("connector_kind") for s in route["steps"] if s.get("connector_kind")}
    assert kinds == {"elevator"}
