"""DES-13 Tongji HUD FastAPI endpoints (live snapshot & semester statistics)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.hud.schemas import (
    HudSnapshotResponse,
    HudStatisticsResponse,
    HudStatsRange,
)
from app.modules.hud.service import build_hud_snapshot, build_hud_statistics
from app.persistence.database import get_db

router = APIRouter(tags=["DES-13 Tongji HUD"])


@router.get("/api/v1/hud/snapshot", response_model=HudSnapshotResponse)
def get_hud_snapshot(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HudSnapshotResponse:
    """Return non-blocking Tongji HUD snapshot for both visitors and signed-in users."""
    return build_hud_snapshot(request, db, settings)


@router.get("/api/v1/hud/statistics", response_model=HudStatisticsResponse)
def get_hud_statistics(
    stats_range: HudStatsRange = Query(default="semester", alias="range"),
    db: Session = Depends(get_db),
) -> HudStatisticsResponse:
    """Return Tongji semester rhythm heatmap, KPIs, 3-mode RAG eval, and source shares."""
    return build_hud_statistics(db, stats_range=stats_range)
