"""5 個 tool 的名稱、說明、輸入與輸出 schema（規格「MVP 的 5 個 tool」一節）。"""

from __future__ import annotations

from mcp import types

from .data import CATEGORIES, OPERATORS
from .routing import AVOIDABLE

LOCALE_PARAM = {
    "type": "string",
    "enum": ["zh-TW", "en", "ja", "zh-cht"],
    "default": "zh-TW",
    "description": "回傳文字的語言。搜尋不分語言；要求的語言沒有時依序退回 en、zh-TW，name_locale 會標出實際語言。",
}
VENUE_PARAM = {"type": "string", "default": "taipei-main-station", "description": "場域 id，MVP 只有 taipei-main-station。"}

COMMON_RULES = (
    "\n\n規則：路線與步行時間只能來自 plan_route 或 find_nearby，不要自己推算；查不到就說查不到；"
    "回答時附上回傳的 map_url 或 view_url；這是內部原型的示意資料，未經現場驗證。"
    "沒有時刻表、月台號、營業時間與設施即時狀態，遇到這類問題請使用者看台鐵、高鐵、台北捷運官方資訊。"
)

NULLABLE_STR = {"type": ["string", "null"]}

PLACE_SCHEMA = {
    "type": "object",
    "required": ["id", "name", "name_locale", "category", "floor", "paid_area", "accessible", "view_url"],
    "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "name_locale": {"type": "string"},
        "category": {"type": "string", "enum": list(CATEGORIES)},
        "operator": {"type": ["string", "null"], "enum": [*OPERATORS, None]},
        "floor": {"type": "object", "required": ["id", "label"],
                  "properties": {"id": {"type": "string"}, "label": {"type": "string"}}},
        "zone": {"type": ["object", "null"]},
        "paid_area": {"type": "boolean"},
        "accessible": {"type": "boolean"},
        "view_url": {"type": "string"},
    },
}

RESOLVED_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "resolved_from": {"type": "string"},
        "match": {"type": "string"},
        "group": {"type": "string"},
        "members": {"type": "array", "items": PLACE_SCHEMA},
    },
}

NOTES_SCHEMA = {"type": "array", "items": {"type": "string"}}

READ_ONLY = types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def _tool(name: str, title: str, description: str, props: dict, required: list[str], output: dict) -> types.Tool:
    props = dict(props)
    props["venue_id"] = VENUE_PARAM
    props["locale"] = LOCALE_PARAM
    return types.Tool(
        name=name,
        title=title,
        description=description + COMMON_RULES,
        inputSchema={"type": "object", "properties": props, "required": required, "additionalProperties": False},
        outputSchema=output,
        annotations=READ_ONLY,
    )


GET_VENUE = _tool(
    "get_venue", "台北車站：場域與樓層",
    "取得場域資訊：有哪些樓層、資料涵蓋到哪、哪些區域還沒做（not_covered）、資料版本。"
    "回答「這裡有什麼」「有沒有某區資料」之前先呼叫。",
    {}, [],
    {
        "type": "object",
        "required": ["venue_id", "name", "floors", "coverage", "not_covered", "data_version", "map_url"],
        "properties": {
            "venue_id": {"type": "string"},
            "name": {"type": "string"},
            "floors": {"type": "array", "items": {
                "type": "object", "required": ["id", "label", "name", "ordinal"],
                "properties": {"id": {"type": "string"}, "label": {"type": "string"}, "name": {"type": "string"},
                               "ordinal": {"type": "integer"}, "poi_count": {"type": "integer"}}}},
            "categories": {"type": "array", "items": {"type": "string"}},
            "coverage": {"type": "string"},
            "not_covered": {"type": "array", "items": {"type": "string"}},
            "data_version": {"type": "string"},
            "data_status": {"type": "string"},
            "map_url": {"type": "string"},
            "notes": NOTES_SCHEMA,
        },
    },
)

