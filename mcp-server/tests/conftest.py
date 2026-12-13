from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tpe_spatial_mcp.config import DEFAULT_DATA_DIR, Settings
from tpe_spatial_mcp.service import SpatialService

SAMPLE_VENUE_DIR = DEFAULT_DATA_DIR / "taipei-main-station"


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(allow_no_auth=True)


@pytest.fixture(scope="session")
def service(settings: Settings) -> SpatialService:
    return SpatialService(settings)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    """複製一份示意資料，讓測試可以改壞它。回傳 data 目錄（底下一個場域）。"""
    dst = tmp_path / "data" / "taipei-main-station"
    shutil.copytree(SAMPLE_VENUE_DIR, dst)
    return tmp_path / "data"


def edit_geojson(path: Path, fn) -> None:
    obj = json.loads(path.read_text(encoding="utf-8"))
    fn(obj)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
