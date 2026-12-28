"""Read the same private snapshots used for the board, never expand one week into a term."""

import datetime as dt
import json
import subprocess
from collections.abc import Iterator
from threading import Event
from typing import Any

import pytest

from app.modules.campus_adapter.runner import (
    TongjiCliRunner,
    reset_runner,
    reset_site_status_cache,
    set_runner,
)
from app.modules.campus_adapter.service import get_jw_exams
from app.modules.campus_adapter.term_milestones import TermMilestones
from app.modules.hud import student_board
from app.modules.hud.semester_sources import Exam, Lesson, read_semester_sources
from app.modules.hud.semester_workload import _aggregate_weeks

TERM = TermMilestones(
    status="ok",
    fetched_at="2026-12-22T10:00:00Z",
    semester="2026-2027第1学期",
    start_date=dt.date(2026, 9, 14),
    end_date=dt.date(2027, 2, 21),
)
LESSON = {"title": "软件工程", "period": "3-4", "weekday": 2, "weeks": [1, 3, 7, 12]}
DEADLINE = {
    "id": 24,
    "course_id": 17,
    "course": "软件工程",
    "title": "需求分析",
    "due": "2026-09-13T16:30:00Z",
    "submitted": True,
}
EXAM = {"课程名称": "软件工程", "考试时间": "2027年1月5日（周二） 09:30–11:30"}


