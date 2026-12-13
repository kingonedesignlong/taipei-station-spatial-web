"""讀取並檢查一個場域的 GeoJSON 圖層（Floor、Zone、POI、Node、Edge、Connector）與別名表。"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CATEGORIES = ("exit", "toilet", "accessible_toilet", "ticket", "info", "aed", "gate", "platform", "food")
OPERATORS = ("tra", "thsr", "metro")
CONNECTOR_KINDS = ("elevator", "escalator", "stairs", "ramp")
ZONE_KINDS = ("hall", "corridor", "paid_area", "restricted")
NODE_KINDS = ("junction", "door", "gate", "connector_stop")


class DataError(ValueError):
    """資料不一致。匯入時就擋下，不讓錯的路網上線。"""


@dataclass
class Floor:
    id: str
    label: str
    ordinal: int
    name: dict[str, str]


@dataclass
class Zone:
    id: str
    floor_id: str
    kind: str
    operator: str | None
    name: dict[str, str]


@dataclass
class Node:
    id: str
    floor_id: str
    kind: str
    zone_id: str | None
    paid_area: bool
    name: dict[str, str]
    lon: float
    lat: float


@dataclass
class Edge:
    id: str
    floor_id: str
    a: str
    b: str
    length_m: float
    oneway: bool
    paid_area: bool
    accessible: bool


@dataclass
class Connector:
    id: str
    kind: str
    stops: list[str]
    direction: str  # both、up、down（stops 由上往下排）
    accessible: bool
    name: dict[str, str]


@dataclass
class Poi:
    id: str
    floor_id: str
    node_id: str
    category: str
    operator: str | None
    accessible: bool
    paid_area: bool
    zone_id: str | None
    name: dict[str, str]
    hours: Any
    description: dict[str, str]
    facilities: dict[str, Any]


@dataclass
class Group:
    id: str
    name: dict[str, str]
    aliases: dict[str, list[str]]
    members: list[str]


@dataclass
class CoverageGap:
    area: dict[str, str]
    terms: list[str]
    patterns: list[str]


@dataclass
class Venue:
    venue_id: str
    name: dict[str, str]
    data_version: str
    data_status: str
    coverage: dict[str, str]
    floors: dict[str, Floor]
    zones: dict[str, Zone]
    nodes: dict[str, Node]
    edges: list[Edge]
    connectors: dict[str, Connector]
    pois: dict[str, Poi]
    aliases: list[dict[str, str]]
    groups: dict[str, Group]
    out_of_coverage: list[CoverageGap]
    origin_lat: float = 25.0
    node_to_pois: dict[str, list[str]] = field(default_factory=dict)

    def floor_sorted(self) -> list[Floor]:
        return sorted(self.floors.values(), key=lambda f: -f.ordinal)


def _features(path: Path) -> list[dict[str, Any]]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if obj.get("type") != "FeatureCollection":
        raise DataError(f"{path.name} 不是 FeatureCollection")
    return obj["features"]


def metres_between(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """場域範圍很小，用等距圓柱投影即可（誤差遠小於描圖誤差）。"""
    k = 111_320.0
    dx = (lon2 - lon1) * k * math.cos(math.radians((lat1 + lat2) / 2))
    dy = (lat2 - lat1) * k
    return math.hypot(dx, dy)


def load_venue(venue_dir: Path) -> Venue:
    venue_dir = Path(venue_dir)
    meta = json.loads((venue_dir / "venue.json").read_text(encoding="utf-8"))

    floors = {}
    for f in _features(venue_dir / "floors.geojson"):
        p = f["properties"]
        floors[p["id"]] = Floor(p["id"], p["label"], int(p["ordinal"]), p["name"])

    zones = {}
    for f in _features(venue_dir / "zones.geojson"):
        p = f["properties"]
        zones[p["id"]] = Zone(p["id"], p["floor_id"], p["kind"], p.get("operator"), p["name"])

    nodes = {}
    for f in _features(venue_dir / "nodes.geojson"):
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        nodes[p["id"]] = Node(p["id"], p["floor_id"], p["kind"], p.get("zone_id"), bool(p.get("paid_area")),
                              p.get("name") or {}, lon, lat)

    edges = []
    for f in _features(venue_dir / "edges.geojson"):
        p = f["properties"]
        edges.append(Edge(p["id"], p["floor_id"], p["from"], p["to"], float(p["length_m"]), bool(p.get("oneway")),
                          bool(p.get("paid_area")), bool(p.get("accessible", True))))

    connectors = {}
    for f in _features(venue_dir / "connectors.geojson"):
        p = f["properties"]
        connectors[p["id"]] = Connector(p["id"], p["kind"], list(p["stops"]), p.get("direction", "both"),
                                        bool(p.get("accessible")), p.get("name") or {})

    pois = {}
    for f in _features(venue_dir / "pois.geojson"):
        p = f["properties"]
        pois[p["id"]] = Poi(p["id"], p["floor_id"], p["node_id"], p["category"], p.get("operator"),
                            bool(p.get("accessible", True)), bool(p.get("paid_area")), p.get("zone_id"), p["name"],
                            p.get("hours"), p.get("description") or {}, p.get("facilities") or {})

    alias_obj = json.loads((venue_dir / "aliases.json").read_text(encoding="utf-8"))
    groups = {g["id"]: Group(g["id"], g["name"], g.get("aliases", {}), list(g["members"]))
              for g in alias_obj.get("groups", [])}
    gaps = [CoverageGap(o["area"], list(o.get("terms", [])), list(o.get("patterns", [])))
            for o in alias_obj.get("out_of_coverage", [])]

    venue = Venue(
        venue_id=meta["venue_id"], name=meta["name"], data_version=meta["data_version"],
        data_status=meta.get("data_status", "unknown"), coverage=meta.get("coverage", {}),
        floors=floors, zones=zones, nodes=nodes, edges=edges, connectors=connectors, pois=pois,
        aliases=alias_obj.get("aliases", []), groups=groups, out_of_coverage=gaps,
        origin_lat=float(meta.get("origin", {}).get("lat", 25.0)),
    )
    validate(venue)
    for poi in pois.values():
        venue.node_to_pois.setdefault(poi.node_id, []).append(poi.id)
    return venue


def validate(v: Venue) -> None:
    """匯入檢查：id 參照、類別、樓層一致、長度和座標相符。"""
    problems: list[str] = []
    for z in v.zones.values():
        if z.floor_id not in v.floors:
            problems.append(f"zone {z.id}: 樓層 {z.floor_id} 不存在")
        if z.kind not in ZONE_KINDS:
            problems.append(f"zone {z.id}: kind {z.kind} 不合法")
    for n in v.nodes.values():
        if n.floor_id not in v.floors:
            problems.append(f"node {n.id}: 樓層 {n.floor_id} 不存在")
        if n.kind not in NODE_KINDS:
            problems.append(f"node {n.id}: kind {n.kind} 不合法")
    seen_edges = set()
    for e in v.edges:
        if e.id in seen_edges:
            problems.append(f"edge {e.id}: id 重複")
        seen_edges.add(e.id)
        for end in (e.a, e.b):
            if end not in v.nodes:
                problems.append(f"edge {e.id}: 節點 {end} 不存在")
        if e.a in v.nodes and e.b in v.nodes:
            na, nb = v.nodes[e.a], v.nodes[e.b]
            if na.floor_id != nb.floor_id or na.floor_id != e.floor_id:
                problems.append(f"edge {e.id}: 兩端不在同一樓層（跨樓層要用 Connector）")
            geo = metres_between(na.lon, na.lat, nb.lon, nb.lat)
            if abs(geo - e.length_m) > max(1.0, 0.05 * geo):
                problems.append(f"edge {e.id}: length_m {e.length_m} 和座標算出的 {geo:.1f} 公尺差太多")
    for c in v.connectors.values():
        if c.kind not in CONNECTOR_KINDS:
            problems.append(f"connector {c.id}: kind {c.kind} 不合法")
        if len(c.stops) < 2:
            problems.append(f"connector {c.id}: 至少要兩個停靠點")
        if c.direction not in ("both", "up", "down"):
            problems.append(f"connector {c.id}: direction {c.direction} 不合法")
        floors_seen = set()
        for s in c.stops:
            if s not in v.nodes:
                problems.append(f"connector {c.id}: 停靠點 {s} 不存在")
                continue
            if v.nodes[s].floor_id in floors_seen:
                problems.append(f"connector {c.id}: 同一樓層有兩個停靠點")
            floors_seen.add(v.nodes[s].floor_id)
    for p in v.pois.values():
        if p.category not in CATEGORIES:
            problems.append(f"poi {p.id}: category {p.category} 不合法")
        if p.operator is not None and p.operator not in OPERATORS:
            problems.append(f"poi {p.id}: operator {p.operator} 不合法")
        if p.node_id not in v.nodes:
            problems.append(f"poi {p.id}: node_id {p.node_id} 不存在")
        elif v.nodes[p.node_id].floor_id != p.floor_id:
            problems.append(f"poi {p.id}: 和它的節點不在同一樓層")
        if "zh-TW" not in p.name or "en" not in p.name:
            problems.append(f"poi {p.id}: 至少要有中、英文名稱")
    for a in v.aliases:
        if a["place_id"] not in v.pois:
            problems.append(f"alias {a['alias']}: 地點 {a['place_id']} 不存在")
    for g in v.groups.values():
        for m in g.members:
            if m not in v.pois:
                problems.append(f"group {g.id}: 成員 {m} 不存在")
    if problems:
        raise DataError("資料檢查失敗：\n" + "\n".join(problems))


def load_venues(data_dir: Path) -> dict[str, Venue]:
    venues = {}
    for sub in sorted(Path(data_dir).iterdir()):
        if (sub / "venue.json").exists():
            v = load_venue(sub)
            venues[v.venue_id] = v
    if not venues:
        raise DataError(f"{data_dir} 底下沒有任何場域資料")
    return venues
