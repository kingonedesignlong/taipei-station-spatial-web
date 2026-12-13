"""產生台北車站「示意資料」GeoJSON。

所有形狀、位置、距離都是依 mockup/index.html 的示意圖換算，不是台鐵、高鐵、
台北捷運的官方平面圖，也沒有描官方圖的幾何。正式資料要由 QGIS 描圖後匯出，
格式與這裡相同（六類圖層：Floor、Zone、POI、Node、Edge、Connector）。

用法：
    python scripts/build_sample_data.py            # 寫到 data/sample/taipei-main-station/
    python scripts/build_sample_data.py OUT_DIR
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

VENUE_ID = "taipei-main-station"
DATA_VERSION = "sample-2026-12-13.1"

# 示意圖 1 單位 = 0.6 公尺；原點放在台北車站附近（示意，不是測量值）。
UNIT_M = 0.6
ORIGIN_LON = 121.5150
ORIGIN_LAT = 25.0490
M_PER_DEG_LAT = 111_320.0
M_PER_DEG_LON = M_PER_DEG_LAT * math.cos(math.radians(ORIGIN_LAT))

# M 出口在示意圖是獨立一頁；這裡放在 1F，往南平移，避免和大廳重疊。
M_EXIT_OFFSET_Y = 260

SOURCE = "示意資料：依 mockup/index.html 自行繪製，非官方平面圖（2026-12-13）"


def to_lonlat(x: float, y: float) -> list[float]:
    """示意座標 (x 向東、y 向南) 轉 WGS84 [lon, lat]。"""
    east_m = x * UNIT_M
    south_m = y * UNIT_M
    lon = ORIGIN_LON + east_m / M_PER_DEG_LON
    lat = ORIGIN_LAT - south_m / M_PER_DEG_LAT
    return [round(lon, 7), round(lat, 7)]


def rect(x: float, y: float, w: float, h: float) -> list[list[list[float]]]:
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    return [[to_lonlat(px, py) for px, py in pts]]


FLOORS = [
    # id, label, ordinal, zh, en, ja, outline rect (示意座標)
    ("tpe.f.1f", "1F", 0, "1F 大廳", "1F Main Hall", "1F コンコース", (20, 20, 360, 400)),
    ("tpe.f.b1", "B1", -1, "B1 轉乘層", "B1 Transfer Level", "B1 乗換フロア", (15, 40, 370, 200)),
    ("tpe.f.b2", "B2", -2, "台鐵、高鐵月台層", "TRA & THSR Platforms", "台鉄・高鉄ホーム階", (20, 60, 360, 160)),
    ("tpe.f.b3", "B3", -3, "板南線月台", "Bannan Line Platform", "板南線ホーム", (20, 40, 360, 150)),
    ("tpe.f.b4", "B4", -4, "淡水信義線月台", "Tamsui-Xinyi Line Platform", "淡水信義線ホーム", (20, 40, 360, 150)),
]
FLOOR_LABEL = {f[0]: f[1] for f in FLOORS}

ZONES = [
    # id, floor, kind, operator, zh, en, rect
    ("tpe.z.1f-hall", "tpe.f.1f", "hall", None, "1F 大廳", "1F Main Hall", (30, 30, 340, 200)),
    ("tpe.z.1f-m-exits", "tpe.f.1f", "corridor", "metro", "捷運 M 出口（地面）", "MRT Exits M3/M4 (street level)", (40, 360, 320, 60)),
    ("tpe.z.b1-hall", "tpe.f.b1", "hall", None, "B1 轉乘大廳", "B1 Transfer Hall", (15, 40, 370, 200)),
    ("tpe.z.b1-thsr-paid", "tpe.f.b1", "paid_area", "thsr", "高鐵付費區", "THSR paid area", (20, 158, 130, 78)),
    ("tpe.z.b1-tra-paid", "tpe.f.b1", "paid_area", "tra", "台鐵付費區", "TRA paid area", (250, 158, 130, 78)),
    ("tpe.z.b1-metro-paid", "tpe.f.b1", "paid_area", "metro", "捷運付費區", "MRT paid area", (255, 42, 128, 50)),
    ("tpe.z.b2-thsr", "tpe.f.b2", "paid_area", "thsr", "高鐵月台", "THSR platform", (20, 60, 170, 160)),
    ("tpe.z.b2-tra", "tpe.f.b2", "paid_area", "tra", "台鐵月台", "TRA platform", (210, 60, 170, 160)),
    ("tpe.z.b3-bl", "tpe.f.b3", "paid_area", "metro", "板南線月台", "Bannan Line platform", (20, 40, 360, 150)),
    ("tpe.z.b4-r", "tpe.f.b4", "paid_area", "metro", "淡水信義線月台", "Tamsui-Xinyi Line platform", (20, 40, 360, 150)),
]

# Node：key, floor, x, y, kind, 中文名, 英文名
# kind：junction、door、gate、connector_stop
NODES = [
    # 1F：M 出口（地面）
    ("m3", "tpe.f.1f", 80, 120 + M_EXIT_OFFSET_Y, "door", "捷運 M3 出口", "MRT Exit M3"),
    ("m3el", "tpe.f.1f", 125, 120 + M_EXIT_OFFSET_Y, "connector_stop", "M3 出口電梯", "Exit M3 elevator"),
    ("m4", "tpe.f.1f", 320, 120 + M_EXIT_OFFSET_Y, "door", "捷運 M4 出口", "MRT Exit M4"),
    ("m4el", "tpe.f.1f", 275, 120 + M_EXIT_OFFSET_Y, "connector_stop", "M4 出口電梯", "Exit M4 elevator"),
    # 1F 大廳
    ("f1n", "tpe.f.1f", 200, 42, "door", "北側出入口", "North Entrance"),
    ("f1s", "tpe.f.1f", 200, 228, "door", "南側出入口", "South Entrance"),
    ("f1h", "tpe.f.1f", 200, 135, "junction", "1F 大廳中央", "center of the 1F hall"),
    ("f1tra", "tpe.f.1f", 300, 100, "junction", "台鐵售票處", "TRA Ticket Office"),
    ("f1th", "tpe.f.1f", 100, 100, "junction", "高鐵售票處（1F）", "THSR Ticket Office (1F)"),
    ("f1info", "tpe.f.1f", 200, 95, "junction", "1F 服務台", "1F Information Desk"),
    ("f1esc", "tpe.f.1f", 235, 175, "connector_stop", "往 B1 電扶梯", "escalator to B1"),
    ("f1el", "tpe.f.1f", 165, 175, "connector_stop", "往 B1 電梯", "elevator to B1"),
    ("f1wc", "tpe.f.1f", 320, 195, "junction", "1F 廁所", "1F Toilets"),
    ("f1food", "tpe.f.1f", 110, 195, "junction", "（示意）1F 麵包店", "(sample) 1F Bakery"),
    # B1
    ("b1m3", "tpe.f.b1", 45, 110, "door", "M3 地下通道口", "Exit M3 underground passage"),
    ("b1m3el", "tpe.f.b1", 45, 145, "connector_stop", "M3 電梯（B1）", "Exit M3 elevator (B1)"),
    ("b1m4", "tpe.f.b1", 355, 110, "door", "M4 地下通道口", "Exit M4 underground passage"),
    ("b1m4el", "tpe.f.b1", 355, 145, "connector_stop", "M4 電梯（B1）", "Exit M4 elevator (B1)"),
    ("b1w", "tpe.f.b1", 115, 120, "junction", "B1 西側通道", "B1 west corridor"),
    ("b1c", "tpe.f.b1", 200, 125, "junction", "B1 轉乘大廳", "B1 transfer hall"),
    ("b1e", "tpe.f.b1", 285, 120, "junction", "B1 東側通道", "B1 east corridor"),
    ("info", "tpe.f.b1", 200, 80, "junction", "B1 服務台", "B1 Information Desk"),
    ("aed", "tpe.f.b1", 235, 80, "junction", "B1 AED", "B1 AED"),
    ("wc", "tpe.f.b1", 165, 200, "junction", "B1 廁所", "B1 Toilets"),
    ("awc", "tpe.f.b1", 195, 200, "junction", "B1 無障礙廁所", "B1 Accessible Toilet"),
    ("food", "tpe.f.b1", 235, 200, "junction", "（示意）B1 便當店", "(sample) B1 Bento Shop"),
    ("food2", "tpe.f.b1", 215, 228, "junction", "（示意）B1 咖啡店", "(sample) B1 Coffee Shop"),
    ("tk", "tpe.f.b1", 125, 70, "junction", "高鐵售票處（B1）", "THSR Ticket Office (B1)"),
    ("tg", "tpe.f.b1", 115, 170, "gate", "高鐵驗票閘門", "THSR ticket gates"),
    ("tin", "tpe.f.b1", 90, 200, "junction", "高鐵閘門內", "inside the THSR gates"),
    ("tesc", "tpe.f.b1", 60, 222, "connector_stop", "往高鐵月台電扶梯", "escalator to THSR platform"),
    ("tel", "tpe.f.b1", 120, 225, "connector_stop", "往高鐵月台電梯", "elevator to THSR platform"),
    ("rg", "tpe.f.b1", 285, 170, "gate", "台鐵驗票閘門", "TRA ticket gates"),
    ("rin", "tpe.f.b1", 310, 200, "junction", "台鐵閘門內", "inside the TRA gates"),
    ("resc", "tpe.f.b1", 340, 222, "connector_stop", "往台鐵月台電扶梯", "escalator to TRA platform"),
    ("rel", "tpe.f.b1", 280, 225, "connector_stop", "往台鐵月台電梯", "elevator to TRA platform"),
    ("b1esc", "tpe.f.b1", 230, 150, "connector_stop", "往 1F 電扶梯", "escalator to 1F"),
    ("b1el", "tpe.f.b1", 170, 150, "connector_stop", "往 1F 電梯", "elevator to 1F"),
    ("mg", "tpe.f.b1", 285, 92, "gate", "捷運驗票閘門", "MRT fare gates"),
    ("min", "tpe.f.b1", 330, 82, "junction", "捷運閘門內", "inside the MRT gates"),
    ("mesc", "tpe.f.b1", 296, 62, "connector_stop", "往捷運月台電扶梯", "escalator to MRT platforms"),
    ("mel", "tpe.f.b1", 358, 62, "connector_stop", "往捷運月台電梯", "elevator to MRT platforms"),
    # B2 台鐵、高鐵月台層
    ("pte", "tpe.f.b2", 60, 85, "connector_stop", "高鐵月台電扶梯口", "THSR platform escalator"),
    ("ptl", "tpe.f.b2", 125, 85, "connector_stop", "高鐵月台電梯口", "THSR platform elevator"),
    ("tp", "tpe.f.b2", 100, 160, "junction", "高鐵月台", "THSR platform"),
    ("pre", "tpe.f.b2", 340, 85, "connector_stop", "台鐵月台電扶梯口", "TRA platform escalator"),
    ("prl", "tpe.f.b2", 275, 85, "connector_stop", "台鐵月台電梯口", "TRA platform elevator"),
    ("rp", "tpe.f.b2", 300, 160, "junction", "台鐵月台", "TRA platform"),
    # B3 板南線
    ("blesc", "tpe.f.b3", 80, 80, "connector_stop", "板南線電扶梯口", "Bannan Line escalator"),
    ("blel", "tpe.f.b3", 150, 112, "connector_stop", "板南線電梯口", "Bannan Line elevator"),
    ("bldnesc", "tpe.f.b3", 270, 80, "connector_stop", "往淡水信義線電扶梯", "escalator to Tamsui-Xinyi Line"),
    ("bldnel", "tpe.f.b3", 330, 112, "connector_stop", "往淡水信義線電梯", "elevator to Tamsui-Xinyi Line"),
    ("blp", "tpe.f.b3", 200, 160, "junction", "板南線月台", "Bannan Line platform"),
    # B4 淡水信義線
    ("rdesc", "tpe.f.b4", 270, 80, "connector_stop", "淡水信義線電扶梯口", "Tamsui-Xinyi Line escalator"),
    ("rdel", "tpe.f.b4", 330, 112, "connector_stop", "淡水信義線電梯口", "Tamsui-Xinyi Line elevator"),
    ("rdp", "tpe.f.b4", 200, 160, "junction", "淡水信義線月台", "Tamsui-Xinyi Line platform"),
]

# 閘門本身算付費區外（在邊界上）。
FORCE_UNPAID = {"tg", "rg", "mg"}

# 平面步行路段（雙向、可無障礙通行）
EDGES = [
    ("m3", "m3el"), ("m4", "m4el"), ("b1m4el", "b1e"),
    ("f1n", "f1h"), ("f1s", "f1h"), ("f1h", "f1tra"), ("f1h", "f1th"), ("f1h", "f1info"),
    ("f1h", "f1esc"), ("f1h", "f1el"), ("f1h", "f1wc"), ("f1h", "f1food"),
    ("b1m3", "b1w"), ("b1m3el", "b1w"), ("b1w", "b1c"), ("b1c", "b1e"), ("b1e", "b1m4"),
    ("b1c", "info"), ("info", "aed"), ("b1w", "tk"), ("b1c", "wc"), ("b1c", "awc"), ("b1c", "food"),
    ("b1c", "food2"),
    ("b1w", "tg"), ("tg", "tin"), ("tin", "tesc"), ("tin", "tel"),
    ("b1e", "rg"), ("rg", "rin"), ("rin", "resc"), ("rin", "rel"),
    ("b1c", "b1esc"), ("b1c", "b1el"),
    ("b1e", "mg"), ("mg", "min"), ("min", "mesc"), ("min", "mel"),
    ("blesc", "blp"), ("blel", "blp"), ("bldnesc", "blp"), ("bldnel", "blp"),
    ("rdesc", "rdp"), ("rdel", "rdp"),
    ("pte", "tp"), ("ptl", "tp"), ("pre", "rp"), ("prl", "rp"),
]

# Connector：id, kind, stops(由上往下), 中文名, 英文名
CONNECTORS = [
    ("tpe.c.stairs-m3", "stairs", ["m3", "b1m3"], "M3 出口樓梯", "Exit M3 stairs"),
    ("tpe.c.elev-m3", "elevator", ["m3el", "b1m3el"], "M3 出口電梯", "Exit M3 elevator"),
    ("tpe.c.stairs-m4", "stairs", ["m4", "b1m4"], "M4 出口樓梯", "Exit M4 stairs"),
    ("tpe.c.elev-m4", "elevator", ["m4el", "b1m4el"], "M4 出口電梯", "Exit M4 elevator"),
    ("tpe.c.esc-hall", "escalator", ["f1esc", "b1esc"], "大廳電扶梯（1F–B1）", "Hall escalator (1F–B1)"),
    ("tpe.c.elev-hall", "elevator", ["f1el", "b1el"], "大廳電梯（1F–B1）", "Hall elevator (1F–B1)"),
    ("tpe.c.esc-thsr", "escalator", ["tesc", "pte"], "高鐵月台電扶梯", "THSR platform escalator"),
    ("tpe.c.elev-thsr", "elevator", ["tel", "ptl"], "高鐵月台電梯", "THSR platform elevator"),
    ("tpe.c.esc-tra", "escalator", ["resc", "pre"], "台鐵月台電扶梯", "TRA platform escalator"),
    ("tpe.c.elev-tra", "elevator", ["rel", "prl"], "台鐵月台電梯", "TRA platform elevator"),
    ("tpe.c.esc-metro", "escalator", ["mesc", "blesc"], "捷運電扶梯（B1–B3）", "MRT escalator (B1–B3)"),
    ("tpe.c.elev-metro", "elevator", ["mel", "blel"], "捷運電梯（B1–B3）", "MRT elevator (B1–B3)"),
    ("tpe.c.esc-bl-r", "escalator", ["bldnesc", "rdesc"], "板南線往淡水信義線電扶梯", "Bannan to Tamsui-Xinyi escalator"),
    ("tpe.c.elev-bl-r", "elevator", ["bldnel", "rdel"], "板南線往淡水信義線電梯", "Bannan to Tamsui-Xinyi elevator"),
]

# POI：id, node, category, operator, accessible, 中文, 英文, 日文(可空), 補充欄位
POIS = [
    ("tpe.poi.exit-m3", "m3", "exit", "metro", True, "捷運 M3 出口", "MRT Exit M3", "MRT M3出口", {}),
    ("tpe.poi.exit-m4", "m4", "exit", "metro", True, "捷運 M4 出口", "MRT Exit M4", "MRT M4出口", {}),
    ("tpe.poi.exit-1f-north", "f1n", "exit", None, True, "北側出入口", "North Entrance", "北側出入口", {}),
    ("tpe.poi.exit-1f-south", "f1s", "exit", None, True, "南側出入口", "South Entrance", "南側出入口", {}),
    ("tpe.poi.tra-ticket-1f", "f1tra", "ticket", "tra", True, "台鐵售票處", "TRA Ticket Office", "台鉄切符売り場", {}),
    ("tpe.poi.thsr-ticket-1f", "f1th", "ticket", "thsr", True, "高鐵售票處（1F）", "THSR Ticket Office (1F)", "台湾高鉄切符売り場（1F）", {}),
    ("tpe.poi.thsr-ticket-b1", "tk", "ticket", "thsr", True, "高鐵售票處（B1）", "THSR Ticket Office (B1)", "台湾高鉄切符売り場（B1）", {}),
    ("tpe.poi.info-1f", "f1info", "info", None, True, "1F 服務台", "1F Information Desk", "1F 案内所", {}),
    ("tpe.poi.info-b1", "info", "info", None, True, "B1 服務台", "B1 Information Desk", "B1 案内所", {}),
    ("tpe.poi.aed-b1", "aed", "aed", None, True, "B1 AED", "B1 AED", None, {}),
    ("tpe.poi.toilet-1f", "f1wc", "toilet", None, True, "1F 廁所", "1F Toilets", "1F トイレ", {"baby_changing": None}),
    ("tpe.poi.toilet-b1", "wc", "toilet", None, True, "B1 廁所", "B1 Toilets", "B1 トイレ", {"baby_changing": None}),
    ("tpe.poi.accessible-toilet-b1", "awc", "accessible_toilet", None, True, "B1 無障礙廁所", "B1 Accessible Toilet", "B1 多目的トイレ", {"wheelchair": True}),
    ("tpe.poi.food-b1-01", "food", "food", None, True, "（示意）B1 便當店", "(sample) B1 Bento Shop", None, {}),
    ("tpe.poi.food-b1-02", "food2", "food", None, True, "（示意）B1 咖啡店", "(sample) B1 Coffee Shop", None, {}),
    ("tpe.poi.food-1f-01", "f1food", "food", None, True, "（示意）1F 麵包店", "(sample) 1F Bakery", None, {}),
    ("tpe.poi.thsr-gate", "tg", "gate", "thsr", True, "高鐵驗票閘門", "THSR Ticket Gates", "台湾高鉄改札口", {}),
    ("tpe.poi.tra-gate", "rg", "gate", "tra", True, "台鐵驗票閘門", "TRA Ticket Gates", "台鉄改札口", {}),
    ("tpe.poi.metro-gate", "mg", "gate", "metro", True, "捷運驗票閘門", "MRT Fare Gates", "MRT改札口", {}),
    ("tpe.poi.thsr-platform", "tp", "platform", "thsr", True, "高鐵月台", "THSR Platform", "台湾高鉄ホーム", {}),
    ("tpe.poi.tra-platform", "rp", "platform", "tra", True, "台鐵月台", "TRA Platform", "台鉄ホーム", {}),
    ("tpe.poi.metro-bl-platform", "blp", "platform", "metro", True, "板南線月台", "Bannan Line Platform", "板南線ホーム", {"line": "BL"}),
    ("tpe.poi.metro-r-platform", "rdp", "platform", "metro", True, "淡水信義線月台", "Tamsui-Xinyi Line Platform", "淡水信義線ホーム", {"line": "R"}),
]

# 別名：place_id -> {lang: [別名...]}（描圖時順手填；日文先做主要地點）
ALIASES = {
    "tpe.poi.exit-m3": {"zh-TW": ["M3", "M3出口", "M3 出口", "捷運M3出口"], "en": ["Exit M3", "M3 Exit"], "ja": ["M3出口"]},
    "tpe.poi.exit-m4": {"zh-TW": ["M4", "M4出口", "M4 出口"], "en": ["Exit M4", "M4 Exit"], "ja": ["M4出口"]},
    "tpe.poi.exit-1f-north": {"zh-TW": ["北門", "北側出口", "北一門"], "en": ["North Exit"]},
    "tpe.poi.exit-1f-south": {"zh-TW": ["南門", "南側出口", "南一門"], "en": ["South Exit"]},
    "tpe.poi.tra-ticket-1f": {"zh-TW": ["台鐵售票", "臺鐵售票處", "台鐵票口"], "en": ["TRA tickets", "Taiwan Railway ticket office"], "ja": ["台鉄切符売場"]},
    "tpe.poi.info-1f": {"zh-TW": ["大廳服務台", "旅客服務中心"], "en": ["Information", "Info desk"], "ja": ["インフォメーション"]},
    "tpe.poi.thsr-gate": {"zh-TW": ["高鐵閘門", "高鐵進站", "高鐵剪票口", "高鐵驗票口"], "en": ["THSR gate", "High Speed Rail gate"], "ja": ["台湾高鉄の改札", "高鉄改札", "新幹線改札"]},
    "tpe.poi.tra-gate": {"zh-TW": ["台鐵閘門", "台鐵進站", "臺鐵閘門"], "en": ["TRA gate", "Taiwan Railway gate"], "ja": ["台鉄の改札"]},
    "tpe.poi.metro-gate": {"zh-TW": ["捷運閘門", "捷運進站", "捷運入口"], "en": ["MRT gate", "Metro gate"], "ja": ["MRTの改札"]},
    "tpe.poi.thsr-platform": {"zh-TW": ["高鐵", "高鐵月台", "台灣高鐵月台"], "en": ["THSR platform", "High Speed Rail platform", "HSR"], "ja": ["新幹線ホーム", "高鉄ホーム", "台湾高鉄"]},
    "tpe.poi.tra-platform": {"zh-TW": ["台鐵", "台鐵月台", "臺鐵月台", "火車月台"], "en": ["TRA platform", "Taiwan Railway platform", "train platform"], "ja": ["台鉄ホーム", "台鉄"]},
    "tpe.poi.metro-bl-platform": {"zh-TW": ["板南線", "藍線", "藍線月台", "BL"], "en": ["Bannan Line", "Blue Line"], "ja": ["板南線", "ブルーライン"]},
    "tpe.poi.metro-r-platform": {"zh-TW": ["淡水信義線", "紅線", "紅線月台", "R"], "en": ["Tamsui-Xinyi Line", "Red Line"], "ja": ["淡水信義線", "レッドライン"]},
    "tpe.poi.food-b1-01": {"zh-TW": ["便當", "便當店"], "en": ["bento"]},
    "tpe.poi.food-b1-02": {"zh-TW": ["咖啡", "咖啡店"], "en": ["coffee", "cafe"]},
    "tpe.poi.food-1f-01": {"zh-TW": ["麵包", "麵包店"], "en": ["bakery", "bread"]},
}

# 群組：一個詞對到多個地點。終點取最近成員；起點要 AI 反問。
GROUPS = [
    {"id": "tpe.g.toilets", "name": {"zh-TW": "廁所", "en": "Toilets", "ja": "トイレ"},
     "aliases": {"zh-TW": ["廁所", "洗手間", "化妝室"], "en": ["toilet", "toilets", "restroom", "WC"], "ja": ["トイレ", "お手洗い"]},
     "members": ["tpe.poi.toilet-1f", "tpe.poi.toilet-b1", "tpe.poi.accessible-toilet-b1"]},
    {"id": "tpe.g.thsr-ticket", "name": {"zh-TW": "高鐵售票處", "en": "THSR Ticket Offices", "ja": "台湾高鉄切符売り場"},
     "aliases": {"zh-TW": ["高鐵售票處", "高鐵售票", "高鐵買票"], "en": ["THSR ticket office", "THSR tickets"], "ja": ["高鉄切符売り場"]},
     "members": ["tpe.poi.thsr-ticket-1f", "tpe.poi.thsr-ticket-b1"]},
    {"id": "tpe.g.info", "name": {"zh-TW": "服務台", "en": "Information Desks", "ja": "案内所"},
     "aliases": {"zh-TW": ["服務台", "詢問處"], "en": ["information desk"], "ja": ["案内所"]},
     "members": ["tpe.poi.info-1f", "tpe.poi.info-b1"]},
    {"id": "tpe.g.metro-platforms", "name": {"zh-TW": "捷運月台", "en": "MRT Platforms", "ja": "MRTホーム"},
     "aliases": {"zh-TW": ["捷運", "捷運月台"], "en": ["MRT", "metro", "MRT platform"], "ja": ["MRT", "地下鉄"]},
     "members": ["tpe.poi.metro-bl-platform", "tpe.poi.metro-r-platform"]},
]

# 認得但 MVP 沒做的區域
OUT_OF_COVERAGE = [
    {"area": {"zh-TW": "台北地下街", "en": "Taipei City Mall (underground)", "ja": "台北地下街"},
     "terms": ["台北地下街", "地下街", "Taipei City Mall", "underground mall"], "patterns": [r"^y\d{1,2}$", r"^z\d{1,2}$", r"^k\d{1,2}$"]},
    {"area": {"zh-TW": "京站", "en": "Q Square", "ja": "京站"}, "terms": ["京站", "京站時尚廣場", "Q Square"], "patterns": []},
    {"area": {"zh-TW": "台北轉運站", "en": "Taipei Bus Station", "ja": "台北バスターミナル"},
     "terms": ["轉運站", "台北轉運站", "國光客運", "bus station", "Taipei Bus Station"], "patterns": []},
    {"area": {"zh-TW": "2F 美食街", "en": "2F food court", "ja": "2F フードコート"},
     "terms": ["美食街", "2F美食街", "二樓美食街", "微風台北車站", "food court", "Breeze Taipei Station"], "patterns": []},
]


def node_xy(key: str) -> tuple[float, float]:
    for n in NODES:
        if n[0] == key:
            return n[2], n[3]
    raise KeyError(key)


def node_floor(key: str) -> str:
    for n in NODES:
        if n[0] == key:
            return n[1]
    raise KeyError(key)


def in_rect(x: float, y: float, r: tuple) -> bool:
    rx, ry, rw, rh = r
    return rx <= x <= rx + rw and ry <= y <= ry + rh


def paid_zone(key: str) -> str | None:
    if key in FORCE_UNPAID:
        return None
    x, y = node_xy(key)
    fl = node_floor(key)
    for zid, zfl, kind, _op, _zh, _en, r in ZONES:
        if zfl == fl and kind == "paid_area" and in_rect(x, y, r):
            return zid
    return None


def zone_of(key: str) -> str:
    x, y = node_xy(key)
    fl = node_floor(key)
    best = None
    for zid, zfl, kind, _op, _zh, _en, r in ZONES:
        if zfl == fl and in_rect(x, y, r):
            if best is None or kind == "paid_area":
                best = zid
    if key in FORCE_UNPAID:
        # 閘門歸到外側大廳
        for zid, zfl, kind, *_ in ZONES:
            if zfl == fl and kind == "hall":
                return zid
    assert best, key
    return best


def nid(key: str) -> str:
    return f"tpe.n.{key}"


def fc(features: list[dict], name: str) -> dict:
    return {"type": "FeatureCollection", "name": name, "features": features}


def metres(a: str, b: str) -> float:
    (ax, ay), (bx, by) = node_xy(a), node_xy(b)
    return round(math.hypot(ax - bx, ay - by) * UNIT_M, 1)


def build(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)

    floors = [
        {"type": "Feature", "id": fid,
         "properties": {"id": fid, "label": label, "ordinal": ordn, "name": {"zh-TW": zh, "en": en, "ja": ja}, "source": SOURCE},
         "geometry": {"type": "Polygon", "coordinates": rect(*r)}}
        for fid, label, ordn, zh, en, ja, r in FLOORS
    ]
    zones = [
        {"type": "Feature", "id": zid,
         "properties": {"id": zid, "floor_id": fl, "kind": kind, "operator": op, "name": {"zh-TW": zh, "en": en}},
         "geometry": {"type": "Polygon", "coordinates": rect(*r)}}
        for zid, fl, kind, op, zh, en, r in ZONES
    ]
    nodes = [
        {"type": "Feature", "id": nid(k),
         "properties": {"id": nid(k), "floor_id": fl, "kind": kind, "zone_id": zone_of(k),
                        "paid_area": paid_zone(k) is not None, "name": {"zh-TW": zh, "en": en}},
         "geometry": {"type": "Point", "coordinates": to_lonlat(x, y)}}
        for k, fl, x, y, kind, zh, en in NODES
    ]
    edges = []
    for i, (a, b) in enumerate(EDGES, 1):
        assert node_floor(a) == node_floor(b), (a, b)
        pa = paid_zone(a) is not None and paid_zone(b) is not None
        edges.append({
            "type": "Feature", "id": f"tpe.e.{i:03d}",
            "properties": {"id": f"tpe.e.{i:03d}", "floor_id": node_floor(a), "from": nid(a), "to": nid(b),
                           "length_m": metres(a, b), "oneway": False, "paid_area": pa, "accessible": True},
            "geometry": {"type": "LineString", "coordinates": [to_lonlat(*node_xy(a)), to_lonlat(*node_xy(b))]},
        })
    connectors = [
        {"type": "Feature", "id": cid,
         "properties": {"id": cid, "kind": kind, "stops": [nid(s) for s in stops], "direction": "both",
                        "accessible": kind == "elevator", "name": {"zh-TW": zh, "en": en}},
         "geometry": None}
        for cid, kind, stops, zh, en in CONNECTORS
    ]
    pois = []
    for pid, node, cat, op, acc, zh, en, ja, extra in POIS:
        x, y = node_xy(node)
        names = {"zh-TW": zh, "en": en}
        if ja:
            names["ja"] = ja
        props = {"id": pid, "floor_id": node_floor(node), "node_id": nid(node), "category": cat, "operator": op,
                 "accessible": acc, "paid_area": paid_zone(node) is not None, "zone_id": zone_of(node),
                 "name": names, "hours": None, "description": {"zh-TW": "示意資料，位置與設施未經現場驗證。",
                                                               "en": "Sample data; location and facilities not verified on site.",
                                                               "ja": "サンプルデータです。位置と設備は現地で確認していません。"},
                 "facilities": extra}
        pois.append({"type": "Feature", "id": pid, "properties": props,
                     "geometry": {"type": "Point", "coordinates": to_lonlat(x, y)}})

    aliases = []
    for pid, by_lang in ALIASES.items():
        for lang, words in by_lang.items():
            for w in words:
                aliases.append({"place_id": pid, "lang": lang, "alias": w, "source": "sample"})

    venue = {
        "venue_id": VENUE_ID,
        "name": {"zh-TW": "台北車站", "en": "Taipei Main Station", "ja": "台北駅"},
        "data_version": DATA_VERSION,
        "data_status": "sample_schematic",
        "coverage": {"zh-TW": "主站體 1F、B1、台鐵與高鐵月台層、捷運 M3/M4 出口、板南線與淡水信義線月台（示意資料）",
                     "en": "Main building 1F, B1, TRA & THSR platforms, MRT exits M3/M4, Bannan and Tamsui-Xinyi Line platforms (sample data)",
                     "ja": "駅舎 1F・B1、台鉄・高鉄ホーム、MRT M3/M4 出口、板南線・淡水信義線ホーム（サンプルデータ）"},
        "origin": {"lon": ORIGIN_LON, "lat": ORIGIN_LAT, "note": "示意原點，非測量值"},
        "source": SOURCE,
    }

    files = {
        "venue.json": venue,
        "floors.geojson": fc(floors, "Floor"),
        "zones.geojson": fc(zones, "Zone"),
        "pois.geojson": fc(pois, "POI"),
        "nodes.geojson": fc(nodes, "Node"),
        "edges.geojson": fc(edges, "Edge"),
        "connectors.geojson": fc(connectors, "Connector"),
        "aliases.json": {"aliases": aliases, "groups": GROUPS, "out_of_coverage": OUT_OF_COVERAGE},
    }
    for name, obj in files.items():
        (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(files)} files to {out}")


if __name__ == "__main__":
    default = Path(__file__).resolve().parent.parent / "data" / "sample" / VENUE_ID
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
