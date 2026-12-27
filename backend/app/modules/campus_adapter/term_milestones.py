"""Teaching and exam periods from Tongji's public semester directory."""

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel

from app.modules.campus_adapter.parsing import SHANGHAI_TZ, extract_items, first_non_empty_str
from app.modules.campus_adapter.runner import TongjiCliRunner, get_runner


class TermMilestones(BaseModel):
    status: Literal["ok", "partial", "unverified", "unavailable"]
    source: str = "https://api.tongji.edu.cn/v1/rt/teaching_info/semester"
    fetched_at: str
    semester: str | None = None
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    teaching_week_start: int | None = None
    teaching_week_end: int | None = None
    exam_week_start: int | None = None
    exam_week_end: int | None = None
    exam_start_date: dt.date | None = None
    exam_end_date: dt.date | None = None
    next_term_start_date: dt.date | None = None


def current_term_milestones(
    today: dt.date | None = None, *, runner: TongjiCliRunner | None = None
) -> TermMilestones:
    day = today or dt.datetime.now(SHANGHAI_TZ).date()
    result = (runner or get_runner()).run(["calendar", "terms"])
    if result.status not in ("ok", "partial"):
        return TermMilestones(
            status="unavailable" if result.status == "unavailable" else "unverified",
            fetched_at=result.fetched_at,
        )

    rows = extract_items(result.payload, "calendar")
    terms = _dated_terms(rows)
    current = [term for term in terms if term[0] <= day <= term[1]]
    if len(current) != 1:
        return TermMilestones(status="unverified", fetched_at=result.fetched_at)
    start, end, row = current[0]
    semester = first_non_empty_str(row, ("semester",)) or None
    next_start = min((begin for begin, _, _ in terms if begin > end), default=None)
    complete_directory = result.status == "ok" and len(terms) == len(rows)
    # A gap in an incomplete directory may hide the intervening term.
    if not complete_directory and next_start and (next_start - end).days > 1:
        next_start = None

    # Match the CLI's term_and_week: week one contains the first day of the term.
    monday = start - dt.timedelta(days=start.weekday())
    last_week = (end - monday).days // 7 + 1
    teaching_start, teaching_end = _week_range(row, "teaching", last_week)
    exam_start, exam_end = _week_range(row, "exam", last_week)
    complete = None not in (
        semester,
        teaching_start,
        teaching_end,
        exam_start,
        exam_end,
        next_start,
    )
    return TermMilestones(
        status="ok" if complete and complete_directory else "partial",
        fetched_at=result.fetched_at,
        semester=semester,
        start_date=start,
        end_date=end,
        teaching_week_start=teaching_start,
        teaching_week_end=teaching_end,
        exam_week_start=exam_start,
        exam_week_end=exam_end,
        exam_start_date=max(start, monday + dt.timedelta(weeks=exam_start - 1))
        if exam_start
        else None,
        exam_end_date=min(end, monday + dt.timedelta(weeks=exam_end, days=-1))
        if exam_end
        else None,
        next_term_start_date=next_start,
    )


def _dated_terms(
    rows: list[dict[str, Any]],
) -> list[tuple[dt.date, dt.date, dict[str, Any]]]:
    terms = []
    for row in rows:
        try:
            start = dt.date.fromisoformat(row["start_date"])
            end = dt.date.fromisoformat(row["end_date"])
        except (KeyError, TypeError, ValueError):
            continue
        if start <= end:
            terms.append((start, end, row))
    return terms


def _week_range(row: dict[str, Any], period: str, last_week: int) -> tuple[int | None, int | None]:
    def read(bound: str) -> int | None:
        raw = str(row.get(f"{period}_week_{bound}", "")).strip()
        week = int(raw) if raw.isdecimal() else 0
        return week if 1 <= week <= last_week else None

    start, end = read("start"), read("end")
    if start is not None and end is not None and start > end:
        return None, None
    return start, end
