"""示意資料的匯入檢查。"""

from __future__ import annotations

import pytest

from tpe_spatial_mcp.data import DataError, load_venues
from tpe_spatial_mcp.routing import RoutingEngine
from tpe_spatial_mcp.config import WalkModel

from conftest import edit_geojson


def test_sample_loads(service):
    v = service.venues["taipei-main-station"]
    assert [f.label for f in v.floor_sorted()] == ["1F", "B1", "B2", "B3", "B4"]
    assert len(v.pois) >= 20
    assert v.data_status == "sample_schematic"
    # 每個地點名稱都有中、英文
    assert all("zh-TW" in p.name and "en" in p.name for p in v.pois.values())


def test_every_poi_reachable_both_modes(service):
    v = service.venues["taipei-main-station"]
    eng = service.engines["taipei-main-station"]
    m3 = v.pois["tpe.poi.exit-m3"].node_id
    for accessible in (False, True):
        reach = eng.from_source(m3, accessible)
        missing = [p.id for p in v.pois.values() if p.node_id not in reach]
        assert missing == [], (accessible, missing)


def test_platforms_and_inside_gates_are_paid(service):
    v = service.venues["taipei-main-station"]
    for pid in ("tpe.poi.thsr-platform", "tpe.poi.tra-platform", "tpe.poi.metro-bl-platform",
                "tpe.poi.metro-r-platform"):
        assert v.pois[pid].paid_area
    for pid in ("tpe.poi.thsr-gate", "tpe.poi.exit-m3", "tpe.poi.food-b1-01"):
        assert not v.pois[pid].paid_area


def test_validation_rejects_dangling_edge(data_copy):
    def break_edge(obj):
        obj["features"][0]["properties"]["to"] = "tpe.n.does-not-exist"
    edit_geojson(data_copy / "taipei-main-station" / "edges.geojson", break_edge)
    with pytest.raises(DataError, match="不存在"):
        load_venues(data_copy)


def test_validation_rejects_wrong_length(data_copy):
    def stretch(obj):
        obj["features"][0]["properties"]["length_m"] = 999
    edit_geojson(data_copy / "taipei-main-station" / "edges.geojson", stretch)
    with pytest.raises(DataError, match="length_m"):
        load_venues(data_copy)


def test_validation_rejects_cross_floor_edge(data_copy):
    def cross(obj):
        # 把 1F 的一條路段接到 B1 節點
        obj["features"][0]["properties"]["to"] = "tpe.n.b1c"
    edit_geojson(data_copy / "taipei-main-station" / "edges.geojson", cross)
    with pytest.raises(DataError, match="同一樓層"):
        load_venues(data_copy)


def test_validation_rejects_bad_category(data_copy):
    def bad(obj):
        obj["features"][0]["properties"]["category"] = "shop"
    edit_geojson(data_copy / "taipei-main-station" / "pois.geojson", bad)
    with pytest.raises(DataError, match="category"):
        load_venues(data_copy)
