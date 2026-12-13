"""空間查詢服務：5 個 tool 的實際邏輯。

規格的長期架構是「MCP 薄薄一層，呼叫 Laravel 空間 API」。原型階段 Laravel 還沒有，
所以這一層直接讀 GeoJSON 在本機算。之後只要寫一個同樣介面、改成呼叫 HTTP API 的類別，
MCP 層（server.py）不用改。
"""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import quote, urlencode

from .config import Settings
from .data import CATEGORIES, OPERATORS, Poi, Venue, load_venues
from .errors import ToolFailure
from .resolver import Resolved, Resolver
from .routing import AVOIDABLE, Route, RoutingEngine
from .text import normalize, note, parse_locale, pick, tpl

DEFAULT_VENUE = "taipei-main-station"


def _minutes(seconds: float) -> int:
    """分鐘一律無條件進位，寧可多估。"""
    return max(1, math.ceil(seconds / 60 - 1e-9)) if seconds > 0 else 0


class SpatialService:
    def __init__(self, settings: Settings, venues: dict[str, Venue] | None = None) -> None:
        self.settings = settings
        self.venues = venues if venues is not None else load_venues(settings.data_dir)
        self.engines = {vid: RoutingEngine(v, settings.walk) for vid, v in self.venues.items()}
        self.resolvers = {vid: Resolver(v) for vid, v in self.venues.items()}

    # ---- 共用 ----

    def _venue(self, venue_id: str | None) -> tuple[Venue, RoutingEngine, Resolver]:
        vid = venue_id or DEFAULT_VENUE
        if vid not in self.venues:
            raise ToolFailure("VENUE_NOT_FOUND", f"沒有這個場域：{vid}", "改用預設場域 taipei-main-station",
                              available=sorted(self.venues))
        return self.venues[vid], self.engines[vid], self.resolvers[vid]

    def _url(self, path: str, **params: Any) -> str:
        q = {k: v for k, v in params.items() if v not in (None, False, "")}
        if q.get("acc") is True:
            q["acc"] = 1
        return f"{self.settings.web_base_url}{path}" + (f"?{urlencode(q)}" if q else "")

    def place(self, v: Venue, poi: Poi, locale: str) -> dict[str, Any]:
        name, name_locale = pick(poi.name, locale)
        floor = v.floors[poi.floor_id]
        zone = v.zones.get(poi.zone_id) if poi.zone_id else None
        return {
            "id": poi.id,
            "name": name,
            "name_locale": name_locale,
            "category": poi.category,
            "operator": poi.operator,
            "floor": {"id": floor.id, "label": floor.label},
            "zone": {"id": zone.id, "name": pick(zone.name, locale)[0]} if zone else None,
            "paid_area": poi.paid_area,
            "accessible": poi.accessible,
            "view_url": self._url(f"/p/{quote(poi.id)}", lang=locale),
        }

    def _resolve_one(self, v: Venue, eng: RoutingEngine, res: Resolver, text: str, role: str, locale: str,
                     accessible: bool = False, avoid: frozenset[str] = frozenset(),
                     other_node: str | None = None) -> tuple[Poi, dict[str, Any], list[dict[str, Any]]]:
        """回傳 (地點, 給 AI 看的 resolved 物件, alternatives)。

        role：origin（起點）或 destination（終點）。群組當終點時取路網上離 other_node 最近的成員。
        """
        if not text or not str(text).strip():
            raise ToolFailure("INVALID_ARGUMENT", f"{role} 不能是空字串", "給地點 id，或使用者說的位置，例如「M3」")
        r: Resolved = res.resolve(str(text))
        if r.status == "ok":
            poi = v.pois[r.poi_id]
            return poi, self._resolved_obj(poi, r, locale), []
        if r.status == "group":
            group = v.groups[r.group_id]
            members = [v.pois[m] for m in group.members]
            if role == "origin" or other_node is None:
                raise ToolFailure(
                    "AMBIGUOUS_PLACE", f"「{text}」對到多個地點，不知道是哪一個",
                    "請使用者說明是哪一個，再用候選的 id 重試",
                    candidates=[self.place(v, p, locale) for p in members[:5]])
            # 終點：取最近的成員
            times = eng.to_target(other_node, accessible, avoid) if role == "then_to" else \
                eng.from_source(other_node, accessible, avoid)
            def cost(p: Poi) -> float:
                t = times.get(p.node_id)
                if t is None:
                    return float("inf")
                return t if isinstance(t, float) else t[0]
            ranked = sorted(members, key=cost)
            best = ranked[0]
            if cost(best) == float("inf"):
                raise ToolFailure("NO_ROUTE", f"到「{text}」的任何一個地點都沒有路",
                                  "無障礙條件下走不到時，可問使用者是否改走一般路線",
                                  blocked_by="accessible" if accessible else ("avoid" if avoid else "network"))
            alts = [self.place(v, p, locale) for p in ranked[1:] if cost(p) != float("inf")]
            resolved = self._resolved_obj(best, r, locale)
            resolved["group"] = pick(group.name, locale)[0]
            return best, resolved, alts
        if r.status == "ambiguous":
            raise ToolFailure("AMBIGUOUS_PLACE", f"「{text}」對到多個地點", "請使用者說明是哪一個，再用候選的 id 重試",
                              candidates=[self.place(v, v.pois[c], locale) for c in r.candidates])
        if r.status == "out_of_coverage":
            area = pick(r.area or {}, locale)[0]
            raise ToolFailure("OUT_OF_COVERAGE", f"「{text}」在{area}，MVP 還沒有這區的資料",
                              "告訴使用者這區還沒有資料，不要自己指路", area=area)
        raise ToolFailure("PLACE_NOT_FOUND", f"找不到「{text}」",
                          "用建議的地點重試，或請使用者描述附近看到的標示",
                          suggestions=[self.place(v, v.pois[c], locale) for c in r.candidates])

    def _resolved_obj(self, poi: Poi, r: Resolved, locale: str) -> dict[str, Any]:
        return {"id": poi.id, "name": pick(poi.name, locale)[0], "resolved_from": r.text, "match": r.match}

    @staticmethod
    def _check_limit(value: Any, default: int, maximum: int, name: str) -> int:
        if value is None:
            return default
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ToolFailure("INVALID_ARGUMENT", f"{name} 要是整數", f"1 到 {maximum}")
        if not 1 <= n <= maximum:
            raise ToolFailure("INVALID_ARGUMENT", f"{name} 要在 1 到 {maximum} 之間", f"1 到 {maximum}")
        return n

    @staticmethod
    def _check_category(category: str | None) -> str | None:
        if category in (None, ""):
            return None
        if category not in CATEGORIES:
            raise ToolFailure("INVALID_ARGUMENT", f"不支援的 category：{category}", "改用合法值",
                              valid_values=list(CATEGORIES))
        return category

    @staticmethod
    def _check_avoid(avoid: Any) -> frozenset[str]:
        if not avoid:
            return frozenset()
        if isinstance(avoid, str):
            avoid = [avoid]
        bad = [a for a in avoid if a not in AVOIDABLE]
        if bad:
            raise ToolFailure("INVALID_ARGUMENT", f"avoid 不支援：{', '.join(map(str, bad))}", "改用合法值",
                              valid_values=list(AVOIDABLE))
        return frozenset(avoid)

    # ---- 1. get_venue ----

    def get_venue(self, venue_id: str | None = None, locale: str | None = None) -> dict[str, Any]:
        loc = parse_locale(locale)
        v, _, _ = self._venue(venue_id)
        floors = []
        for f in v.floor_sorted():
            floors.append({"id": f.id, "label": f.label, "name": pick(f.name, loc)[0], "ordinal": f.ordinal,
                           "poi_count": sum(1 for p in v.pois.values() if p.floor_id == f.id)})
        return {
            "venue_id": v.venue_id,
            "name": pick(v.name, loc)[0],
            "floors": floors,
            "categories": list(CATEGORIES),
            "coverage": pick(v.coverage, loc)[0],
            "not_covered": [pick(g.area, loc)[0] for g in v.out_of_coverage],
            "data_version": v.data_version,
            "data_status": v.data_status,
            "map_url": self._url("/", lang=loc),
            "notes": [note("sample", loc), note("no_timetable", loc)],
        }

    # ---- 2. search_poi ----

    def search_poi(self, query: str | None = None, category: str | None = None, floor_id: str | None = None,
                   operator: str | None = None, accessible_only: bool = False, limit: int | None = None,
                   venue_id: str | None = None, locale: str | None = None) -> dict[str, Any]:
        loc = parse_locale(locale)
        v, _, res = self._venue(venue_id)
        category = self._check_category(category)
        limit = self._check_limit(limit, 10, 30, "limit")
        if floor_id and floor_id not in v.floors:
            raise ToolFailure("INVALID_ARGUMENT", f"沒有這個樓層：{floor_id}", "改用 get_venue 回傳的樓層 id",
                              valid_values=[f.id for f in v.floor_sorted()])
        if operator and operator not in OPERATORS:
            raise ToolFailure("INVALID_ARGUMENT", f"不支援的 operator：{operator}", "改用合法值",
                              valid_values=list(OPERATORS))
        qn = normalize(query) if query else ""
        hits: list[tuple[int, Poi, str]] = []
        for poi in v.pois.values():
            if category and poi.category != category:
                continue
            if floor_id and poi.floor_id != floor_id:
                continue
            if operator and poi.operator != operator:
                continue
            if accessible_only and not poi.accessible:
                continue
            if qn:
                m = res.match_place(poi.id, qn)
                if m is None:
                    continue
                hits.append((m[0], poi, m[1]))
            else:
                hits.append((0, poi, ""))
        hits.sort(key=lambda h: (-h[0], -v.floors[h[1].floor_id].ordinal, h[1].id))
        out = {
            "total": len(hits),
            "results": [dict(self.place(v, p, loc), match=word or None) for _, p, word in hits[:limit]],
            "data_version": v.data_version,
        }
        if len(hits) > limit:
            by_floor: dict[str, int] = {}
            by_cat: dict[str, int] = {}
            for _, p, _ in hits:
                by_floor[p.floor_id] = by_floor.get(p.floor_id, 0) + 1
                by_cat[p.category] = by_cat.get(p.category, 0) + 1
            out["narrow_by"] = {"floor_id": by_floor, "category": by_cat}
        if not hits and qn:
            r = res.resolve(query)
            if r.status == "out_of_coverage":
                out["notes"] = [f"「{query}」在{pick(r.area or {}, loc)[0]}，MVP 還沒有這區的資料"]
        return out

    # ---- 3. get_poi ----

    def get_poi(self, poi_id: str, venue_id: str | None = None, locale: str | None = None) -> dict[str, Any]:
        loc = parse_locale(locale)
        v, eng, res = self._venue(venue_id)
        poi, _, _ = self._resolve_one(v, eng, res, poi_id, "origin", loc)
        reach = eng.from_source(poi.node_id)
        nearby = []
        for other in v.pois.values():
            if other.id == poi.id or other.node_id not in reach:
                continue
            nearby.append((reach[other.node_id][1], other))
        nearby.sort(key=lambda t: (t[0], t[1].id))
        connectors = []
        for c in v.connectors.values():
            if c.kind not in ("elevator", "escalator"):
                continue
            stop = next((s for s in c.stops if v.nodes[s].floor_id == poi.floor_id), None)
            if stop and stop in reach:
                connectors.append((reach[stop][1], c))
        connectors.sort(key=lambda t: (t[0], t[1].id))
        nearest_by_kind = {}
        for m, c in connectors:
            nearest_by_kind.setdefault(c.kind, (m, c))
        aliases: dict[str, list[str]] = {}
        for lang, name in poi.name.items():
            aliases.setdefault(lang, []).append(name)
        for a in v.aliases:
            if a["place_id"] == poi.id and a["alias"] not in aliases.get(a["lang"], []):
                aliases.setdefault(a["lang"], []).append(a["alias"])
        return dict(
            self.place(v, poi, loc),
            description=pick(poi.description, loc)[0] or None,
            aliases=aliases,
            hours=poi.hours,
            facilities=poi.facilities,
            nearby=[dict(self.place(v, o, loc), walk_m=round(m)) for m, o in nearby[:5]],
            connectors=[{"id": c.id, "kind": c.kind, "name": pick(c.name, loc)[0], "accessible": c.accessible,
                         "walk_m": round(m)} for m, c in sorted(nearest_by_kind.values(), key=lambda t: t[0])],
            data_version=v.data_version,
            notes=[note("sample", loc)] + ([note("no_hours", loc)] if poi.hours is None else []),
        )

    # ---- 4. find_nearby ----

    def find_nearby(self, near: str, category: str | None = None, query: str | None = None,
                    max_walk_min: int | None = None, accessible: bool = False, then_to: str | None = None,
                    limit: int | None = None, venue_id: str | None = None, locale: str | None = None
                    ) -> dict[str, Any]:
        loc = parse_locale(locale)
        v, eng, res = self._venue(venue_id)
        category = self._check_category(category)
        limit = self._check_limit(limit, 5, 15, "limit")
        max_walk = self._check_limit(max_walk_min, 10, 120, "max_walk_min")
        origin, near_obj, _ = self._resolve_one(v, eng, res, near, "origin", loc)
        reach = eng.from_source(origin.node_id, accessible)

        then_obj = None
        back: dict[str, float] | None = None
        if then_to:
            r = res.resolve(str(then_to))
            if r.status == "group":
                # 群組終點：每個候選取離它最近的成員
                group = v.groups[r.group_id]
                back = {}
                for m in group.members:
                    for node, s in eng.to_target(v.pois[m].node_id, accessible).items():
                        if s < back.get(node, float("inf")):
                            back[node] = s
                then_obj = {"group": pick(group.name, loc)[0], "resolved_from": str(then_to),
                            "members": [self.place(v, v.pois[m], loc) for m in group.members]}
            else:
                dest, then_obj, _ = self._resolve_one(v, eng, res, then_to, "destination", loc)
                back = eng.to_target(dest.node_id, accessible)

        qn = normalize(query) if query else ""
        rows = []
        for poi in v.pois.values():
            if poi.id == origin.id or poi.node_id not in reach:
                continue
            if category and poi.category != category:
                continue
            if qn and res.match_place(poi.id, qn) is None:
                continue
            secs, metres = reach[poi.node_id]
            if secs > max_walk * 60:
                continue
            row: dict[str, Any] = {
                "place": dict(self.place(v, poi, loc), hours=poi.hours),
                "walk_from_near_m": round(metres),
                "walk_from_near_min": _minutes(secs),
                "route_url": self._url("/r", **{"from": origin.id, "to": poi.id}, acc=accessible, lang=loc),
            }
            sort_key = secs
            if back is not None:
                to_s = back.get(poi.node_id)
                if to_s is None:
                    continue  # 從這裡走不到下一站，不推薦
                row["walk_to_then_min"] = _minutes(to_s)
                row["total_walk_min"] = _minutes(secs + to_s)
                sort_key = secs + to_s
            rows.append((sort_key, poi.id, row))
        rows.sort(key=lambda t: (t[0], t[1]))
        notes = [note("walk_assumed", loc), note("sample", loc)]
        if any(r[2]["place"]["hours"] is None for r in rows[:limit]):
            notes.insert(0, note("no_hours", loc))
        out: dict[str, Any] = {
            "near": near_obj,
            "accessible": accessible,
            "max_walk_min": max_walk,
            "total": len(rows),
            "results": [r[2] for r in rows[:limit]],
            "data_version": v.data_version,
            "notes": notes,
        }
        if then_obj is not None:
            out["then_to"] = then_obj
        return out

    # ---- 5. plan_route ----

    def plan_route(self, from_: str, to: str, accessible: bool = False, avoid: Any = None,
                   venue_id: str | None = None, locale: str | None = None) -> dict[str, Any]:
        loc = parse_locale(locale)
        v, eng, res = self._venue(venue_id)
        avoid_set = self._check_avoid(avoid)
        start, from_obj, _ = self._resolve_one(v, eng, res, from_, "origin", loc)
        end, to_obj, alternatives = self._resolve_one(v, eng, res, to, "destination", loc, accessible, avoid_set,
                                                      other_node=start.node_id)
        route = eng.route(start.node_id, end.node_id, accessible, avoid_set)
        if route is None:
            blocked = "network"
            if accessible and eng.route(start.node_id, end.node_id, False, avoid_set) is not None:
                blocked = "accessible"
            elif avoid_set and eng.route(start.node_id, end.node_id, accessible, frozenset()) is not None:
                blocked = "avoid"
            msg = {"accessible": "無障礙條件下（只走電梯）走不到", "avoid": "避開指定設施後走不到",
                   "network": "兩點之間沒有路"}[blocked]
            raise ToolFailure("NO_ROUTE", msg, "說明原因，必要時問使用者是否改走一般路線", blocked_by=blocked)
        steps, gates = self._steps(v, route, loc)
        floors_seen: list[str] = []
        for n in route.nodes:
            label = v.floors[v.nodes[n].floor_id].label
            if not floors_seen or floors_seen[-1] != label:
                floors_seen.append(label)
        out = {
            "from": from_obj,
            "to": to_obj,
            "accessible": accessible,
            "avoid": sorted(avoid_set),
            "distance_m": round(route.metres),
            "duration_s": round(route.seconds),
            "duration_min": _minutes(route.seconds),
            "floor_changes": sum(1 for leg in route.legs if leg.arc.kind != "walk"),
            "floors": floors_seen,
            "gates": gates,
            "steps": steps,
            "map_url": self._url("/r", **{"from": start.id, "to": end.id}, acc=accessible, lang=loc),
            "data_version": v.data_version,
            "notes": [note("sample", loc), note("walk_assumed", loc)],
        }
        if alternatives:
            out["alternatives"] = alternatives
        return out

    def _steps(self, v: Venue, route: Route, loc: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        t = tpl(loc)
        nodes, legs = route.nodes, route.legs
        steps: list[dict[str, Any]] = []
        gates: list[dict[str, Any]] = []

        def name(nid: str) -> str:
            pois = v.node_to_pois.get(nid)
            if pois:
                return pick(v.pois[pois[0]].name, loc)[0]
            return pick(v.nodes[nid].name, loc)[0] or nid

        def label(nid: str) -> str:
            return v.floors[v.nodes[nid].floor_id].label

        i = 0
        while i < len(legs):
            leg = legs[i]
            if leg.arc.kind != "walk":
                a, b = v.nodes[leg.a], v.nodes[leg.b]
                down = v.floors[b.floor_id].ordinal < v.floors[a.floor_id].ordinal
                key = {"escalator": "escalator_down" if down else "escalator_up",
                       "stairs": "stairs_down" if down else "stairs_up"}.get(leg.arc.kind, leg.arc.kind)
                steps.append({
                    "floor": f"{label(leg.a)}→{label(leg.b)}",
                    "instruction": t[key].format(floor=label(leg.b)),
                    "connector": leg.arc.ref,
                    "connector_kind": leg.arc.kind,
                    "duration_s": round(leg.seconds),
                })
                i += 1
                continue
            j = i
            metres = seconds = 0.0
            text_extra = ""
            while j < len(legs) and legs[j].arc.kind == "walk":
                metres += legs[j].metres
                seconds += legs[j].seconds
                mid = legs[j].b
                if v.nodes[mid].kind == "gate":
                    prev_paid = v.nodes[legs[j].a].paid_area
                    nxt = legs[j + 1].b if j + 1 < len(legs) else None
                    next_paid = v.nodes[nxt].paid_area if nxt else False
                    action = "enter" if next_paid and not prev_paid else ("exit" if prev_paid and not next_paid else "pass")
                    poi_ids = v.node_to_pois.get(mid, [])
                    op = v.pois[poi_ids[0]].operator if poi_ids else None
                    gnote = t["gate_note_exit" if action == "exit" else "gate_note_enter"].get(op) or ""
                    gname = name(mid)
                    gates.append({"id": poi_ids[0] if poi_ids else mid, "name": gname, "operator": op,
                                  "action": action, "note": gnote})
                    text_extra += t["walk_gate_exit" if action == "exit" else "walk_gate_enter"].format(
                        gate=gname, note=gnote)
                j += 1
            start_node, end_node = legs[i].a, legs[j - 1].b
            steps.append({
                "floor": label(start_node),
                "instruction": t["walk"].format(a=name(start_node), b=name(end_node)) + text_extra,
                "distance_m": round(metres),
                "duration_s": round(seconds),
            })
            i = j
        if nodes:
            steps.append({"floor": label(nodes[-1]), "instruction": t["arrive"].format(b=name(nodes[-1]))})
        return steps, gates
