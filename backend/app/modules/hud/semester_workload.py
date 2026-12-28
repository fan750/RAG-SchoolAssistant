"""Weekly course occupancy and dated assessments for the current semester."""

import datetime as dt
from collections import defaultdict
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.campus_adapter.runner import get_runner, read_cached_site_statuses
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.campus_adapter.term_milestones import current_term_milestones
from app.modules.hud.semester_sources import (
    Assignment,
    Exam,
    Lesson,
    SemesterSources,
    SourceStatus,
    read_semester_sources,
)
from app.modules.hud.service import resolve_optional_user
from app.modules.hud.student_board import (
    _DEMO_COURSE_BLUEPRINT,
    _DEMO_TODO_BLUEPRINT,
    _derive_semester_meta,
    student_board_access,
)
from app.persistence.database import release_read_session_if_clean


class WorkloadEvent(BaseModel):
    kind: Literal["assignment", "exam"]
    title: str
    course: str | None = None
    date: dt.date


class CourseLoad(BaseModel):
    title: str
    sections: int


class WeekWorkload(BaseModel):
    week: int
    start_date: dt.date
    end_date: dt.date
    sections: int | None
    assignments: int | None
    exams: int | None
    courses: list[CourseLoad]
    events: list[WorkloadEvent]


class SemesterWorkload(BaseModel):
    status: SourceStatus
    semester: str | None = None
    is_demo_data: bool = False
    undated_exam_courses: int = 0
    fetched_at: str = Field(default_factory=utc_iso_now)
    sources: dict[str, SourceStatus]
    weeks: list[WeekWorkload] = Field(default_factory=list)


def build_semester_workload(
    request: Request,
    db: Session,
    settings: Settings,
    *,
    demo: bool = False,
    refresh: bool = False,
) -> SemesterWorkload:
    if demo:
        return _demo_workload(dt.datetime.now(SHANGHAI_TZ).date())

    runner = get_runner()
    user = resolve_optional_user(request, db, settings)
    release_read_session_if_clean(db)
    installed = runner.is_installed()
    sites, _, _ = read_cached_site_statuses(installed)
    connected, use_demo = student_board_access(
        runner, user, sites, cli_installed=installed, demo=demo
    )
    if use_demo:
        return _demo_workload(dt.datetime.now(SHANGHAI_TZ).date())
    if not connected:
        return _empty_workload("login_required")

    term = current_term_milestones(runner=runner)
    if not term.start_date or not term.end_date:
        return _empty_workload("unavailable")
    data = read_semester_sources(term, runner=runner, refresh=refresh)
    return SemesterWorkload(
        status=_summary_status(data),
        semester=term.semester,
        fetched_at=data.fetched_at or utc_iso_now(),
        sources=data.statuses,
        undated_exam_courses=data.undated_exam_courses,
        weeks=_aggregate_weeks(term.start_date, term.end_date, data),
    )


def _empty_workload(status: Literal["login_required", "unavailable"]) -> SemesterWorkload:
    return SemesterWorkload(
        status=status,
        sources={"jw": status, "canvas": status, "exams": status},
    )


def _summary_status(data: SemesterSources) -> SourceStatus:
    states = set(data.statuses.values())
    if states == {"ok"}:
        return "ok"
    if "ok" in states or "partial" in states or data.classes or data.assignments or data.exams:
        return "partial"
    if "syncing" in states:
        return "syncing"
    return "login_required" if "login_required" in states else "unavailable"


def _known_count(count: int, status: SourceStatus) -> int | None:
    # Only complete data can establish a week with no classes, deadlines or exams.
    return count if count or status == "ok" else None


def _aggregate_weeks(first: dt.date, last: dt.date, data: SemesterSources) -> list[WeekWorkload]:
    monday = first - dt.timedelta(days=first.weekday())
    week_count = (last - monday).days // 7 + 1
    events: list[list[WorkloadEvent]] = [[] for _ in range(week_count)]
    occupied: list[dict[str, set[tuple[dt.date, int]]]] = [
        defaultdict(set) for _ in range(week_count)
    ]
    for lesson in data.classes or ():
        slots = occupied[(lesson.day - monday).days // 7][lesson.title]
        slots.update((lesson.day, i) for i in range(lesson.start_section, lesson.end_section + 1))
    for task in data.assignments or ():
        day = task.due.date()
        events[(day - monday).days // 7].append(
            WorkloadEvent(kind="assignment", title=task.title, course=task.course or None, date=day)
        )
    for exam in data.exams or ():
        events[(exam.day - monday).days // 7].append(
            WorkloadEvent(kind="exam", title=exam.title, date=exam.day)
        )

    result = []
    for index, items in enumerate(events):
        start = monday + dt.timedelta(weeks=index)
        classes = occupied[index]
        assignments = sum(event.kind == "assignment" for event in items)
        # Match the weekly timetable: overlapping classes occupy a time slot just once.
        sections = len(set().union(*classes.values()))
        result.append(
            WeekWorkload(
                week=index + 1,
                start_date=max(first, start),
                end_date=min(last, start + dt.timedelta(days=6)),
                sections=_known_count(sections, data.statuses["jw"]),
                assignments=_known_count(assignments, data.statuses["canvas"]),
                exams=_known_count(len(items) - assignments, data.statuses["exams"]),
                courses=[
                    CourseLoad(title=title, sections=len(slots))
                    for title, slots in sorted(classes.items(), key=lambda row: -len(row[1]))
                ],
                events=sorted(items, key=lambda event: event.date),
            )
        )
    return result


def _demo_workload(today: dt.date) -> SemesterWorkload:
    semester, current = _derive_semester_meta(today, "this")
    start = today - dt.timedelta(weeks=current - 1, days=today.weekday())
    lessons = [
        Lesson(start + dt.timedelta(weeks=i, days=weekday - 1), title, first, last)
        for i in range(16)
        for _, title, _, _, _, weekday, first, last in _DEMO_COURSE_BLUEPRINT
    ]
    assignments = []
    for week, count in ((2, 1), (4, 2), (6, 1), (8, 4), (10, 2), (13, 3), (16, 4)):
        for key, title, course, offset, _, _ in _DEMO_TODO_BLUEPRINT[:count]:
            due = start + dt.timedelta(weeks=week - 1, days=offset)
            assignments.append(
                Assignment(
                    dt.datetime.combine(due, dt.time(23, 59), SHANGHAI_TZ),
                    title,
                    course,
                    due < today,
                    f"{week}-{key}",
                    course,
                )
            )
    exams = [
        Exam(start + dt.timedelta(weeks=7, days=3), "高等数学（下）期中考试"),
        Exam(start + dt.timedelta(weeks=16, days=1), "数据结构与算法"),
        Exam(start + dt.timedelta(weeks=16, days=3), "计算机网络"),
        Exam(start + dt.timedelta(weeks=17, days=1), "操作系统原理"),
    ]
    sample = SemesterSources(
        lessons, assignments, exams, {"jw": "ok", "canvas": "ok", "exams": "ok"}
    )
    return SemesterWorkload(
        status="ok",
        semester=semester,
        is_demo_data=True,
        sources=sample.statuses,
        weeks=_aggregate_weeks(start, start + dt.timedelta(weeks=18, days=-1), sample),
    )
