"""Ứng dụng loopback; tác vụ ghi/bảo trì qua hàng đợi đã xác nhận."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .database import Database
from .routes import ai, auth, jobs, management, pages, reads, restore
from .security import AuthService
from .services.ai_diagnostics import emit
from .services.ai_provider import GeminiProvider
from .services.cli_adapter import CliAdapter
from .settings import Settings, load_settings

ASSETS = Path(__file__).parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app):
        db = Database(settings)
        try:
            db.require_initialized()
            app.state.database = db
            app.state.auth = AuthService(db, settings)
            app.state.adapter = CliAdapter(settings)
            app.state.restore_enqueue_lock = asyncio.Lock()
            emit("server_started")
            yield
        finally:
            emit("server_stopped")
            db.close()

    app = FastAPI(
        title="Restic Backup Console",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.ai_provider = GeminiProvider()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlsplit(settings.origin).hostname])

    @app.middleware("http")
    async def boundaries(request: Request, call_next):
        # Bound actual input as well as Content-Length, including chunked input.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            try:
                if int(request.headers.get("content-length", "0")) > 16384:
                    return JSONResponse({"detail": "Yêu cầu quá lớn."}, status_code=413)
            except ValueError:
                return JSONResponse({"detail": "Content-Length không hợp lệ."}, status_code=400)
            content = bytearray()
            async for chunk in request.stream():
                if len(content) + len(chunk) > 16384:
                    return JSONResponse({"detail": "Yêu cầu quá lớn."}, status_code=413)
                content.extend(chunk)
            request._body = bytes(content)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "font-src 'self'; img-src 'self'; connect-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _exception):
        # Default FastAPI details can echo the rejected password or input value.
        return JSONResponse({"detail": "Dữ liệu hoặc tham số không hợp lệ."}, status_code=422)

    @app.exception_handler(Exception)
    async def server_error(_request, _exception):
        return JSONResponse({"detail": "Lỗi nội bộ; không trả chi tiết nhạy cảm."}, status_code=500)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/login.js", include_in_schema=False)
    def login_script():
        return FileResponse(ASSETS / "login.js", media_type="application/javascript")

    app.include_router(auth.router)
    app.include_router(reads.router)
    app.include_router(management.router)
    app.include_router(restore.router)
    app.include_router(ai.router)
    app.include_router(jobs.router)
    app.include_router(pages.router)
    app.mount("/static", StaticFiles(directory=ASSETS), name="static")
    return app
