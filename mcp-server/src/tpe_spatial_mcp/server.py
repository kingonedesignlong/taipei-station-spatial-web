"""MCP 層：把 tool 呼叫轉給 SpatialService，包成 MCP 結果。

- 成功：structuredContent（符合 outputSchema）＋ content 一段給人看的摘要。
- 失敗：isError=true，structuredContent 與 content 都是 {code, message, hint, ...}，讓 AI 改參數重試或反問。
"""

from __future__ import annotations

import contextvars
import json
import logging
import time
import uuid
from typing import Any

import jsonschema

from mcp import types
from mcp.server.lowlevel import Server

from .config import Settings
from .errors import ToolFailure
from .ratelimit import RateLimiter
from .service import SpatialService
from .text import parse_locale
from .tools import TOOLS, TOOLS_BY_NAME

log = logging.getLogger("tpe_spatial_mcp.calls")

# HTTP 層驗證金鑰後放進來，tool 呼叫用它算用量與寫紀錄。
current_key_label: contextvars.ContextVar[str] = contextvars.ContextVar("current_key_label", default="anonymous")

INSTRUCTIONS = (
    "台北車站室內空間查詢（內部原型，示意資料）。沒有即時定位：使用者說自己在哪裡時，把原文放進 from、near 或 to，"
    "由後端解析，不要自己猜 id。路線一律用 plan_route 或 find_nearby 算，不要自己推。"
    "回答附上 map_url 或 view_url。沒有時刻表與營業時間資料。"
)


_SUMMARY = {
    "zh-TW": {"route": "{a} → {b}：約 {m} 公尺、{min} 分鐘", "map": "地圖：{url}", "near": "{a} 附近 {n} 筆",
              "row": "- {p}（{f}）步行 {w} 分", "then": "，到下一站共 {t} 分", "found": "找到 {n} 筆："},
    "en": {"route": "{a} → {b}: about {m} m, {min} min", "map": "Map: {url}", "near": "{n} places near {a}",
           "row": "- {p} ({f}) {w} min walk", "then": ", {t} min in total to the next stop", "found": "{n} found: "},
    "ja": {"route": "{a} → {b}：約 {m} m、{min} 分", "map": "地図：{url}", "near": "{a} 周辺 {n} 件",
           "row": "- {p}（{f}）徒歩 {w} 分", "then": "、次の目的地まで合計 {t} 分", "found": "{n} 件："},
}


def _summary(name: str, data: dict[str, Any], locale: str) -> str:
    t = _SUMMARY.get(locale, _SUMMARY["en"])
    if name == "plan_route":
        lines = [t["route"].format(a=data["from"]["name"], b=data["to"]["name"], m=data["distance_m"],
                                   min=data["duration_min"])]
        lines += [f"{i}. [{s['floor']}] {s['instruction']}" for i, s in enumerate(data["steps"], 1)]
        lines.append(t["map"].format(url=data["map_url"]))
        return "\n".join(lines)
    if name == "find_nearby":
        lines = [t["near"].format(a=data["near"]["name"], n=data["total"])]
        for r in data["results"]:
            extra = t["then"].format(t=r["total_walk_min"]) if "total_walk_min" in r else ""
            lines.append(t["row"].format(p=r["place"]["name"], f=r["place"]["floor"]["label"],
                                         w=r["walk_from_near_min"]) + extra)
        return "\n".join(lines)
    if name == "search_poi":
        return t["found"].format(n=data["total"]) + ", ".join(
            f"{p['name']} ({p['floor']['label']})" for p in data["results"])
    if name in ("get_poi", "get_venue"):
        label = data["floor"]["label"] if name == "get_poi" else " / ".join(f["label"] for f in data["floors"])
        return f"{data['name']} ({label})"
    return name


def _ok(name: str, data: dict[str, Any], locale: str) -> types.CallToolResult:
    text = _summary(name, data, locale) + "\n\n" + json.dumps(data, ensure_ascii=False)
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], structuredContent=data,
                                isError=False)


def _err(err: dict[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(err, ensure_ascii=False))],
                                structuredContent=err, isError=True)


def _validate_input(name: str, args: dict[str, Any]) -> None:
    schema = TOOLS_BY_NAME[name].inputSchema
    error = jsonschema.exceptions.best_match(jsonschema.Draft202012Validator(schema).iter_errors(args))
    if error is None:
        return
    field = ".".join(str(p) for p in error.absolute_path) or None
    extra: dict[str, Any] = {"field": field}
    if error.validator == "enum":
        extra["valid_values"] = [v for v in error.validator_value if v is not None]
    raise ToolFailure("INVALID_ARGUMENT", f"參數不合法：{error.message}", "照 inputSchema 修正參數後重試", **extra)


def tool_cost(name: str, args: dict[str, Any], heavy: int) -> int:
    if name == "plan_route" or (name == "find_nearby" and args.get("then_to")):
        return heavy
    return 1


def build_server(settings: Settings, service: SpatialService | None = None,
                 limiter: RateLimiter | None = None) -> Server:
    service = service or SpatialService(settings)
    limiter = limiter or RateLimiter(settings.rate_limit.per_minute)
    server: Server = Server("taipei-station-spatial", version="0.1.0", instructions=INSTRUCTIONS)
    server.spatial_service = service  # type: ignore[attr-defined]

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return TOOLS

    # 自己檢查輸入，才能回結構化的 INVALID_ARGUMENT（附合法值），讓 AI 自己修正重試。
    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict[str, Any]) -> types.CallToolResult:
        args = dict(arguments or {})
        started = time.perf_counter()
        key = current_key_label.get()
        code = "OK"
        try:
            if name not in TOOLS_BY_NAME:
                raise ToolFailure("INVALID_ARGUMENT", f"沒有這個 tool：{name}", "", valid_values=list(TOOLS_BY_NAME))
            _validate_input(name, args)
            wait = limiter.take(key, tool_cost(name, args, settings.rate_limit.heavy_cost))
            if wait is not None:
                raise ToolFailure("RATE_LIMITED", "超過每分鐘用量上限", "稍後再試，不要重複發送", retry_after_s=wait)
            if name == "get_venue":
                data = service.get_venue(**args)
            elif name == "search_poi":
                data = service.search_poi(**args)
            elif name == "get_poi":
                data = service.get_poi(**args)
            elif name == "find_nearby":
                data = service.find_nearby(**args)
            else:
                if "from" in args:
                    args["from_"] = args.pop("from")
                data = service.plan_route(**args)
            return _ok(name, data, parse_locale(args.get("locale")))
        except ToolFailure as e:
            code = e.code
            return _err(e.to_dict())
        except TypeError as e:
            code = "INVALID_ARGUMENT"
            return _err(ToolFailure("INVALID_ARGUMENT", f"參數不合法：{e}", "照 inputSchema 修正參數").to_dict())
        except Exception:  # noqa: BLE001
            trace_id = uuid.uuid4().hex[:12]
            code = "INTERNAL"
            log.exception("internal error trace_id=%s", trace_id)
            return _err(ToolFailure("INTERNAL", "後端暫時查不到", "說暫時查不到，不要猜答案", trace_id=trace_id).to_dict())
        finally:
            # 記 tool 名稱、參數、耗時、結果碼、金鑰代號；不記使用者對話。
            log.info(json.dumps({"tool": name, "args": {k: v for k, v in (arguments or {}).items()},
                                 "ms": round((time.perf_counter() - started) * 1000, 1), "code": code, "key": key},
                                ensure_ascii=False))

    return server
