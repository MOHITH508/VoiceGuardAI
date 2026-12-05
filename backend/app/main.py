"""VoiceGuard AI FastAPI application entrypoint."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from backend.app.api.routes import api_router, root_router
from backend.app.core.config import get_settings
from backend.app.core.logging import configure_logging, get_logger, set_trace_id
from backend.app.database.init_db import init_db
from backend.app.database.session import get_session_factory
from backend.app.services.policy_service import ensure_default_policies

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize logging, schema (when needed), and default policies on startup."""
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db()
    factory = get_session_factory()
    with factory() as db:
        inserted = ensure_default_policies(db, settings.active_policy_version)
        logger.info(
            "VoiceGuard AI started",
            extra={
                "extra_fields": {
                    "environment": settings.environment,
                    "policy_version": settings.active_policy_version,
                    "seeded_policies": inserted,
                }
            },
        )
    yield


def create_app() -> FastAPI:
    """Application factory for VoiceGuard AI."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="AI Voice Agent Safety Auditing & Invariant Verification Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def trace_and_size_guard_middleware(request: Request, call_next):
        incoming_trace = request.headers.get("X-Trace-ID") or f"trc_{uuid.uuid4().hex[:16]}"
        set_trace_id(incoming_trace)

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > settings.max_payload_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={
                            "detail": f"Payload size {content_length} exceeds limit of {settings.max_payload_bytes} bytes."
                        },
                    )
            except ValueError:
                pass

        body = await request.body()
        if len(body) > settings.max_payload_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "detail": f"Payload size {len(body)} exceeds limit of {settings.max_payload_bytes} bytes."
                },
            )

        response: Response = await call_next(request)
        response.headers["X-Trace-ID"] = incoming_trace
        return response

    @app.get("/metrics", tags=["Monitoring"], include_in_schema=True)
    def prometheus_metrics() -> Response:
        """Expose Prometheus metrics in OpenMetrics/text exposition format."""
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app.include_router(root_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
