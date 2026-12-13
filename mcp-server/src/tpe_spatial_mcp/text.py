"""語系、字串正規化、路線文字模板。

路線文字由模板產生，不交給 AI 翻譯，避免方位或樓層被改寫（規格「語系」一節）。
"""

from __future__ import annotations

import re
import unicodedata

from .errors import ToolFailure

LOCALES = ("zh-TW", "en", "ja")
LOCALE_ALIASES = {"zh-tw": "zh-TW", "zh-cht": "zh-TW", "zh-hant": "zh-TW", "zh": "zh-TW", "en": "en", "en-us": "en",
                  "ja": "ja", "ja-jp": "ja"}
# 要求的語言沒有時：先英文、再中文（假設：台北車站外國旅客多，英文較安全）
FALLBACK = ("en", "zh-TW")


def parse_locale(value: str | None) -> str:
    if value is None or value == "":
        return "zh-TW"
    loc = LOCALE_ALIASES.get(str(value).strip().lower())
    if loc is None:
        raise ToolFailure("INVALID_ARGUMENT", f"不支援的 locale：{value}", "改用 zh-TW、en 或 ja",
                          valid_values=list(LOCALES) + ["zh-cht"])
    return loc


def pick(names: dict[str, str], locale: str) -> tuple[str, str]:
    """回傳 (文字, 實際語言)。"""
    for loc in (locale, *FALLBACK):
        if names.get(loc):
            return names[loc], loc
    for loc, text in names.items():
        if text:
            return text, loc
    return "", locale


_SUFFIXES = ("出入口", "出口", "入口", "の改札", "改札口", "改札", "口", "門", "站", "exit", "entrance")
_PREFIXES = ("exit", "捷運", "台北車站", "台北駅", "臺北車站")


def normalize(text: str) -> str:
    """全形轉半形、小寫、去空白與標點、臺→台。"""
    s = unicodedata.normalize("NFKC", text).lower().replace("臺", "台")
    s = re.sub(r"[\s\-_‐・·、,，。.()（）「」\"'’]+", "", s)
    return s


def strip_affixes(norm: str) -> str:
    """去掉「出口」「門」「Exit」這類字首字尾再比一次（規格「沒有定位時怎麼給起點」）。"""
    s = norm
    changed = True
    while changed and s:
        changed = False
        for p in _PREFIXES:
            if s.startswith(p) and len(s) > len(p):
                s = s[len(p):]
                changed = True
        for suf in _SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf):
                s = s[: -len(suf)]
                changed = True
    return s


# ---- 路線文字模板 ----

TEMPLATES = {
    "zh-TW": {
        "walk": "從{a}走到{b}",
        "walk_gate_enter": "，過{gate}進站（{note}）",
        "walk_gate_exit": "，從{gate}出站（{note}）",
        "arrive": "抵達{b}",
        "escalator_up": "搭電扶梯上到 {floor}",
        "escalator_down": "搭電扶梯下到 {floor}",
        "stairs_up": "走樓梯上到 {floor}",
        "stairs_down": "走樓梯下到 {floor}",
        "elevator": "搭電梯到 {floor}",
        "ramp": "走坡道到 {floor}",
        "gate_note_enter": {"thsr": "需持高鐵車票", "tra": "需持台鐵車票或刷卡", "metro": "需刷卡或持票", None: "需持票"},
        "gate_note_exit": {"thsr": "出站需刷票", "tra": "出站需刷票", "metro": "出站需刷卡", None: "出站需刷票"},
    },
    "en": {
        "walk": "Walk from {a} to {b}",
        "walk_gate_enter": ", entering through the {gate} ({note})",
        "walk_gate_exit": ", leaving through the {gate} ({note})",
        "arrive": "Arrive at {b}",
        "escalator_up": "Take the escalator up to {floor}",
        "escalator_down": "Take the escalator down to {floor}",
        "stairs_up": "Take the stairs up to {floor}",
        "stairs_down": "Take the stairs down to {floor}",
        "elevator": "Take the elevator to {floor}",
        "ramp": "Take the ramp to {floor}",
        "gate_note_enter": {"thsr": "THSR ticket required", "tra": "TRA ticket or card required",
                            "metro": "tap your card or token", None: "ticket required"},
        "gate_note_exit": {"thsr": "tap your ticket to exit", "tra": "tap your ticket to exit",
                           "metro": "tap your card to exit", None: "tap your ticket to exit"},
    },
    "ja": {
        "walk": "{a}から{b}まで歩きます",
        "walk_gate_enter": "。{gate}を通って入場します（{note}）",
        "walk_gate_exit": "。{gate}を通って出場します（{note}）",
        "arrive": "{b}に到着",
        "escalator_up": "エスカレーターで {floor} へ上ります",
        "escalator_down": "エスカレーターで {floor} へ下ります",
        "stairs_up": "階段で {floor} へ上ります",
        "stairs_down": "階段で {floor} へ下ります",
        "elevator": "エレベーターで {floor} へ移動します",
        "ramp": "スロープで {floor} へ移動します",
        "gate_note_enter": {"thsr": "高鉄の切符が必要", "tra": "台鉄の切符またはカードが必要",
                            "metro": "カードまたはトークンが必要", None: "切符が必要"},
        "gate_note_exit": {"thsr": "切符をタッチして出場", "tra": "切符をタッチして出場",
                           "metro": "カードをタッチして出場", None: "切符をタッチして出場"},
    },
}

NOTES = {
    "sample": {"zh-TW": "示意資料，未經現場驗證", "en": "Sample data, not verified on site",
               "ja": "サンプルデータです。現地で確認していません"},
    "walk_assumed": {"zh-TW": "步行時間為示意值，未經現場實測", "en": "Walking times are estimates, not measured on site",
                     "ja": "徒歩時間は目安で、実測していません"},
    "no_hours": {"zh-TW": "營業時間沒有資料", "en": "No opening-hours data", "ja": "営業時間のデータはありません"},
    "no_timetable": {"zh-TW": "沒有時刻表與月台號資料，請看台鐵、高鐵、台北捷運官方資訊",
                     "en": "No timetable or track data; check TRA, THSR or Taipei Metro official information",
                     "ja": "時刻表・番線のデータはありません。各社の公式情報をご確認ください"},
}


def note(key: str, locale: str) -> str:
    return NOTES[key].get(locale) or NOTES[key]["en"]


def tpl(locale: str) -> dict:
    return TEMPLATES.get(locale, TEMPLATES["en"])
