"""把使用者說的位置（「M3」「Exit M3」「高鐵月台」「我在廁所旁邊」）解析成地點 id。

規則照規格「沒有定位時怎麼給起點」：
1. 完全符合 id 直接用。
2. 正規化後查別名表；不中再去掉「出口」「門」「Exit」等字首字尾比一次。
3. 對到一個地點就用它；對到群組交給呼叫端（終點取最近成員，起點要反問）。
4. 對到多個不相關地點回 AMBIGUOUS_PLACE；認得但 MVP 沒做的區域回 OUT_OF_COVERAGE；
   都不中回 PLACE_NOT_FOUND 與拼寫相近的建議。
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from .data import Venue
from .text import normalize, strip_affixes

Target = tuple[str, str]  # ("poi", id) 或 ("group", id)


@dataclass
class Resolved:
    status: str  # ok、group、ambiguous、out_of_coverage、not_found
    text: str
    poi_id: str | None = None
    group_id: str | None = None
    match: str = ""
    candidates: list[str] = field(default_factory=list)  # poi ids
    area: dict[str, str] | None = None


class Resolver:
    def __init__(self, venue: Venue) -> None:
        self.venue = venue
        self.exact: dict[str, set[Target]] = {}
        self.stripped: dict[str, set[Target]] = {}
        self.label: dict[tuple[str, Target], str] = {}

        def add(word: str, target: Target) -> None:
            n = normalize(word)
            if not n:
                return
            self.exact.setdefault(n, set()).add(target)
            self.label.setdefault((n, target), word)
            s = strip_affixes(n)
            self.stripped.setdefault(s, set()).add(target)

        for poi in venue.pois.values():
            for name in poi.name.values():
                add(name, ("poi", poi.id))
        for a in venue.aliases:
            add(a["alias"], ("poi", a["place_id"]))
        for g in venue.groups.values():
            for name in g.name.values():
                add(name, ("group", g.id))
            for words in g.aliases.values():
                for w in words:
                    add(w, ("group", g.id))

        self.gap_terms = []
        for gap in venue.out_of_coverage:
            terms = {normalize(t) for t in gap.terms} | {normalize(t) for t in gap.area.values()}
            pats = [re.compile(p) for p in gap.patterns]
            self.gap_terms.append((gap, {t for t in terms if t}, pats))

    # ---- 解析 ----

    def resolve(self, text: str) -> Resolved:
        raw = (text or "").strip()
        if raw in self.venue.pois:
            return Resolved("ok", raw, poi_id=raw, match="id")
        if raw in self.venue.groups:
            return Resolved("group", raw, group_id=raw, match="id")
        n = normalize(raw)
        if not n:
            return Resolved("not_found", raw)

        for index, how in ((self.exact, "alias"), (self.stripped, "alias_normalized")):
            key = n if index is self.exact else strip_affixes(n)
            hits = index.get(key)
            if hits:
                return self._from_hits(raw, hits, how)

        gap = self._gap(n)
        if gap:
            return Resolved("out_of_coverage", raw, area=gap.area)

        # 句子裡包含已知別名（例如「我在廁所旁邊」「M3出口附近」）：取最長的那個詞
        contained = [k for k in self.exact if self._containable(k) and k in n]
        if contained:
            longest = max(len(k) for k in contained)
            hits: set[Target] = set()
            for k in contained:
                if len(k) == longest:
                    hits |= self.exact[k]
            return self._from_hits(raw, hits, "contains")

        close = difflib.get_close_matches(n, list(self.exact), n=6, cutoff=0.6)
        suggestions: list[str] = []
        for k in close:
            for kind, tid in sorted(self.exact[k]):
                ids = [tid] if kind == "poi" else self.venue.groups[tid].members
                for pid in ids:
                    if pid not in suggestions:
                        suggestions.append(pid)
        return Resolved("not_found", raw, candidates=suggestions[:3])

    @staticmethod
    def _containable(key: str) -> bool:
        """太短的英數別名（例如 BL、HSR）容易誤中，句子比對時不用。"""
        if key.isascii():
            return len(key) >= 4
        return len(key) >= 2

    def _from_hits(self, raw: str, hits: set[Target], how: str) -> Resolved:
        pois = sorted(t[1] for t in hits if t[0] == "poi")
        groups = sorted(t[1] for t in hits if t[0] == "group")
        if len(pois) == 1 and not groups:
            return Resolved("ok", raw, poi_id=pois[0], match=how)
        if len(groups) == 1 and not pois:
            return Resolved("group", raw, group_id=groups[0], match=how)
        if len(groups) == 1 and set(pois) <= set(self.venue.groups[groups[0]].members):
            return Resolved("group", raw, group_id=groups[0], match=how)
        members: list[str] = list(pois)
        for g in groups:
            for m in self.venue.groups[g].members:
                if m not in members:
                    members.append(m)
        return Resolved("ambiguous", raw, candidates=members[:5], match=how)

    def _gap(self, n: str):
        s = strip_affixes(n)
        for gap, terms, pats in self.gap_terms:
            if n in terms or s in terms or any(t in n for t in terms if len(t) >= 2):
                return gap
            if any(p.match(s) or p.match(n) for p in pats):
                return gap
        return None

    # ---- 搜尋 ----

    def match_place(self, poi_id: str, query_norm: str) -> tuple[int, str] | None:
        """search_poi 用：回傳 (分數, 比對到的字)；不中回 None。"""
        best: tuple[int, str] | None = None
        q_strip = strip_affixes(query_norm)
        for (key, target), word in self.label.items():
            ids = [target[1]] if target[0] == "poi" else self.venue.groups[target[1]].members
            if poi_id not in ids:
                continue
            if key == query_norm:
                score = 100
            elif strip_affixes(key) == q_strip:
                score = 90
            elif key.startswith(query_norm):
                score = 80
            elif query_norm in key:
                score = 60
            elif len(key) >= 2 and key in query_norm:
                score = 40
            else:
                continue
            if target[0] == "group":
                score -= 5
            if best is None or score > best[0]:
                best = (score, word)
        return best
