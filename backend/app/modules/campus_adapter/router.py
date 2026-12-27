"""DES-12 Campus Adapter HTTP endpoints exposing read-only Tongji services."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.modules.auth.guard import AuthenticatedActor, require_authenticated_actor
from app.modules.campus_adapter.community_stats import fetch_community_stats
from app.modules.campus_adapter.community_trends import fetch_community_trends
from app.modules.campus_adapter.schemas import CalendarDayItem, CampusServiceEnvelope
from app.modules.campus_adapter.service import (
    get_academics,
    get_assignments,
    get_campus_connections,
    get_campus_overview,
    get_card_balance,
    get_jw_exams,
    get_jw_notice_detail,
    get_jw_notices,
    get_jw_scheme_detail,
    get_jw_schemes,
    get_library_seats_and_loans,
    get_public_calendar,
    get_timetable,
    get_today_schedule,
    list_latest_campus_notices,
    search_campus_notices,
    search_library_books,
    search_service_guides,
    search_yourtj_courses,
    search_yourtj_wiki,
)
from app.modules.campus_adapter.term_milestones import TermMilestones, current_term_milestones

router = APIRouter(tags=["DES-12 Campus Adapter"])


@router.get("/api/v1/public/calendar", response_model=list[CalendarDayItem])
def public_get_school_calendar(
    from_date: dt.date = Query(...),
    end_date: dt.date = Query(...),
) -> list[CalendarDayItem]:
    """Query official school calendar day types and teaching weeks with offline fallback."""
    return get_public_calendar(from_date=from_date, end_date=end_date)


@router.get("/api/v1/public/term-milestones", response_model=TermMilestones)
def public_term_milestones() -> TermMilestones:
    """Teaching and exam weeks for the current Shanghai date."""
    return current_term_milestones()


@router.get("/api/v1/public/community-topics", response_model=CampusServiceEnvelope)
def public_community_topics(refresh: bool = False) -> CampusServiceEnvelope:
    """A bounded sample of new public YourTJ topics, without authors or post bodies."""
    return fetch_community_stats(refresh=refresh)


@router.get("/api/v1/public/community-trends", response_model=CampusServiceEnvelope)
def public_community_trends(refresh: bool = False) -> CampusServiceEnvelope:
    """Compare weekly and monthly themes by public thread creation dates."""
    return fetch_community_trends(refresh=refresh)


@router.get("/api/v1/campus-services/overview", response_model=CampusServiceEnvelope)
def campus_services_overview() -> CampusServiceEnvelope:
    """Fast browserless campus overview for the cockpit landing strip."""
    return get_campus_overview()


@router.get("/api/v1/campus-services/connections", response_model=CampusServiceEnvelope)
def campus_services_connections(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Check current authenticated user's jw and canvas tongji-cli connection states."""
    return get_campus_connections()


