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
    term = page.locator.return_value.filter.return_value.locator.return_value
    term.evaluate_all.return_value = ["2026-2027学年第1学期"]
    button = page.get_by_role.return_value
    button.count.return_value = 1
    button.is_enabled.return_value = True
    mask = Mock()
    mask.count.return_value = 0
    page.locator.side_effect = lambda selector: (
        mask if selector == ".el-loading-mask:visible" else page.locator.return_value
    )
    page.wait_for_load_state.side_effect = AssertionError("background traffic never stops")
    clock = SimpleNamespace(ms=0)

    def wait(ms: int) -> None:
        clock.ms += ms

    page.wait_for_timeout.side_effect = wait
    monkeypatch.setattr(jw, "time", SimpleNamespace(monotonic=lambda: clock.ms / 1000))
    listeners: dict[str, Any] = {}
    page.on.side_effect = listeners.__setitem__
    page.remove_listener.side_effect = lambda event, _handler: listeners.pop(event)
    request = Mock(url="https://1.tongji.edu.cn" + records.TIMETABLE_QUERY, method="POST")
    response = Mock(url=request.url, request=request, ok=True, status=200)
    response.json.return_value = {"code": 200, "data": []}
    events = [("request", request), ("response", response)]

    def navigate(url: str, **_kwargs: Any) -> None:
        page.url = url
        for event, item in events:
            listeners[event](item)

    page.goto.side_effect = navigate
    return SimpleNamespace(
        page=page,
        rows=rows,
        mask=mask,
        term=term,
        button=button,
        clock=clock,
        events=events,
        request=request,
        listeners=listeners,
        response=response,
        jw=jw,
        read=lambda: jw.timetable_range(page, [date(2026, 12, 21)])[0]["items"],
    )


def test_waits_for_rendered_courses_after_placeholder(schedule: Any) -> None:
    schedule.response.json.return_value = {"code": 200, "data": [{"courseName": "示例课程"}]}
    schedule.rows.evaluate_all.side_effect = [[], [["示例课程", "星期一 1-2节 [1-18]", "示例教室"]]]
    assert schedule.read()[0]["detail"] == "示例课程"
    schedule.page.wait_for_load_state.assert_not_called()
    assert not schedule.listeners
    schedule.button.click.assert_not_called()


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


@pytest.mark.parametrize("status,code", [(401, 200), (403, 200), (200, 403)])
def test_failed_query_cannot_confirm_a_free_day(schedule: Any, status: int, code: int) -> None:
    schedule.response.status = status
    schedule.response.ok = status == 200
    schedule.response.json.return_value = {"code": code, "data": []}
    with pytest.raises(schedule.jw.QueryUnavailable):
        schedule.read()
    assert not schedule.listeners
    schedule.button.click.assert_not_called()


def test_rows_work_without_a_matching_response_but_a_placeholder_does_not(schedule: Any) -> None:
    schedule.request.url = schedule.response.url = "https://1.tongji.edu.cn/unrelated"
    schedule.rows.evaluate_all.return_value = [["实验课", "星期一 3-4节 [1-18]", "实验室"]]
    assert schedule.read()[0]["detail"] == "实验课"
    schedule.rows.evaluate_all.return_value = []
    with pytest.raises(schedule.jw.QueryUnavailable):
        schedule.read()
    schedule.response.json.assert_not_called()


@pytest.mark.parametrize("initial", ["missing", "reset", "gateway"])
def test_retries_the_selected_term_once_without_reloading(schedule: Any, initial: str) -> None:
    if initial == "missing":
        schedule.events.clear()
    elif initial == "reset":
        schedule.request.failure = "net::ERR_CONNECTION_RESET"
        schedule.events[1] = ("requestfailed", schedule.request)
    else:
        schedule.response.ok = False
        schedule.response.status = 502

    def filtered(**_kwargs: Any) -> None:
        schedule.rows.evaluate_all.return_value = [["示例课程", "星期一 1-2节 [1-18]", "示例教室"]]

    schedule.button.click.side_effect = filtered
    assert schedule.read()[0]["detail"] == "示例课程"
    schedule.page.get_by_role.assert_called_with("button", name="筛选", exact=True)
    schedule.button.click.assert_called_once()
    schedule.page.goto.assert_called_once()
    assert schedule.clock.ms < 12000
    assert not schedule.listeners


