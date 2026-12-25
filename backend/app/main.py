"""FastAPI application factory for the Campus RAG Assistant modular monolith."""

from __future__ import annotations

from typing import Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.modules.auth.router import router as auth_router
from app.modules.auth.tongji_iam import router as tongji_iam_router
from app.modules.campus_adapter import (
    route_and_execute_tongji_tools,
)
from app.modules.campus_adapter import (
    router as campus_adapter_router,
)
from app.modules.events import router as events_router
from app.modules.knowledge.ingest import router as ingest_router
from app.modules.knowledge.publish import router as publish_router
from app.modules.public_portal.router import router as public_portal_router
from app.modules.qa.feedback_support import router as feedback_support_router
from app.modules.qa.orchestrator.router import router as conversations_router
from app.modules.qa.orchestrator.turns import (
    router as turns_router,
)
from app.modules.qa.orchestrator.turns import (
    set_campus_tool_runner,
)
from app.persistence.database import get_db


class HealthStatusResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app_version: str
    database: Literal["ok", "degraded"]


def create_app(*, enable_campus_tools: bool = True) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="同济校园学习生活信息问答系统 API",
        version=settings.app_version,
        openapi_url="/api/v1/openapi.json",
    )
    register_error_handlers(app)

    if enable_campus_tools:
        set_campus_tool_runner(route_and_execute_tongji_tools)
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
    app.include_router(events_router)
    app.include_router(ingest_router)
    app.include_router(publish_router)
    app.include_router(conversations_router)
    app.include_router(turns_router)
    app.include_router(feedback_support_router)
    return app


app = create_app()