@router.get("/api/v1/campus-services/today", response_model=CampusServiceEnvelope)
def campus_services_today(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch today's personal courses and due assignments via read-only tongji-cli."""
    return get_today_schedule()


@router.get("/api/v1/campus-services/timetable", response_model=CampusServiceEnvelope)
def campus_services_timetable(
    week: Literal["this", "next"] = Query(default="this"),
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch personal weekly timetable for this or next week."""
    return get_timetable(week=week)


@router.get("/api/v1/campus-services/academics", response_model=CampusServiceEnvelope)
def campus_services_academics(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch personal grades and credit completion summary."""
    return get_academics()


@router.get("/api/v1/campus-services/jw/notices", response_model=CampusServiceEnvelope)
def campus_services_jw_notices(
    search: str | None = Query(default=None, max_length=100),
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch personal 1系统教务工作台 notices."""
    return get_jw_notices(search=search)


@router.get("/api/v1/campus-services/jw/notices/{notice_id}", response_model=CampusServiceEnvelope)
def campus_services_jw_notice_detail(
    notice_id: str,
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch detailed content and attachments of a single 1系统教务 notice."""
    return get_jw_notice_detail(notice_id=notice_id)


@router.get("/api/v1/campus-services/jw/schemes", response_model=CampusServiceEnvelope)
def campus_services_jw_schemes(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch personal 培养方案 directory from 1系统教务."""
    return get_jw_schemes()


@router.get("/api/v1/campus-services/jw/schemes/{scheme_id}", response_model=CampusServiceEnvelope)
def campus_services_jw_scheme_detail(
    scheme_id: str,
    chapter: str | None = Query(default=None, max_length=120),
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch chapters, credit requirements, and curriculum tables of one 培养方案."""
    return get_jw_scheme_detail(scheme_id=scheme_id, chapter=chapter)


@router.get("/api/v1/campus-services/jw/exams", response_model=CampusServiceEnvelope)
def campus_services_jw_exams(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch personal exam schedule from 1系统教务."""
    return get_jw_exams()


@router.get("/api/v1/campus-services/assignments", response_model=CampusServiceEnvelope)
def campus_services_assignments(
    scope: Literal["upcoming", "overdue"] = Query(default="upcoming"),
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch upcoming 7-day or overdue Canvas assignments."""
    return get_assignments(scope=scope)


@router.get("/api/v1/campus-services/library/seats", response_model=CampusServiceEnvelope)
def campus_services_library_seats(
    seats_only: bool = Query(default=False),
    cached_only: bool = Query(default=False),
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch today's library seat availability and optionally current personal book loans."""
    return get_library_seats_and_loans(seats_only=seats_only, cached_only=cached_only)


@router.get("/api/v1/campus-services/library/books", response_model=CampusServiceEnvelope)
def campus_services_library_books(
    keyword: str = Query(..., min_length=1, max_length=100),
) -> CampusServiceEnvelope:
    """Search the public Tongji Library catalog without browser login."""
    return search_library_books(keyword=keyword)


@router.get("/api/v1/campus-services/card", response_model=CampusServiceEnvelope)
def campus_services_card(
    _actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> CampusServiceEnvelope:
    """Fetch personal campus card balance."""
    return get_card_balance()


@router.get("/api/v1/campus-services/notices", response_model=CampusServiceEnvelope)
def campus_services_notices(
    keyword: str = Query(..., min_length=1, max_length=100),
    page: int = Query(default=1, ge=1),
    source: str = Query(default="all", max_length=32),
) -> CampusServiceEnvelope:
    """Search one archive page for each selected campus department."""
    return search_campus_notices(keyword=keyword, page=page, source=source)


@router.get("/api/v1/campus-services/notices/latest", response_model=CampusServiceEnvelope)
def campus_services_notices_latest(
    source: str = Query(default="all", max_length=32),
    page: int = Query(default=1, ge=1),
) -> CampusServiceEnvelope:
    """List one archive page for each selected campus department."""
    return list_latest_campus_notices(source=source, page=page)


@router.get("/api/v1/campus-services/service-guides", response_model=CampusServiceEnvelope)
def campus_services_service_guides(
    keyword: str = Query(..., min_length=1, max_length=100),
) -> CampusServiceEnvelope:
    """Search official Tongji one-stop service guides."""
    return search_service_guides(keyword=keyword)


@router.get("/api/v1/campus-services/yourtj/courses", response_model=CampusServiceEnvelope)
def campus_services_yourtj_courses(
    keyword: str = Query(..., min_length=1, max_length=100),
) -> CampusServiceEnvelope:
    """Search student-community course ratings on YourTJ (non-official reference)."""
    return search_yourtj_courses(keyword=keyword)


@router.get("/api/v1/campus-services/yourtj/wiki", response_model=CampusServiceEnvelope)
def campus_services_yourtj_wiki(
    keyword: str = Query(..., min_length=1, max_length=100),
) -> CampusServiceEnvelope:
    """Search student-community campus Wiki pages on YourTJ (non-official reference)."""
    return search_yourtj_wiki(keyword=keyword)
