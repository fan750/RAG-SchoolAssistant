"""Normalize term records from the signed-in HUD's existing read-only caches."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Literal

from app.modules.campus_adapter.parsing import (
    extract_block,
    first_non_empty_str,
    parse_due_datetime,
)
from app.modules.campus_adapter.runner import TongjiCliRunner, get_runner
from app.modules.campus_adapter.term_milestones import TermMilestones
from app.modules.hud import student_board

SourceStatus = Literal["ok", "partial", "syncing", "login_required", "unavailable"]


@dataclass(frozen=True, slots=True)
class Lesson:
    day: dt.date
    title: str
    start_section: int
    end_section: int


@dataclass(frozen=True, slots=True)
class Assignment:
    due: dt.datetime
    title: str
    course: str
    submitted: bool | None
    id: str
    course_id: str


@dataclass(frozen=True, slots=True)
class Exam:
    day: dt.date
    title: str


@dataclass(slots=True)
class SemesterSources:
    classes: list[Lesson] | None
    assignments: list[Assignment] | None
    exams: list[Exam] | None
    statuses: dict[str, SourceStatus]
    fetched_at: str | None = None
    undated_exam_courses: int = 0


def read_semester_sources(
    term: TermMilestones,
    *,
    runner: TongjiCliRunner | None = None,
    refresh: bool = False,
) -> SemesterSources:
    snapshots = student_board.read_semester_snapshots(runner or get_runner(), refresh=refresh)
    statuses: dict[str, SourceStatus] = {}
    records: dict[str, list[dict[str, Any]]] = {}
    timestamps = []
    for name, key in (("jw", "semester_slots"), ("canvas", "deadlines"), ("exams", "items")):
        result, source = snapshots[name]
        if result is None:
            statuses[name] = "syncing"
            continue
        if result.status not in ("ok", "partial"):
            statuses[name] = (
                "login_required" if result.status == "login_required" else "unavailable"
            )
            continue
        block = extract_block(result.payload, "canvas" if name == "canvas" else "jw")
        rows = block.get(key)
        if not isinstance(rows, list) or (name == "jw" and block.get("semester") != term.semester):
            statuses[name] = "unavailable"
            continue
        records[name] = [row for row in rows if isinstance(row, dict)]
        if source.fetched_at:
            timestamps.append(source.fetched_at)
        # A background refresh does not invalidate the previous snapshot's confirmed zeros.
        if source.status != "ok" or len(records[name]) < len(rows):
            statuses[name] = "partial"
        else:
            statuses[name] = "ok"

    assert term.start_date and term.end_date
    start, end = term.start_date, term.end_date
    exams, undated = (
        _exams(records["exams"], start, end, statuses) if "exams" in records else (None, 0)
    )
    return SemesterSources(
        _lessons(records["jw"], start, end, statuses) if "jw" in records else None,
        _assignments(records["canvas"], start, end, statuses) if "canvas" in records else None,
        exams=exams,
        statuses=statuses,
        fetched_at=min(timestamps, default=None),
        undated_exam_courses=undated,
    )


def _lessons(
    rows: list[dict[str, Any]], start: dt.date, end: dt.date, statuses: dict[str, SourceStatus]
) -> list[Lesson]:
    monday = start - dt.timedelta(days=start.weekday())
    lessons: dict[Lesson, None] = {}
    for row in rows:
        title = first_non_empty_str(row, ("title",))
        period = re.fullmatch(r"(\d+)(?:-(\d+))?", first_non_empty_str(row, ("period",)))
        weekday, weeks = row.get("weekday"), row.get("weeks")
        if (
            not title
            or not period
            or type(weekday) is not int
            or not 1 <= weekday <= 7
            or not isinstance(weeks, list)
            or not weeks
            or not all(type(w) is int and 1 <= w <= 99 for w in weeks)
        ):
            statuses["jw"] = "partial"
            continue
        first, last = int(period[1]), int(period[2] or period[1])
        if not 1 <= first <= last <= 12:
            statuses["jw"] = "partial"
            continue
        for week in weeks:
            day = monday + dt.timedelta(weeks=week - 1, days=weekday - 1)
            if start <= day <= end:
                lessons[Lesson(day, title, first, last)] = None
    return list(lessons)


def _assignments(
    rows: list[dict[str, Any]], start: dt.date, end: dt.date, statuses: dict[str, SourceStatus]
) -> list[Assignment]:
    assignments = {}
    for row in rows:
        due = parse_due_datetime(first_non_empty_str(row, ("due",)))
        if due is None or row.get("id") is None or row.get("course_id") is None:
            statuses["canvas"] = "partial"
            continue
        if start <= due.date() <= end:
            task_id, course_id = str(row["id"]), str(row["course_id"])
            assignments[course_id, task_id] = Assignment(
                due,
                first_non_empty_str(row, ("title",)) or "未命名作业",
                first_non_empty_str(row, ("course",)),
                row.get("submitted"),
                task_id,
                course_id,
            )
    return list(assignments.values())


def _exams(
    rows: list[dict[str, Any]], start: dt.date, end: dt.date, statuses: dict[str, SourceStatus]
) -> tuple[list[Exam], int]:
    exams = {}
    undated = set()
    for row in rows:
        time = first_non_empty_str(row, ("考试时间", "exam_time", "time", "date"))
        match = re.match(r"^(\d{4})[-./年](\d{1,2})[-./月](\d{1,2})", time)
        title = first_non_empty_str(
            row, ("课程名称", "course_name", "courseName", "course", "name")
        )
        code = first_non_empty_str(row, ("课程代码", "课程序号", "course_code", "code"))
        # The official exam table includes course rows with a deliberately blank time cell.
        if title and not time and "考试时间" in row and row["考试时间"] is None:
            undated.add((title, code))
            continue
        if not match or not title:
            statuses["exams"] = "partial"
            continue
        try:
            day = dt.date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            statuses["exams"] = "partial"
            continue
        if start <= day <= end:
            exams[title, code, time] = Exam(day, title)
    return list(exams.values()), len(undated)
