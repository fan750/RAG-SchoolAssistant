"""Exercise the real timetable parser with offline Playwright events."""

import importlib
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest


@pytest.fixture()
def schedule(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "vendor"))
    jw = importlib.import_module("tongji_cli.jw.timetable")
    records = importlib.import_module("tongji_cli.jw.records")
    calendar = [
        {"semesterName": "2026-2027第1学期", "beginDay": "2026-09-07", "endDay": "2027-01-20"}
    ]
    monkeypatch.setattr(jw, "semester_list", lambda: calendar)
    page = Mock(url="https://1.tongji.edu.cn/workbench")
    page.get_by_text.return_value.filter.return_value.count.return_value = 1
    header = page.locator.return_value.filter.return_value.first
    header.locator.return_value.all_inner_texts.return_value = ["课程名称", "上课时间", "上课地点"]
    rows, empty = Mock(), Mock()
    rows.evaluate_all.return_value = []
    rows.count.return_value = 0
    empty.count.return_value = 1
    header.locator.return_value.locator.side_effect = lambda selector: (
        rows if "body" in selector else empty
    )
    page.locator.return_value.evaluate_all.return_value = ["2026-2027学年第1学期"]
    page.wait_for_load_state.side_effect = AssertionError("background traffic never stops")
    response = Mock(url="https://1.tongji.edu.cn" + records.TIMETABLE_QUERY, ok=True)
    response.json.return_value = {"code": 200, "data": []}

    def navigate(url: str, **_kwargs: Any) -> None:
        page.url = url
        if page.on.called:
            page.on.call_args.args[1](response)

    page.goto.side_effect = navigate
    return SimpleNamespace(
        page=page,
        rows=rows,
        response=response,
        jw=jw,
        read=lambda: jw.timetable_range(page, [date(2026, 12, 21)])[0]["items"],
    )


def test_waits_for_rendered_courses_after_placeholder(schedule: Any) -> None:
    schedule.response.json.return_value = {"code": 200, "data": [{"courseName": "示例课程"}]}
    schedule.rows.evaluate_all.side_effect = [[], [["示例课程", "星期一 1-2节 [1-18]", "示例教室"]]]
    assert schedule.read()[0]["detail"] == "示例课程"
    schedule.page.wait_for_load_state.assert_not_called()
    schedule.page.remove_listener.assert_called_once_with(*schedule.page.on.call_args.args)


def test_empty_result_waits_for_selected_semester(schedule: Any) -> None:
    schedule.page.locator.return_value.evaluate_all.side_effect = [[""], ["2026-2027学年第1学期"]]
    assert schedule.read() == []
    schedule.response.json.assert_called_once()


def test_empty_result_for_a_different_semester_is_unverified(schedule: Any) -> None:
    schedule.page.locator.return_value.evaluate_all.return_value = ["2025-2026学年第1学期"]
    with pytest.raises(schedule.jw.QueryUnavailable, match="学期"):
        schedule.read()


def test_ordinary_dated_timetable_does_not_require_a_graduate_query(schedule: Any) -> None:
    schedule.page.get_by_text.return_value.filter.return_value.count.return_value = 0
    schedule.page.get_by_text.return_value.first.is_visible.return_value = False
    frame, table = Mock(), Mock()
    schedule.page.frames = [frame]
    frame.locator.return_value.all.return_value = [table]
    table.get_by_role.return_value.evaluate_all.return_value = [
        ["时间", "2026-12-21 周一"],
        ["1-2", "程序设计"],
    ]
    assert schedule.read() == [{"period": "1-2", "detail": "程序设计"}]
    schedule.page.on.assert_not_called()


@pytest.mark.parametrize("http_ok,code", [(False, 200), (True, 403)])
def test_failed_query_cannot_confirm_a_free_day(schedule: Any, http_ok: bool, code: int) -> None:
    schedule.response.ok = http_ok
    schedule.response.json.return_value = {"code": code, "data": []}
    with pytest.raises(schedule.jw.QueryUnavailable):
        schedule.read()
    schedule.page.remove_listener.assert_called_once_with(*schedule.page.on.call_args.args)


def test_rows_work_without_a_matching_response_but_a_placeholder_does_not(
    schedule: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    schedule.response.url = "https://1.tongji.edu.cn/unrelated"
    schedule.rows.evaluate_all.return_value = [["实验课", "星期一 3-4节 [1-18]", "实验室"]]
    assert schedule.read()[0]["detail"] == "实验课"
    schedule.rows.evaluate_all.return_value = []
    monkeypatch.setattr(
        schedule.jw, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, 1, 13]))
    )
    with pytest.raises(schedule.jw.QueryUnavailable):
        schedule.read()
    schedule.response.json.assert_not_called()
