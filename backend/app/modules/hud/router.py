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
from app.modules.hud.semester_workload import SemesterWorkload, build_semester_workload
from app.modules.hud.service import build_hud_snapshot, build_hud_statistics, resolve_optional_user
from app.modules.hud.student_board import (
    BoardRefresh,
    DormLocationsResponse,
    StudentBoardResponse,
    TimetableWeekMode,
    build_student_board,
    fetch_dorm_locations,
    wait_for_board_update,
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
    request: Request,
    settings: Settings = Depends(get_settings),
    stats_range: HudStatsRange = Query(default="semester", alias="range"),
    db: Session = Depends(get_db),
) -> HudStatisticsResponse:
    profile = resolve_optional_user(request, db, settings)
    return build_hud_statistics(db, stats_range=stats_range, profile=profile)


@router.get("/api/v1/hud/semester-workload", response_model=SemesterWorkload)
def get_semester_workload(
    request: Request,
    demo: bool = False,
    refresh: bool = False,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SemesterWorkload:
    """Group this student's published deadlines, exams and class periods by academic week."""
    return build_semester_workload(request, db, settings, demo=demo, refresh=refresh)


@router.get("/api/v1/hud/updates")
def hud_updates(since: int = Query(default=0, ge=0)) -> dict[str, int]:
    return {"version": wait_for_board_update(since)}


@router.get("/api/v1/hud/student-board", response_model=StudentBoardResponse)
def get_hud_student_board(
    request: Request,
    week: TimetableWeekMode = Query(default="this"),
    demo: bool = Query(default=False),
    refresh: BoardRefresh | None = Query(default=None),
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
        refresh=refresh,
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
