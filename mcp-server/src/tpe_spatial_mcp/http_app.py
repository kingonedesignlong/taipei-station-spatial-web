"""Streamable HTTP 服務：單一 endpoint /mcp，不開 session，回 JSON 不用 SSE。

存取：每人一把金鑰，放在 Authorization: Bearer <金鑰> 標頭，或連線網址的 ?key=<金鑰>
（Claude、ChatGPT 自訂連線能不能帶固定標頭還要實測，所以兩種都收）。
"""

from __future__ import annotations

import argparse
import contextlib
import hmac
import json
import logging
from collections.abc import AsyncIterator
from urllib.parse import parse_qs

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import Settings
from .server import build_server, current_key_label


class ApiKeyAuth:
    """純 ASGI 中介層：驗證金鑰，把金鑰代號放進 contextvar。"""

    def __init__(self, app: ASGIApp, keys: dict[str, str], allow_no_auth: bool) -> None:
        self.app = app
        self.keys = keys
        self.allow_no_auth = allow_no_auth

    def _label_for(self, token: str) -> str | None:
        found = None
        for label, key in self.keys.items():
            if hmac.compare_digest(token.encode(), key.encode()):
                found = label
        return found

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = ""
        for name, value in scope.get("headers", []):
            if name == b"authorization":
                v = value.decode("latin-1")
                if v.lower().startswith("bearer "):
                    token = v[7:].strip()
        if not token:
            qs = parse_qs(scope.get("query_string", b"").decode())
            token = (qs.get("key") or [""])[0]
        label = self._label_for(token) if token else None
        if label is None and not (self.allow_no_auth and not token):
            body = json.dumps({"code": "UNAUTHORIZED", "message": "金鑰缺少或已停用",
                               "hint": "告訴使用者連線未授權"}, ensure_ascii=False).encode()
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                    (b"www-authenticate", b'Bearer realm="tpe-spatial-mcp"')]})
            await send({"type": "http.response.body", "body": body})
            return
        token_ctx = current_key_label.set(label or "anonymous")
        try:
            await self.app(scope, receive, send)
        finally:
            current_key_label.reset(token_ctx)


def create_app(settings: Settings | None = None) -> Starlette:
    settings = settings or Settings.from_env()
    if not settings.api_keys and not settings.allow_no_auth:
        raise SystemExit("沒有設定金鑰：請設定 TPE_MCP_KEYS（例如 'hathaway:長隨機字串'），"
                         "或本機開發時用 --dev / TPE_MCP_ALLOW_NO_AUTH=1")
    server = build_server(settings)
    manager = StreamableHTTPSessionManager(app=server, json_response=True, stateless=True)

    async def handle_mcp(scope: Scope, receive: Receive, send: Send) -> None:
        await manager.handle_request(scope, receive, send)

    async def healthz(_: Request) -> JSONResponse:
        svc = server.spatial_service  # type: ignore[attr-defined]
        return JSONResponse({"ok": True, "venues": {vid: v.data_version for vid, v in svc.venues.items()}})

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with manager.run():
            yield

    app = Starlette(
        routes=[
            Route("/healthz", healthz),
            Mount("/mcp", app=ApiKeyAuth(handle_mcp, settings.api_keys, settings.allow_no_auth)),
        ],
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.mcp_server = server
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="台北車站空間導航 MCP Server（內部原型）")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--dev", action="store_true", help="本機開發：沒帶金鑰也可以呼叫")
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.dev:
        settings.allow_no_auth = True
    host = args.host or settings.host
    port = args.port or settings.port
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    import uvicorn

    uvicorn.run(create_app(settings), host=host, port=port)


if __name__ == "__main__":
    main()