SEARCH_POI = _tool(
    "search_poi", "台北車站：找地點",
    "用名稱、別名或類別找地點（中、英、日都比對，例如「M3」「高鐵售票」「Exit M3」「トイレ」）。"
    "也是把使用者說的位置轉成地點 id 的方式。只回地點，不給路線；要路線請用 plan_route。"
    "結果超過 limit 時會附 narrow_by，可用樓層或類別縮小範圍。",
    {
        "query": {"type": ["string", "null"], "description": "名稱或別名，任何語言"},
        "category": {"type": ["string", "null"], "enum": [*CATEGORIES, None]},
        "floor_id": {"type": ["string", "null"], "description": "限定樓層，用 get_venue 的樓層 id"},
        "operator": {"type": ["string", "null"], "enum": [*OPERATORS, None]},
        "accessible_only": {"type": "boolean", "default": False},
        "limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 10},
    },
    [],
    {
        "type": "object",
        "required": ["total", "results"],
        "properties": {
            "total": {"type": "integer"},
            "results": {"type": "array", "items": {**PLACE_SCHEMA, "properties": {
                **PLACE_SCHEMA["properties"], "match": NULLABLE_STR}}},
            "narrow_by": {"type": "object"},
            "data_version": {"type": "string"},
            "notes": NOTES_SCHEMA,
        },
    },
)

GET_POI = _tool(
    "get_poi", "台北車站：地點詳情",
    "取得單一地點的詳情：說明、各語言別名、營業時間、設施、附近 5 個地點（路網步行公尺）、最近的電梯與電扶梯。"
    "hours 為 null 時要說「沒有營業時間資料」，不能自己推測。",
    {"poi_id": {"type": "string", "description": "地點 id（search_poi 回傳的 id）"}},
    ["poi_id"],
    {
        "type": "object",
        "required": PLACE_SCHEMA["required"] + ["nearby", "connectors", "hours"],
        "properties": {
            **PLACE_SCHEMA["properties"],
            "description": NULLABLE_STR,
            "aliases": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
            "hours": {},
            "facilities": {"type": "object"},
            "nearby": {"type": "array", "items": {**PLACE_SCHEMA, "properties": {
                **PLACE_SCHEMA["properties"], "walk_m": {"type": "integer"}}}},
            "connectors": {"type": "array", "items": {
                "type": "object", "required": ["id", "kind", "name", "walk_m"],
                "properties": {"id": {"type": "string"}, "kind": {"type": "string"}, "name": {"type": "string"},
                               "accessible": {"type": "boolean"}, "walk_m": {"type": "integer"}}}},
            "data_version": {"type": "string"},
            "notes": NOTES_SCHEMA,
        },
    },
)

FIND_NEARBY = _tool(
    "find_nearby", "台北車站：附近有什麼",
    "找某處附近的地點，依路網實際步行時間排序（不是直線距離）。"
    "near 可以是地點 id，或使用者說的位置原文（例如「M3」「Exit M3」），由後端解析，不要自己猜 id。"
    "有填 then_to 時，每筆多回傳從該地點走去 then_to 的時間與 total_walk_min（每段分別無條件進位到分鐘），"
    "例如「40 分鐘後搭高鐵，附近吃什麼」：直接拿 total_walk_min 和剩餘時間比較，不要自己加減。"
    "near 對到多個地點時回 AMBIGUOUS_PLACE，請反問使用者。",
    {
        "near": {"type": "string", "description": "起點：地點 id 或使用者說的位置原文"},
        "category": {"type": ["string", "null"], "enum": [*CATEGORIES, None]},
        "query": {"type": ["string", "null"], "description": "例如「便當」「咖啡」"},
        "max_walk_min": {"type": "integer", "minimum": 1, "maximum": 120, "default": 10,
                         "description": "單程步行上限（分鐘）"},
        "accessible": {"type": "boolean", "default": False, "description": "用無障礙路線（只走電梯）計算"},
        "then_to": {"type": ["string", "null"], "description": "之後要去的地方：地點 id 或原文"},
        "limit": {"type": "integer", "minimum": 1, "maximum": 15, "default": 5},
    },
    ["near"],
    {
        "type": "object",
        "required": ["near", "results", "total", "notes"],
        "properties": {
            "near": RESOLVED_SCHEMA,
            "then_to": RESOLVED_SCHEMA,
            "accessible": {"type": "boolean"},
            "max_walk_min": {"type": "integer"},
            "total": {"type": "integer"},
            "results": {"type": "array", "items": {
                "type": "object",
                "required": ["place", "walk_from_near_m", "walk_from_near_min", "route_url"],
                "properties": {
                    "place": PLACE_SCHEMA,
                    "walk_from_near_m": {"type": "integer"},
                    "walk_from_near_min": {"type": "integer"},
                    "walk_to_then_min": {"type": "integer"},
                    "total_walk_min": {"type": "integer"},
                    "route_url": {"type": "string"},
                }}},
            "data_version": {"type": "string"},
            "notes": NOTES_SCHEMA,
        },
    },
)

