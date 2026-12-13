"""沒有定位時的起點解析（規格「沒有定位時怎麼給起點」）。"""

from __future__ import annotations

import pytest

from tpe_spatial_mcp.text import normalize, strip_affixes


@pytest.fixture(scope="module")
def res(service):
    return service.resolvers["taipei-main-station"]


@pytest.mark.parametrize("text", ["M3", "m3", "M3出口", "M3 出口", "Exit M3", "exit m3", "Ｍ３出口", "捷運M3出口",
                                  "tpe.poi.exit-m3", "MRT M3出口"])
def test_m3_variants(res, text):
    r = res.resolve(text)
    assert (r.status, r.poi_id) == ("ok", "tpe.poi.exit-m3"), r


@pytest.mark.parametrize("text,poi", [
    ("高鐵月台", "tpe.poi.thsr-platform"),
    ("THSR platform", "tpe.poi.thsr-platform"),
    ("新幹線ホーム", "tpe.poi.thsr-platform"),
    ("台湾高鉄の改札", "tpe.poi.thsr-gate"),
    ("臺鐵月台", "tpe.poi.tra-platform"),
    ("板南線月台", "tpe.poi.metro-bl-platform"),
    ("紅線", "tpe.poi.metro-r-platform"),
    ("台鐵售票處", "tpe.poi.tra-ticket-1f"),
    ("M3出口附近", "tpe.poi.exit-m3"),
])
def test_names_and_aliases(res, text, poi):
    r = res.resolve(text)
    assert (r.status, r.poi_id) == ("ok", poi), r


@pytest.mark.parametrize("text,group", [
    ("廁所", "tpe.g.toilets"), ("トイレ", "tpe.g.toilets"), ("restroom", "tpe.g.toilets"),
    ("我在廁所旁邊", "tpe.g.toilets"), ("高鐵售票處", "tpe.g.thsr-ticket"), ("捷運", "tpe.g.metro-platforms"),
])
def test_groups(res, text, group):
    r = res.resolve(text)
    assert (r.status, r.group_id) == ("group", group), r


@pytest.mark.parametrize("text", ["Y12", "Y12出口", "z3", "京站", "台北轉運站", "2F 美食街", "food court"])
def test_out_of_coverage(res, text):
    assert res.resolve(text).status == "out_of_coverage"


def test_not_found_with_suggestions(res):
    r = res.resolve("THSR platfrom")
    assert r.status == "not_found"
    assert "tpe.poi.thsr-platform" in r.candidates


def test_sentence_containing_alias(res):
    # 句子裡有已知別名「高鐵」時取那個地點
    assert res.resolve("高鐵月苔").poi_id == "tpe.poi.thsr-platform"


def test_nonsense_not_found(res):
    r = res.resolve("火星基地")
    assert r.status == "not_found"


def test_normalize():
    assert normalize("Ｅｘｉｔ　Ｍ３") == "exitm3"
    assert normalize("臺北") == "台北"
    assert strip_affixes(normalize("Exit M3")) == "m3"
    assert strip_affixes(normalize("M3 出口")) == "m3"
