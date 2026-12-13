"""每把金鑰每分鐘的用量限制（原型用記憶體；之後多台主機時換 Redis）。"""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, per_minute: int, clock=time.monotonic) -> None:
        self.per_minute = per_minute
        self.clock = clock
        self._events: dict[str, deque[tuple[float, int]]] = {}
        self._lock = threading.Lock()

    def take(self, key: str, cost: int = 1) -> float | None:
        """扣額度；成功回 None，超過回需要等幾秒。"""
        now = self.clock()
        with self._lock:
            q = self._events.setdefault(key, deque())
            while q and now - q[0][0] >= 60:
                q.popleft()
            used = sum(c for _, c in q)
            if used + cost > self.per_minute:
                if not q:
                    return 60.0
                # 等到最舊的紀錄過期、額度夠為止
                freed = 0
                for ts, c in q:
                    freed += c
                    if used - freed + cost <= self.per_minute:
                        return max(1.0, math.ceil(60 - (now - ts)))
                return 60.0
            q.append((now, cost))
            return None