def test_only_the_filter_query_can_confirm_empty_after_a_preflight(schedule: Any) -> None:
    schedule.request.method = "OPTIONS"
    schedule.response.json.side_effect = AssertionError("Not a course response")
    request = Mock(url=schedule.request.url + "?page=1", method="POST")
    response = Mock(request=request, url=request.url, ok=True, status=200)
    response.json.return_value = {"code": 200, "data": []}

    def filtered(**_kwargs: Any) -> None:
        schedule.listeners["request"](request)
        schedule.listeners["response"](response)

    schedule.button.click.side_effect = filtered
    assert schedule.read() == []
    schedule.button.click.assert_called_once()
    response.json.assert_called_once()


@pytest.mark.parametrize("initial", ["inflight", "rendering", "no-term", "disabled", "missing"])
def test_retry_obeys_original_deadline_without_guessing_empty(schedule: Any, initial: str) -> None:
    if initial == "inflight":
        schedule.events.pop()
    elif initial == "rendering":
        schedule.response.json.return_value = {"code": 200, "data": [{"courseName": "示例课程"}]}
    else:
        schedule.events.clear()
        if initial == "no-term":
            schedule.term.evaluate_all.return_value = [""]
        if initial == "disabled":
            schedule.button.is_enabled.return_value = False
    with pytest.raises(schedule.jw.QueryUnavailable):
        schedule.read()
    assert schedule.button.click.call_count == int(initial == "missing")
    assert schedule.clock.ms == 12000
    assert not schedule.listeners


def test_term_week_patterns_and_visible_day_come_from_the_same_snapshot(schedule: Any) -> None:
    schedule.rows.evaluate_all.return_value = [
        ["操作系统实验", "星期一 5-6节 [1-6单,10];星期一 7-8节 [14-16双]", "实验楼"],
    ]
    data = schedule.jw.timetable_data(schedule.page, [date(2026, 12, 21)])
    assert data["semester"] == "2026-2027第1学期"
    assert data["semester_slots"] == [
        {"title": "操作系统实验", "weekday": 1, "period": "5-6", "weeks": [1, 3, 5, 10]},
        {"title": "操作系统实验", "weekday": 1, "period": "7-8", "weeks": [14, 16]},
    ]
    assert [item["period"] for item in data["items"][0]["items"]] == ["7-8"]
    schedule.page.goto.assert_called_once()


def test_school_loading_mask_delays_the_query_until_after_the_header_budget(schedule: Any) -> None:
    schedule.events.clear()
    schedule.mask.count.side_effect = lambda: int(schedule.clock.ms < 13_100)
    schedule.term.evaluate_all.side_effect = lambda *_: (
        [""] if schedule.clock.ms < 13_100 else ["2026-2027学年第1学期"]
    )

    def advance(ms: int) -> None:
        schedule.clock.ms += ms
        if schedule.clock.ms == 13_100:
            schedule.listeners["request"](schedule.request)
        if schedule.clock.ms == 14_200:
            schedule.listeners["response"](schedule.response)
            schedule.rows.evaluate_all.return_value = [
                ["计算机网络", "星期一 1-2节 [1-18]", "教室"],
            ]

    schedule.page.wait_for_timeout.side_effect = advance
    assert schedule.read()[0]["detail"] == "计算机网络"
    assert schedule.clock.ms == 14_200
    schedule.button.click.assert_not_called()


def test_loading_mask_never_extends_the_combined_header_and_data_deadline(schedule: Any) -> None:
    schedule.events.clear()
    schedule.mask.count.return_value = 1
    header = schedule.page.locator.return_value.filter.return_value.first
    header.wait_for.side_effect = lambda **kw: setattr(schedule.clock, "ms", 9_000)
    with pytest.raises(schedule.jw.QueryUnavailable):
        schedule.read()
    assert schedule.clock.ms == 24_000
    schedule.button.click.assert_not_called()
