"""DES-12 Tongji Deep Campus Services HTTP router (Wave 2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.modules.auth.guard import AuthenticatedActor, require_authenticated_actor
from app.modules.campus_adapter.deep_queries import (
    build_week_digest,
    explore_courses,
    fetch_course_reviews,
    fetch_course_sections,
    fetch_room_status,
    fetch_rooms_info,
    fetch_shuttle_info,
    fetch_sports_info,
)
from app.modules.campus_adapter.runner import get_runner
from app.modules.campus_adapter.schemas import CampusServiceEnvelope

router = APIRouter(tags=["DES-12 Tongji Deep Campus Services"])


@router.get("/api/v1/campus-services/week-digest", response_model=CampusServiceEnvelope)
def campus_services_week_digest(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Compute a 7-day Mon-Sun timetable, deadline urgency, and cross-campus digest."""
    return build_week_digest(get_runner())


@router.get("/api/v1/campus-services/courses/explore", response_model=CampusServiceEnvelope)
def campus_services_courses_explore(
    q: str = Query(..., min_length=1, max_length=100),
    semester: str | None = Query(default=None, max_length=40),
    sections: bool = Query(default=False),
) -> CampusServiceEnvelope:
    """Explore community course ratings and PK undergraduate timetable sections."""
    if sections:
        return fetch_course_sections(get_runner(), q, semester)
    return explore_courses(get_runner(), query=q, semester=semester)


@router.get(
    "/api/v1/campus-services/courses/{course_id}/reviews", response_model=CampusServiceEnvelope
)
def campus_services_course_reviews(course_id: int) -> CampusServiceEnvelope:
    return fetch_course_reviews(get_runner(), course_id)


@router.get("/api/v1/campus-services/life/shuttle", response_model=CampusServiceEnvelope)
def campus_services_life_shuttle() -> CampusServiceEnvelope:
    """Fetch metro shuttle schedules and bounded 6s inter-campus next bus departures."""
    return fetch_shuttle_info(get_runner())


@router.get("/api/v1/campus-services/life/rooms", response_model=CampusServiceEnvelope)
def campus_services_life_rooms(
    q: str = Query(default="", max_length=100),
    building: str | None = Query(default=None, max_length=60),
    room: str | None = Query(default=None, min_length=1, max_length=100),
) -> CampusServiceEnvelope:
    """Search the directory or verify the status of one selected classroom."""
    if room is not None:
        return fetch_room_status(get_runner(), room)
    return fetch_rooms_info(get_runner(), query=q, building=building)


@router.get("/api/v1/campus-services/life/sports", response_model=CampusServiceEnvelope)
def campus_services_life_sports() -> CampusServiceEnvelope:
    """Fetch official sports venue opening hours for the current semester."""
    return fetch_sports_info(get_runner())
