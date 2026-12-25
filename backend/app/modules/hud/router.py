"""DES-13 Tongji HUD FastAPI endpoints (live snapshot, statistics, student edge board)."""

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
from app.modules.hud.student_board import (
    DormLocationsResponse,
    StudentBoardResponse,
    TimetableWeekMode,
    build_student_board,
    fetch_dorm_locations,
)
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


@router.get("/api/v1/hud/student-board", response_model=StudentBoardResponse)
def get_hud_student_board(
    request: Request,
    week: TimetableWeekMode = Query(default="this"),
    demo: bool = Query(default=False),
    dorm_campus: str | None = Query(default=None, max_length=48),
    dorm_building: str | None = Query(default=None, max_length=48),
    dorm_floor: str | None = Query(default=None, max_length=48),
    dorm_room: str | None = Query(default=None, max_length=48),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StudentBoardResponse:
    """Return non-blocking Tongji student board (timetable, Canvas, card, dorm, YourTJ)."""
    return build_student_board(
        request,
        db,
        settings,
        week=week,
        demo=demo,
        dorm_campus=dorm_campus,
        dorm_building=dorm_building,
        dorm_floor=dorm_floor,
        dorm_room=dorm_room,
    )


@router.get("/api/v1/hud/dorm-locations", response_model=DormLocationsResponse)
def get_hud_dorm_locations(
    campus: str | None = Query(default=None, max_length=48),
    building: str | None = Query(default=None, max_length=48),
    floor: str | None = Query(default=None, max_length=48),
) -> DormLocationsResponse:
    """Return Tongji dorm campus/building/floor/room options with offline campus fallback."""
    return fetch_dorm_locations(campus=campus, building=building, floor=floor)
