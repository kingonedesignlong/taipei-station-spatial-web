"""路徑服務：把 Edge 與 Connector 合成一張圖，用 Dijkstra 算最短時間路線。

路線一律由這裡算，不讓 AI 猜（規格「plan_route」一節）。圖很小（一個車站數百個節點），
Dijkstra 已經夠快；之後節點變多可換 A*，介面不變。
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from functools import lru_cache

from .config import WalkModel
from .data import Venue

AVOIDABLE = ("stairs", "escalator")


@dataclass(frozen=True)
class Arc:
    to: str
    kind: str  # walk、elevator、escalator、stairs、ramp
    length_m: float  # 平面距離（walk）或規格假設的垂直段距離
    floors: int  # 跨幾層（walk 為 0）
    accessible: bool
    ref: str  # edge id 或 connector id


@dataclass(frozen=True)
class Leg:
    a: str
    b: str
    arc: Arc
    seconds: float
    metres: float


@dataclass(frozen=True)
class Route:
    nodes: tuple[str, ...]
    legs: tuple[Leg, ...]
    seconds: float
    metres: float


class RoutingEngine:
    def __init__(self, venue: Venue, walk: WalkModel) -> None:
        self.venue = venue
        self.walk = walk
        self.out: dict[str, list[Arc]] = {nid: [] for nid in venue.nodes}
        self.inc: dict[str, list[tuple[str, Arc]]] = {nid: [] for nid in venue.nodes}
        for e in venue.edges:
            self._add(e.a, Arc(e.b, "walk", e.length_m, 0, e.accessible, e.id))
            if not e.oneway:
                self._add(e.b, Arc(e.a, "walk", e.length_m, 0, e.accessible, e.id))
        for c in venue.connectors.values():
            ords = [venue.floors[venue.nodes[s].floor_id].ordinal for s in c.stops]
            for i, si in enumerate(c.stops):
                for j, sj in enumerate(c.stops):
                    if i == j:
                        continue
                    going_down = ords[j] < ords[i]
                    if c.direction == "down" and not going_down:
                        continue
                    if c.direction == "up" and going_down:
                        continue
                    floors = abs(ords[i] - ords[j])
                    if c.kind == "escalator":
                        length = walk.escalator_m_per_floor * floors
                    elif c.kind in ("stairs", "ramp"):
                        length = walk.stairs_m_per_floor * floors
                    else:
                        length = 0.0
                    self._add(si, Arc(sj, c.kind, length, floors, c.accessible, c.id))
        self._cache = lru_cache(maxsize=2048)(self._route_uncached)

    def _add(self, a: str, arc: Arc) -> None:
        self.out[a].append(arc)
        self.inc[arc.to].append((a, arc))

    # ---- 成本 ----

    def allowed(self, arc: Arc, accessible: bool, avoid: frozenset[str]) -> bool:
        if arc.kind in avoid:
            return False
        if accessible:
            if arc.kind == "walk":
                return arc.accessible
            return arc.accessible and arc.kind in ("elevator", "ramp")
        return True

    def seconds(self, arc: Arc, accessible: bool) -> float:
        w = self.walk
        speed = w.accessible_speed_mps if accessible else w.walk_speed_mps
        if arc.kind == "walk":
            return arc.length_m / speed
        if arc.kind == "escalator":
            return w.escalator_s_per_floor * arc.floors
        if arc.kind == "stairs":
            return arc.length_m / (speed * w.stairs_speed_factor)
        if arc.kind == "ramp":
            return arc.length_m / speed
        return w.elevator_wait_s + w.elevator_s_per_floor * arc.floors

    # ---- 查詢 ----

    def route(self, start: str, end: str, accessible: bool = False, avoid: frozenset[str] = frozenset()) -> Route | None:
        return self._cache(start, end, accessible, frozenset(avoid))

    def _route_uncached(self, start: str, end: str, accessible: bool, avoid: frozenset[str]) -> Route | None:
        if start == end:
            return Route((start,), (), 0.0, 0.0)
        dist, prev = self._dijkstra(start, accessible, avoid, target=end)
        if end not in dist:
            return None
        legs: list[Leg] = []
        cur = end
        while cur != start:
            p, arc = prev[cur]
            legs.append(Leg(p, cur, arc, self.seconds(arc, accessible), arc.length_m))
            cur = p
        legs.reverse()
        nodes = (start, *(leg.b for leg in legs))
        return Route(nodes, tuple(legs), sum(l.seconds for l in legs), sum(l.metres for l in legs))

    def _dijkstra(self, start: str, accessible: bool, avoid: frozenset[str], target: str | None = None,
                  reverse: bool = False):
        dist: dict[str, float] = {start: 0.0}
        prev: dict[str, tuple[str, Arc]] = {}
        heap = [(0.0, start)]
        done: set[str] = set()
        while heap:
            d, u = heapq.heappop(heap)
            if u in done:
                continue
            done.add(u)
            if u == target:
                break
            arcs = ((a, arc) for a, arc in self.inc[u]) if reverse else ((arc.to, arc) for arc in self.out[u])
            for v, arc in arcs:
                if not self.allowed(arc, accessible, avoid):
                    continue
                nd = d + self.seconds(arc, accessible)
                if nd < dist.get(v, float("inf")) - 1e-9:
                    dist[v] = nd
                    prev[v] = (u, arc)
                    heapq.heappush(heap, (nd, v))
        return dist, prev

    def from_source(self, start: str, accessible: bool = False, avoid: frozenset[str] = frozenset()
                    ) -> dict[str, tuple[float, float]]:
        """單一起點到所有節點：{節點: (秒, 公尺)}。"""
        dist, prev = self._dijkstra(start, accessible, frozenset(avoid))
        return {n: (s, self._metres(n, start, prev)) for n, s in dist.items()}

    def to_target(self, target: str, accessible: bool = False, avoid: frozenset[str] = frozenset()
                  ) -> dict[str, float]:
        """所有節點到單一終點的秒數（反向圖）。"""
        dist, _ = self._dijkstra(target, accessible, frozenset(avoid), reverse=True)
        return dist

    @staticmethod
    def _metres(node: str, start: str, prev: dict) -> float:
        total = 0.0
        while node != start:
            p, arc = prev[node]
            total += arc.length_m
            node = p
        return total
