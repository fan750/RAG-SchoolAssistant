"""Exercise the personal semester HUD route, access policy, date boundaries and per-week totals."""

import datetime as dt
import json
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.campus_adapter.runner import (
    TongjiCliRunner,
    record_site_statuses,
    reset_runner,
    reset_site_status_cache,
    set_runner,
)
from app.modules.hud.semester_sources import Exam, SemesterSources
from app.modules.hud.semester_workload import _aggregate_weeks, _summary_status

URL = "/api/v1/hud/semester-workload"


@pytest.fixture()
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str]]]:
    observed: list[tuple[str, str]] = []
    today = dt.datetime.now(SHANGHAI_TZ).date()
    monday = today - dt.timedelta(days=today.weekday(), weeks=1)
    start = monday + dt.timedelta(days=2)
    last = monday + dt.timedelta(days=16)
    sunday = monday + dt.timedelta(days=6)
    task = {"id": "a", "course_id": "c", "course": "操作系统原理", "title": "内存管理实验"}
    responses = {
        ("calendar", "terms"): {
            "items": [
                {
                    "semester": "示例学期",
                    "start_date": start.isoformat(),
                    "end_date": last.isoformat(),
                    "exam_week_start": "2",
                    "exam_week_end": "3",
                }
            ]
        },
        ("jw", "timetable"): {
            "semester": "示例学期",
            "semester_slots": [
                {"title": "操作系统原理", "weekday": 3, "weeks": [1, 2, 3], "period": "1-2"},
                {"title": "操作系统原理", "weekday": 3, "weeks": [1], "period": "2-3"},
                {"title": "操作系统原理", "weekday": 4, "weeks": [1, 3], "period": "1"},
                {"title": "图论", "weekday": 3, "weeks": [1], "period": "3-4"},
                {"title": "上学期课程", "weekday": 1, "weeks": [1], "period": "8-9"},
            ],
        },
        ("canvas", "assignments"): {
            "deadlines": [
                {**task, "due": f"{sunday}T15:59:00Z", "submitted": True},
                {**task, "id": "b", "due": f"{sunday}T16:00:00Z", "submitted": False},
                {**task, "id": "c", "due": f"{last}T16:00:00Z"},
            ],
        },
        ("jw", "exams"): {
            "items": [
                {"课程名称": "图论", "考试时间": f"{last} 09:00"},
                {"课程名称": "实验课", "课程序号": "A1", "考试时间": None},
                {"课程名称": "实验课", "课程序号": "A1", "考试时间": None},
                {"课程名称": "操作系统原理", "课程序号": "B2", "考试时间": None},
                {"课程名称": "其他学期", "考试时间": f"{monday} 12:00"},
            ]
        },
    }

    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        key = command[1], command[2]
        observed.append(key)
        block = {"status": "ok" if key[0] == "calendar" else "authenticated", **responses[key]}
        return subprocess.CompletedProcess(command, 0, json.dumps({key[0]: block}), "")

    set_runner(TongjiCliRunner(binary="campus-test"))
    reset_site_status_cache()
    monkeypatch.setattr(subprocess, "run", run)
    try:
        yield observed
    finally:
        reset_site_status_cache()
        reset_runner()


def test_real_week_boundaries_and_assessment_counts(
    client: TestClient, calls: list[tuple[str, str]]
) -> None:
    record_site_statuses({"canvas": "authenticated"})
    response = client.get(URL)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["semester"] == "示例学期"
    assert body["is_demo_data"] is False
    assert body["undated_exam_courses"] == 2
    first, middle, last = body["weeks"]
    assert [week["week"] for week in body["weeks"]] == [1, 2, 3]
    assert dt.date.fromisoformat(first["start_date"]).weekday() == 2
    assert dt.date.fromisoformat(first["end_date"]).weekday() == 6
    assert dt.date.fromisoformat(last["start_date"]).weekday() == 0
    assert dt.date.fromisoformat(last["end_date"]).weekday() == 2
    assert first["sections"] == 5
    assert first["courses"] == [
        {"title": "操作系统原理", "sections": 4},
        {"title": "图论", "sections": 2},
    ]
    assert middle["sections"] == last["sections"] == 2
    assert first["assignments"] == middle["assignments"] == 1
    assert last["assignments"] == 0
    assert first["events"] == [
        {
            "kind": "assignment",
            "title": "内存管理实验",
            "course": "操作系统原理",
            "date": first["end_date"],
        }
    ]
    assert middle["events"][0]["date"] == middle["start_date"]
    assert first["exams"] == middle["exams"] == 0
    assert last["exams"] == 1
    assert last["events"] == [
        {"kind": "exam", "title": "图论", "course": None, "date": last["end_date"]}
    ]
    assert client.get(URL).json() == body
    assert calls == [
        ("calendar", "terms"),
        ("jw", "timetable"),
        ("canvas", "assignments"),
        ("jw", "exams"),
    ]
    assert client.get(URL, params={"refresh": True}).json()["weeks"] == body["weeks"]
    assert calls[4:] == calls[1:4]


def test_cached_workload_is_not_returned_after_login_expires(
    client: TestClient, calls: list[tuple[str, str]]
) -> None:
    record_site_statuses({"jw": "authenticated"})
    assert client.get(URL).json()["weeks"]
    previous = list(calls)
    record_site_statuses({"jw": "login_required", "canvas": "login_required"})
    expired = client.get(URL).json()
    assert expired["status"] == "login_required"
    assert expired["weeks"] == []
    assert calls == previous


def test_guest_and_demo_do_not_fetch_personal_data(
    client: TestClient, calls: list[tuple[str, str]]
) -> None:
    guest = client.get(URL, params={"refresh": True}).json()
    assert guest["status"] == "login_required"
    assert not guest["weeks"] and not guest["is_demo_data"]
    client.get("/api/v1/auth/callback", params={"code": "mock:demo-w:同济演示同学:user"})
    sample = client.get(URL).json()
    assert sample["is_demo_data"] and len(sample["weeks"]) == 18
    assert any(week["assignments"] and week["exams"] for week in sample["weeks"])
    record_site_statuses({"jw": "authenticated"})
    explicit = client.get(URL, params={"demo": True, "refresh": True}).json()
    assert explicit["is_demo_data"] and explicit["weeks"] == sample["weeks"]
    assert calls == []


def test_no_calendar_does_not_guess_term_or_read_personal_data(
    client: TestClient, calls: list[tuple[str, str]]
) -> None:
    record_site_statuses({"jw": "authenticated"})
    set_runner(TongjiCliRunner(binary=""))
    body = client.get(URL).json()
    assert body["status"] == "unavailable"
    assert body["weeks"] == []
    assert calls == []


def test_incomplete_data_keeps_known_events_but_never_marks_unknown_weeks_empty() -> None:
    day = dt.date(2026, 12, 27)
    data = SemesterSources(
        None,
        [],
        [Exam(day, "图论")],
        {
            "jw": "unavailable",
            "canvas": "ok",
            "exams": "partial",
        },
    )
    assert _summary_status(data) == "partial"
    first, last = _aggregate_weeks(day, day + dt.timedelta(days=3), data)
    assert first.sections is None and last.sections is None
    assert first.assignments == last.assignments == 0
    assert first.exams == 1 and last.exams is None
    assert first.events[0].title == "图论"
    data.statuses = {"jw": "syncing", "canvas": "syncing", "exams": "syncing"}
    assert _summary_status(data) == "partial"
    data.exams = None
    assert _summary_status(data) == "syncing"
