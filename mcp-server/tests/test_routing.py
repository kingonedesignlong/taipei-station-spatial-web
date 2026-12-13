"""路徑引擎：小型測試路網＋示意資料。"""

from __future__ import annotations

import pytest

from tpe_spatial_mcp.config import WalkModel
from tpe_spatial_mcp.data import Connector, Edge, Floor, Node, Venue
from tpe_spatial_mcp.routing import RoutingEngine

W = WalkModel()


def toy_venue(direction: str = "both", oneway: bool = False) -> Venue:
    """兩層：上層 a—b—s1，下層 s2—c。s1/s2 由電扶梯 E 與電梯 L 連接（L 在 b 旁邊的 t1/t2）。"""
    floors = {"U": Floor("U", "1F", 0, {"en": "U"}), "D": Floor("D", "B1", -1, {"en": "D"})}

    def n(i, f):
        return Node(i, f, "junction", None, False, {"en": i}, 0.0, 0.0)

    nodes = {i: n(i, "U") for i in ("a", "b", "s1", "t1")} | {i: n(i, "D") for i in ("s2", "t2", "c")}
    edges = [
        Edge("e1", "U", "a", "b", 10, oneway, False, True),
        Edge("e2", "U", "b", "s1", 10, False, False, True),
        Edge("e3", "U", "b", "t1", 5, False, False, True),
        Edge("e4", "D", "s2", "c", 10, False, False, True),
        Edge("e5", "D", "t2", "c", 5, False, False, True),
    ]
    connectors = {
        "E": Connector("E", "escalator", ["s1", "s2"], direction, False, {"en": "E"}),
        "L": Connector("L", "elevator", ["t1", "t2"], "both", True, {"en": "L"}),
    }
    return Venue("toy", {"en": "toy"}, "t1", "test", {}, floors, {}, nodes, edges, connectors, {}, [], {}, [])


def test_shortest_time_prefers_escalator_over_elevator_wait():
    eng = RoutingEngine(toy_venue(), W)
    r = eng.route("a", "c")
    assert [leg.arc.ref for leg in r.legs] == ["e1", "e2", "E", "e4"]
    expected = 10 / 1.2 + 10 / 1.2 + 30 + 10 / 1.2
    assert r.seconds == pytest.approx(expected)


def test_accessible_uses_elevator_and_slower_speed():
    eng = RoutingEngine(toy_venue(), W)
    r = eng.route("a", "c", accessible=True)
    assert [leg.arc.ref for leg in r.legs] == ["e1", "e3", "L", "e5"]
    expected = 10 / 0.8 + 5 / 0.8 + 90 + 10 + 5 / 0.8
    assert r.seconds == pytest.approx(expected)


def test_avoid_escalator():
    eng = RoutingEngine(toy_venue(), W)
    r = eng.route("a", "c", avoid=frozenset({"escalator"}))
    assert "E" not in [leg.arc.ref for leg in r.legs]


def test_down_only_escalator_cannot_be_used_upwards():
    eng = RoutingEngine(toy_venue(direction="down"), W)
    up = eng.route("c", "a")
    assert "E" not in [leg.arc.ref for leg in up.legs]  # 只能搭電梯上去
    down = eng.route("a", "c")
    assert "E" in [leg.arc.ref for leg in down.legs]


def test_oneway_edge():
    eng = RoutingEngine(toy_venue(oneway=True), W)
    assert eng.route("a", "b") is not None
    assert eng.route("b", "a") is None


def test_reverse_search_matches_forward():
    eng = RoutingEngine(toy_venue(), W)
    back = eng.to_target("c")
    for start in ("a", "b", "s1", "t1"):
        assert back[start] == pytest.approx(eng.route(start, "c").seconds)


def test_sample_accessible_route_only_uses_elevators(service):
    v = service.venues["taipei-main-station"]
    eng = service.engines["taipei-main-station"]
    a, b = v.pois["tpe.poi.exit-m3"].node_id, v.pois["tpe.poi.thsr-platform"].node_id
    r = eng.route(a, b, accessible=True)
    assert {leg.arc.kind for leg in r.legs} <= {"walk", "elevator"}
    assert r.seconds > eng.route(a, b).seconds


def test_sample_avoid_stairs_from_m3(service):
    v = service.venues["taipei-main-station"]
    eng = service.engines["taipei-main-station"]
    a, b = v.pois["tpe.poi.exit-m3"].node_id, v.pois["tpe.poi.tra-platform"].node_id
    assert "stairs" in {leg.arc.kind for leg in eng.route(a, b).legs}
    assert "stairs" not in {leg.arc.kind for leg in eng.route(a, b, avoid=frozenset({"stairs"})).legs}
