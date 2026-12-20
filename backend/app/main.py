"""PawShield FastAPI application factory and Lambda/Mangum entrypoint."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.auth import router as auth_router
from app.api.routes.health import router as health_router
from app.api.routes.reports import router as reports_router
from app.api.routes.volunteers import router as volunteers_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.LOG_LEVEL)

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        version="0.1.0",
        description="PawShield backend API (Phase 1 foundation).",
        docs_url="/docs" if resolved_settings.APP_ENV != "prod" else None,
        redoc_url="/redoc" if resolved_settings.APP_ENV != "prod" else None,
    )

    # Allow dependency overrides/tests to read the exact settings passed to create_app.
    app.dependency_overrides[get_settings] = lambda: resolved_settings

    # Explicit CORS origins only (no wildcard shortcut in dev/prod).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ALLOW_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            response.headers["X-Request-ID"] = req_id
            logger.info(
                "HTTP request completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(app)

    # Register root probes and versioned API routers.
    app.include_router(health_router)
    app.include_router(health_router, prefix=resolved_settings.API_PREFIX)
    app.include_router(auth_router, prefix=resolved_settings.API_PREFIX)
    app.include_router(reports_router, prefix=resolved_settings.API_PREFIX)
    app.include_router(volunteers_router, prefix=resolved_settings.API_PREFIX)

    return app


app = create_app()

# AWS Lambda handler via Mangum (optional dependency locally; required in Lambda bundle).
try:
    from mangum import Mangum

    handler = Mangum(app)
except ImportError:  # pragma: no cover
    handler = None
