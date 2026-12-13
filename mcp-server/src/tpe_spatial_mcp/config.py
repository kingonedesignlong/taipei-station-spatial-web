"""設定。數值大多是規格文件標為「假設」的值，現場實測後再校正。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PACKAGE_ROOT / "data" / "sample"
DEFAULT_VENUE_ID = "taipei-main-station"

# 網頁網域還沒定，先用 .invalid 保留網域，避免連到別人的網站。
DEFAULT_WEB_BASE_URL = "https://tpe-map.invalid"


@dataclass(frozen=True)
class WalkModel:
    """步行與垂直移動的時間假設（規格「plan_route」一節）。"""

    walk_speed_mps: float = 1.2  # 假設：一般步行
    accessible_speed_mps: float = 0.8  # 假設：無障礙（輪椅、嬰兒車）
    escalator_s_per_floor: float = 30.0  # 假設：每段電扶梯 30 秒
    escalator_m_per_floor: float = 12.0  # 示意：電扶梯水平長度
    stairs_m_per_floor: float = 12.0  # 示意：樓梯水平長度
    stairs_speed_factor: float = 0.6  # 假設：走樓梯是平地速度的 0.6 倍
    elevator_wait_s: float = 90.0  # 假設：每次電梯等候 90 秒
    elevator_s_per_floor: float = 10.0  # 假設：電梯每層行駛 10 秒


@dataclass(frozen=True)
class RateLimit:
    per_minute: int = 60  # 假設：每把金鑰每分鐘 60 單位
    heavy_cost: int = 3  # 假設：plan_route 與帶 then_to 的 find_nearby 各算 3


@dataclass
class Settings:
    data_dir: Path = DEFAULT_DATA_DIR
    web_base_url: str = DEFAULT_WEB_BASE_URL
    # 金鑰：代號 -> 金鑰字串。空的話除非 allow_no_auth，否則不啟動。
    api_keys: dict[str, str] = field(default_factory=dict)
    allow_no_auth: bool = False
    walk: WalkModel = field(default_factory=WalkModel)
    rate_limit: RateLimit = field(default_factory=RateLimit)
    host: str = "127.0.0.1"
    port: int = 8765

    @classmethod
    def from_env(cls) -> "Settings":
        keys: dict[str, str] = {}
        raw = os.environ.get("TPE_MCP_KEYS", "").strip()
        for i, item in enumerate(filter(None, (p.strip() for p in raw.split(","))), 1):
            label, sep, key = item.partition(":")
            if not sep:
                label, key = f"key{i}", item
            keys[label.strip()] = key.strip()
        rl = RateLimit(per_minute=int(os.environ.get("TPE_MCP_RATE_PER_MIN", RateLimit.per_minute)))
        return cls(
            data_dir=Path(os.environ.get("TPE_MCP_DATA_DIR", DEFAULT_DATA_DIR)),
            web_base_url=os.environ.get("TPE_WEB_BASE_URL", DEFAULT_WEB_BASE_URL).rstrip("/"),
            api_keys=keys,
            allow_no_auth=os.environ.get("TPE_MCP_ALLOW_NO_AUTH", "") == "1",
            rate_limit=rl,
            host=os.environ.get("TPE_MCP_HOST", "127.0.0.1"),
            port=int(os.environ.get("TPE_MCP_PORT", "8765")),
        )
