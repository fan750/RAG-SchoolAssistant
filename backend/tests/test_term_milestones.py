"""Test the public calendar through the read-only CLI runner and its cache."""

import datetime as dt
import json
import subprocess
from typing import Any

import pytest

from app.modules.campus_adapter.runner import (
    CommandNotAllowedError,
    TongjiCliRunner,
    classify_whitelisted_command,
)
from app.modules.campus_adapter.term_milestones import current_term_milestones

TODAY = dt.date(2026, 12, 27)
AUTUMN = {
    "semester": "2026-2027第1学期",
    "start_date": "2026-09-14",
    "end_date": "2027-02-21",
    "teaching_week_start": "1",
    "teaching_week_end": "16",
    "exam_week_start": "17",
    "exam_week_end": "18",
}
SPRING = {
    **AUTUMN,
    "semester": "2026-2027第2学期",
    "start_date": "2027-02-22",
    "end_date": "2027-09-05",
}


def calendar_runner(
    monkeypatch: pytest.MonkeyPatch, *terms: dict[str, Any], status: str = "ok"
) -> TongjiCliRunner:
    def run(command: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert command == ["public-cli", "calendar", "terms", "--json"]
        payload = {"calendar": {"status": status, "items": terms}}
        return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", run)
    return TongjiCliRunner(binary="public-cli")


def test_terms_are_public_and_cannot_export() -> None:
    assert classify_whitelisted_command(["calendar", "terms", "--year", "2026"]) == (
        ("calendar", "terms"),
        False,
    )
    with pytest.raises(CommandNotAllowedError):
        classify_whitelisted_command(["calendar", "terms", "--output", "file"])


def test_exam_dates_come_from_the_official_weeks_and_use_cached_terms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = calendar_runner(monkeypatch, SPRING, AUTUMN)
    data = current_term_milestones(TODAY, runner=runner).model_dump(mode="json")
    cached = runner.run(["calendar", "terms"])
    assert cached.cached
    assert data == {
        "status": "ok",
        "source": "https://api.tongji.edu.cn/v1/rt/teaching_info/semester",
        "fetched_at": cached.fetched_at,
        "semester": "2026-2027第1学期",
        "start_date": "2026-09-14",
        "end_date": "2027-02-21",
        "teaching_week_start": 1,
        "teaching_week_end": 16,
        "exam_week_start": 17,
        "exam_week_end": 18,
        "exam_start_date": "2027-01-04",
        "exam_end_date": "2027-01-17",
        "next_term_start_date": "2027-02-22",
    }
    last = current_term_milestones(dt.date(2027, 2, 21), runner=runner)
    first = current_term_milestones(dt.date(2027, 2, 22), runner=runner)
    assert last.semester == AUTUMN["semester"]
    assert first.semester == SPRING["semester"]
    assert first.next_term_start_date is None
    assert first.status == "partial"


def test_incomplete_directory_cannot_identify_a_distant_term_as_next(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    later = {"start_date": "2027-09-06", "end_date": "2028-02-13"}
    runner = calendar_runner(monkeypatch, later, AUTUMN, status="partial")
    info = current_term_milestones(TODAY, runner=runner)
    assert info.status == "partial"
    assert info.exam_end_date == dt.date(2027, 1, 17)
    assert info.next_term_start_date is None


def test_missing_or_invalid_weeks_are_not_filled_from_the_term_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    term = {**AUTUMN, "start_date": "2026-09-16", "teaching_week_end": "未知"}
    del term["exam_week_end"]
    info = current_term_milestones(TODAY, runner=calendar_runner(monkeypatch, term))
    assert info.status == "partial"
    assert info.teaching_week_end is None
    assert info.exam_start_date == dt.date(2027, 1, 4)
    assert info.exam_week_end is None
    assert info.exam_end_date is None


@pytest.mark.parametrize("weeks", [(18, 17), (0, 24)])
def test_impossible_exam_weeks_have_no_dates(
    monkeypatch: pytest.MonkeyPatch, weeks: tuple[int, int]
) -> None:
    term = {**AUTUMN, "exam_week_start": weeks[0], "exam_week_end": weeks[1]}
    info = current_term_milestones(TODAY, runner=calendar_runner(monkeypatch, term))
    assert info.status == "partial"
    assert info.exam_start_date is None
    assert info.exam_end_date is None


@pytest.mark.parametrize("terms", [[], [SPRING], [AUTUMN, AUTUMN], [{"start_date": "bad"}]])
def test_requires_one_current_term(
    monkeypatch: pytest.MonkeyPatch, terms: list[dict[str, str]]
) -> None:
    info = current_term_milestones(TODAY, runner=calendar_runner(monkeypatch, *terms))
    assert info.status == "unverified"
    assert info.semester is None
    assert info.exam_start_date is None


def test_unavailable_directory_has_no_invented_milestones() -> None:
    info = current_term_milestones(TODAY, runner=TongjiCliRunner(binary=""))
    assert info.status == "unavailable"
    assert info.semester is None
    assert info.start_date is None
    assert info.next_term_start_date is None
