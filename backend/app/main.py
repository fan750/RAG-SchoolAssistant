"""FastAPI application factory for the Campus RAG Assistant modular monolith."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.types import Receive, Scope, Send

from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.spa_static import mount_spa_static
from app.modules.auth.router import router as auth_router
from app.modules.auth.tongji_iam import router as tongji_iam_router
from app.modules.campus_adapter import (
    route_and_execute_tongji_tools,
)
from app.modules.campus_adapter import (
    router as campus_adapter_router,
)
from app.modules.campus_adapter.deep_queries import route_deep_tongji_tools
from app.modules.campus_adapter.deep_router import router as campus_deep_router
from app.modules.campus_adapter.delivery import router as delivery_router
from app.modules.campus_adapter.prefetch import (
    start_background_warmup,
    stop_background_warmup,
)
from app.modules.campus_adapter.tools import MAX_TOOLS_PER_QUESTION
from app.modules.events import router as events_router
from app.modules.events.navigation_and_subs import router as events_v2_router
from app.modules.hud.router import router as hud_router
from app.modules.knowledge.ingest import router as ingest_router
from app.modules.knowledge.publish import router as publish_router
from app.modules.ops.router import router as ops_router
from app.modules.public_portal.router import router as public_portal_router
from app.modules.qa.community_digest import router as community_digest_router
from app.modules.qa.feedback_support import router as feedback_support_router
from app.modules.qa.file_checks import router as file_checks_router
from app.modules.qa.insights import router as insights_router
from app.modules.qa.orchestrator.router import router as conversations_router
from app.modules.qa.orchestrator.turns import (
    router as turns_router,
)
from app.modules.qa.orchestrator.turns import (
    set_campus_tool_runner,
)
from app.modules.qa.schedule import router as schedule_router
from app.persistence.database import get_db

_TOOL_ALIAS_GROUP: dict[str, str] = {
    "bus_shuttle": "shuttle",
    "bus_next": "shuttle",
    "life_shuttle": "shuttle",
    "yourtj_courses": "courses_explore",
    "courses_explore": "courses_explore",
    "week_digest": "week_schedule",
    "jw_timetable": "week_schedule",
}


def _combined_tongji_tool_runner(
    question: str,
    include_personal: bool = False,
) -> list[Any]:
    """Run core and deep read-only tongji-cli tool routers, deduplicated and capped."""
    combined: list[Any] = []
    seen_groups: set[str] = set()
    for runner_fn in (route_and_execute_tongji_tools, route_deep_tongji_tools):
        for trace in runner_fn(question, include_personal):
            name = str(getattr(trace, "tool_name", "") or "")
            group = _TOOL_ALIAS_GROUP.get(name, name)
            if group and group in seen_groups:
                continue
            if group:
                seen_groups.add(group)
            combined.append(trace)
            if len(combined) >= MAX_TOOLS_PER_QUESTION:
                return combined
    return combined


class _NonStreamingGZipMiddleware(GZipMiddleware):
    """Compress JSON/static payloads >= 512 B while keeping SSE `/turns` unbuffered."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and str(scope.get("path", "")).endswith("/turns"):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


class HealthStatusResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app_version: str
    database: Literal["ok", "degraded"]


def create_app(*, enable_campus_tools: bool = True) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if enable_campus_tools:
            start_background_warmup()
        try:
            yield
        finally:
            if enable_campus_tools:
                stop_background_warmup()

    app = FastAPI(
        title="同济校园学习生活信息问答系统 API",
        version=settings.app_version,
        openapi_url="/api/v1/openapi.json",
        lifespan=_lifespan,
    )
    register_error_handlers(app)
    app.add_middleware(_NonStreamingGZipMiddleware, minimum_size=512)

    if enable_campus_tools:
        set_campus_tool_runner(_combined_tongji_tool_runner)
    else:
        set_campus_tool_runner(None)

    @app.get("/api/v1/health", response_model=HealthStatusResponse, tags=["DES-10 Persistence"])
    def system_health_check(
        db: Session = Depends(get_db),
        cfg: Settings = Depends(get_settings),
    ) -> HealthStatusResponse:
        db.execute(text("SELECT 1"))
        return HealthStatusResponse(
            status="ok",
            app_version=cfg.app_version,
            database="ok",
        )

    app.include_router(auth_router)
    app.include_router(tongji_iam_router)
    app.include_router(public_portal_router)
    app.include_router(campus_adapter_router)
    app.include_router(campus_deep_router)
    app.include_router(events_router)
    app.include_router(events_v2_router)
    app.include_router(ingest_router)
    app.include_router(publish_router)
    app.include_router(conversations_router)
    app.include_router(turns_router)
    app.include_router(feedback_support_router)
    app.include_router(ops_router)
    app.include_router(hud_router)
    app.include_router(insights_router)
    app.include_router(delivery_router)
    app.include_router(schedule_router)
    app.include_router(community_digest_router)
    app.include_router(file_checks_router)
    mount_spa_static(app)
    return app


app = create_app()