@pytest.fixture()
def readings(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[dict[str, dict[str, Any]], list[str]]]:
    calls: list[str] = []
    blocks: dict[str, dict[str, Any]] = {
        "jw timetable --week this": {
            "semester": TERM.semester,
            "semester_slots": [LESSON, LESSON],
            "items": [],
        },
        "canvas assignments --next 7d": {
            "items": [],
            "deadlines": [
                DEADLINE,
                DEADLINE,
                {**DEADLINE, "course_id": 25, "submitted": False, "due": "2027-02-21T15:59:00Z"},
                {**DEADLINE, "id": 25, "due": "2027-02-21T16:00:00Z"},
            ],
        },
        "jw exams": {"items": [EXAM, EXAM, {**EXAM, "考试时间": "2026-06-17 09:00"}]},
    }

    def read(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        command = " ".join(cmd[1:-1])
        calls.append(command)
        payload = {cmd[1]: {"status": "authenticated", **blocks[command]}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", read)
    set_runner(TongjiCliRunner(binary="test-cli", enable_swr=True))
    try:
        yield blocks, calls
    finally:
        reset_runner()
        reset_site_status_cache()


def test_shared_cached_academic_data_and_shanghai_boundaries(
    readings: tuple[dict[str, dict[str, Any]], list[str]],
) -> None:
    blocks, calls = readings
    existing = get_jw_exams()
    data = read_semester_sources(TERM)
    assert data.statuses == {"jw": "ok", "canvas": "ok", "exams": "ok"}
    assert data.fetched_at == existing.fetched_at
    assert data.classes == [
        Lesson(day, "软件工程", 3, 4)
        for day in (
            dt.date(2026, 9, 15),
            dt.date(2026, 9, 29),
            dt.date(2026, 10, 27),
            dt.date(2026, 12, 1),
        )
    ]
    assert data.assignments
    assert [(item.due.date(), item.submitted) for item in data.assignments] == [
        (TERM.start_date, True),
        (TERM.end_date, False),
    ]
    assert data.exams == [Exam(dt.date(2027, 1, 5), "软件工程")]
    assert read_semester_sources(TERM) == data
    assert sorted(calls) == sorted(blocks)
    blocks["jw exams"]["items"] = []
    assert read_semester_sources(TERM, refresh=True).exams == []
    assert sorted(calls) == sorted([*blocks, *blocks])


def test_week_and_pending_only_snapshots_never_claim_quiet_semester(
    readings: tuple[dict[str, dict[str, Any]], list[str]],
) -> None:
    blocks, _ = readings
    blocks["jw timetable --week this"] = {"items": [{"date": "2026-12-25", "items": []}]}
    blocks["canvas assignments --next 7d"] = {"items": [DEADLINE]}
    data = read_semester_sources(TERM)
    assert data.classes is data.assignments is None
    assert data.statuses == {"jw": "unavailable", "canvas": "unavailable", "exams": "ok"}


def test_unassigned_records_do_not_turn_into_zero_weeks(
    readings: tuple[dict[str, dict[str, Any]], list[str]],
) -> None:
    blocks, _ = readings
    blocks["jw timetable --week this"]["semester_slots"].append({**LESSON, "weeks": []})
    blocks["canvas assignments --next 7d"]["deadlines"].append({**DEADLINE, "due": "未确定"})
    blocks["jw exams"]["items"].append({"课程名称": "线性代数", "考试时间": "2027-02-31"})
    data = read_semester_sources(TERM)
    assert data.statuses == {"jw": "partial", "canvas": "partial", "exams": "partial"}
    assert data.classes and len(data.classes) == 4
    assert data.assignments and len(data.assignments) == 2
    assert data.exams == [Exam(dt.date(2027, 1, 5), "软件工程")]


def test_wrong_term_and_expired_login_do_not_reuse_old_courses(
    readings: tuple[dict[str, dict[str, Any]], list[str]],
) -> None:
    blocks, calls = readings
    blocks["jw timetable --week this"]["semester"] = "2025-2026第2学期"
    assert read_semester_sources(TERM).classes is None
    blocks["jw timetable --week this"] = {"status": "login_required"}
    data = read_semester_sources(TERM, refresh=True)
    assert data.classes is data.exams is None
    assert data.statuses == {"jw": "login_required", "canvas": "ok", "exams": "login_required"}
    assert calls.count("jw exams") == 1


def test_malformed_exam_payload_cannot_confirm_a_term_with_no_exams(
    readings: tuple[dict[str, dict[str, Any]], list[str]],
) -> None:
    blocks, _ = readings
    blocks["jw exams"] = {}
    data = read_semester_sources(TERM)
    assert data.statuses["exams"] == "partial"


def test_slow_exam_query_does_not_block_classes_or_spawn_duplicate_reads(
    readings: tuple[dict[str, dict[str, Any]], list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, calls = readings
    read, pending, release = subprocess.run, Event(), Event()

    def hold_exams(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if command[1:3] == ["jw", "exams"]:
            pending.set()
            assert release.wait(timeout=5)
        return read(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", hold_exams)
    monkeypatch.setattr(student_board, "_should_skip_background_threads", lambda: False)
    try:
        data = read_semester_sources(TERM)
        assert pending.wait(timeout=2)
        assert data.classes and data.assignments
        assert data.exams is None and data.statuses["exams"] == "syncing"
        assert read_semester_sources(TERM) == data
        version = student_board.wait_for_board_update(0, timeout=0)
    finally:
        release.set()
    assert student_board.wait_for_board_update(version, timeout=3) > version
    assert read_semester_sources(TERM).exams == [Exam(dt.date(2027, 1, 5), "软件工程")]
    assert calls.count("jw exams") == 1


def test_complete_snapshot_keeps_zero_weeks_during_background_refresh(
    readings: tuple[dict[str, dict[str, Any]], list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    blocks, calls = readings
    previous = read_semester_sources(TERM)
    read, pending, release = subprocess.run, Event(), Event()

    def hold_canvas(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if command[1:3] == ["canvas", "assignments"]:
            pending.set()
            assert release.wait(timeout=5)
        return read(command, **kwargs)

    blocks["canvas assignments --next 7d"]["deadlines"] = []
    monkeypatch.setattr(subprocess, "run", hold_canvas)
    try:
        assert student_board.spawn_personal_cache_warmup(
            force=True, sites=("canvas",), refresh="all"
        )
        assert pending.wait(timeout=2)
        version = student_board.wait_for_board_update(0, timeout=0)
        data = read_semester_sources(TERM)
        weeks = _aggregate_weeks(TERM.start_date, TERM.end_date, data)
        assert len(weeks) == 23
        assert weeks[0].assignments == 1 and weeks[1].assignments == 0
        assert all(week.assignments is not None for week in weeks)
        assert data == previous
    finally:
        release.set()
    assert student_board.wait_for_board_update(version, timeout=3) > version
    assert read_semester_sources(TERM).assignments == []
    assert calls.count("canvas assignments --next 7d") == 2


def test_empty_exam_cells_are_not_unknown_weeks_but_missing_columns_still_are(
    readings: tuple[dict[str, dict[str, Any]], list[str]],
) -> None:
    blocks, _ = readings
    blocks["jw exams"]["items"] = [{"课程名称": "实践课", "考试时间": None}]
    complete = read_semester_sources(TERM)
    assert complete.statuses["exams"] == "ok"
    assert complete.undated_exam_courses == 1 and complete.exams == []
    blocks["jw exams"]["items"] = [{"课程名称": "实践课", "上课时间": None}]
    changed = read_semester_sources(TERM, refresh=True)
    assert changed.statuses["exams"] == "partial" and changed.undated_exam_courses == 0
