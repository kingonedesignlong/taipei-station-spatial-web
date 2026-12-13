"""規格「錯誤處理」一節的 9 種錯誤碼。"""

from __future__ import annotations

from typing import Any

ERROR_CODES = (
    "PLACE_NOT_FOUND",
    "AMBIGUOUS_PLACE",
    "OUT_OF_COVERAGE",
    "NO_ROUTE",
    "INVALID_ARGUMENT",
    "VENUE_NOT_FOUND",
    "RATE_LIMITED",
    "UNAUTHORIZED",
    "INTERNAL",
)


class ToolFailure(Exception):
    """tool 呼叫失敗。轉成 MCP 的 isError 結果，內容固定為 code、message、hint，可附其他欄位。"""

    def __init__(self, code: str, message: str, hint: str = "", **extra: Any) -> None:
        assert code in ERROR_CODES, code
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.hint = hint
        self.extra = extra

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message, "hint": self.hint}
        out.update(self.extra)
        return out