STEP_SCHEMA = {
    "type": "object",
    "required": ["floor", "instruction"],
    "properties": {
        "floor": {"type": "string"},
        "instruction": {"type": "string"},
        "distance_m": {"type": "integer"},
        "duration_s": {"type": "integer"},
        "connector": {"type": "string"},
        "connector_kind": {"type": "string"},
    },
}

PLAN_ROUTE = _tool(
    "plan_route", "台北車站：跨樓層路線",
    "唯一能給路線的 tool。後端在路網上算最短時間路線，回傳步驟、距離、步行時間、要過的閘門與 map_url。"
    "from、to 可以是地點 id，或使用者說的位置原文（「M3」「高鐵月台」「Exit M3」），不要自己猜 id。"
    "推嬰兒車、坐輪椅、拖大行李時用 accessible=true（只走電梯）。"
    "gates 不為空時，提醒使用者過閘門要持票或刷卡。"
    "to 是群組（例如「廁所」）時取最近的一個，其他列在 alternatives；from 對到多個地點時回 AMBIGUOUS_PLACE，請反問。"
    "認得但沒做的區域（地下街 Y/Z/K 出口、京站、轉運站、2F 美食街）回 OUT_OF_COVERAGE，不要自己指路。",
    {
        "from": {"type": "string", "description": "起點：地點 id 或使用者說的位置原文"},
        "to": {"type": "string", "description": "終點：地點 id 或使用者說的位置原文"},
        "accessible": {"type": "boolean", "default": False},
        "avoid": {"type": ["array", "null"], "items": {"type": "string", "enum": list(AVOIDABLE)}},
    },
    ["from", "to"],
    {
        "type": "object",
        "required": ["from", "to", "distance_m", "duration_s", "duration_min", "steps", "gates", "map_url"],
        "properties": {
            "from": RESOLVED_SCHEMA,
            "to": RESOLVED_SCHEMA,
            "accessible": {"type": "boolean"},
            "avoid": {"type": "array", "items": {"type": "string"}},
            "distance_m": {"type": "integer"},
            "duration_s": {"type": "integer"},
            "duration_min": {"type": "integer"},
            "floor_changes": {"type": "integer"},
            "floors": {"type": "array", "items": {"type": "string"}},
            "gates": {"type": "array", "items": {
                "type": "object", "required": ["id", "name", "action", "note"],
                "properties": {"id": {"type": "string"}, "name": {"type": "string"},
                               "operator": NULLABLE_STR, "action": {"type": "string", "enum": ["enter", "exit", "pass"]},
                               "note": {"type": "string"}}}},
            "steps": {"type": "array", "items": STEP_SCHEMA},
            "alternatives": {"type": "array", "items": PLACE_SCHEMA},
            "map_url": {"type": "string"},
            "data_version": {"type": "string"},
            "notes": NOTES_SCHEMA,
        },
    },
)

TOOLS = [GET_VENUE, SEARCH_POI, GET_POI, FIND_NEARBY, PLAN_ROUTE]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
