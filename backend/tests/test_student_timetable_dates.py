import datetime as dt

import pytest

from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.hud.student_board import _parse_jw_timetable_courses, compute_current_or_next_class


@pytest.mark.parametrize("other_monday", ["2026-12-14", "2026-12-28"])
def test_same_weekday_in_another_week_is_not_today(other_monday: str) -> None:
    courses, _ = _parse_jw_timetable_courses(
        {"jw": {"items": [{"date": other_monday, "period": "1-3", "detail": "计算机网络"}]}}
    )
    assert courses[0].model_dump(mode="json")["date"] == other_monday
    banner, slots = compute_current_or_next_class(
        courses, dt.datetime(2026, 12, 21, 8, 30, tzinfo=SHANGHAI_TZ), authenticated_or_demo=True
    )
    assert banner.state == "unavailable"
    assert not slots[0].is_current and not slots[0].is_next


def test_end_of_week_does_not_repeat_the_first_class_on_next_monday() -> None:
    courses, _ = _parse_jw_timetable_courses(
        {"jw": {"items": [{"date": "2026-12-21", "period": "1-3", "detail": "单周实验"}]}}
    )
    banner, _ = compute_current_or_next_class(
        courses, dt.datetime(2026, 12, 27, 18, tzinfo=SHANGHAI_TZ), authenticated_or_demo=True
    )
    assert banner.state == "done_today"
    assert not banner.time_range
    assert not banner.room and not banner.section_label


def test_distinct_dates_never_merge_consecutive_sections_or_share_today_flag() -> None:
    items = [
        {"date": day, "items": [{"period": str(period), "detail": "计算机网络"}]}
        for day, period in [("2026-12-21", 1), ("2026-12-28", 2)]
    ]
    courses, _ = _parse_jw_timetable_courses({"jw": {"items": items}})
    assert [(c.start_section, c.end_section) for c in courses] == [(1, 1), (2, 2)]
    banner, slots = compute_current_or_next_class(
        courses, dt.datetime(2026, 12, 21, 8, 15, tzinfo=SHANGHAI_TZ), authenticated_or_demo=True
    )
    assert banner.state == "in_progress"
    assert slots[0].is_current and not slots[1].is_next


def test_missing_date_is_not_silently_filled_with_monday() -> None:
    items = [{"period": "1-3", "detail": "计算机网络"}]
    courses, _ = _parse_jw_timetable_courses(
        {"jw": {"items": [{"items": items}, {"date": "bad date", "weekday": 1, "items": items}]}}
    )
    assert not courses


def test_no_timetable_does_not_conflate_sync_failure_and_a_confirmed_free_day() -> None:
    now = dt.datetime(2026, 12, 21, 8, tzinfo=SHANGHAI_TZ)
    loading, _ = compute_current_or_next_class([], now, authenticated_or_demo=True, syncing=True)
    failed, _ = compute_current_or_next_class([], now, authenticated_or_demo=True, unavailable=True)
    empty, _ = compute_current_or_next_class([], now, authenticated_or_demo=True)
    assert (loading.state, failed.state, empty.state) == ("syncing", "unavailable", "done_today")


def test_legacy_short_name_preserves_the_full_course_name_and_suffix() -> None:
    names = ["计算机网络", "计算机视觉", "计算机组成原理", "操作系统原理", "高等数学（下） 123456"]
    items = [{"period": str(i), "detail": name} for i, name in enumerate(names, start=1)]
    courses, _ = _parse_jw_timetable_courses(
        {"jw": {"items": [{"date": "2026-12-21", "items": items}]}}
    )
    assert [c.course_name for c in courses] == names
    assert [c.short_name for c in courses] == names


@pytest.mark.parametrize(
    ("listed", "expected"),
    [
        ("1-2周济事楼430;3-16周济事楼109", "济事楼109"),
        ("15周济事楼430；16周济事楼109", "济事楼430"),
        ("1-15周济事楼430;15-16周济事楼109", "1-15周济事楼430;15-16周济事楼109"),
        ("1-2周济事楼430;3-14周济事楼109", "1-2周济事楼430;3-14周济事楼109"),
        ("济事楼430;3-16周济事楼109", "济事楼430;3-16周济事楼109"),
    ],
)
def test_room_uses_only_the_teaching_week_of_its_own_day(listed: str, expected: str) -> None:
    course = {"period": "1-2", "detail": "编译原理", "locations_as_listed": listed}
    days = [
        {"date": "2026-12-21", "teaching_week": 15, "items": [course]},
        {"date": "2026-12-22", "items": [course]},
    ]
    courses, _ = _parse_jw_timetable_courses({"jw": {"items": days}})
    assert [slot.room for slot in courses] == [expected, listed]
    banner, _ = compute_current_or_next_class(
        courses, dt.datetime(2026, 12, 21, 8, 30, tzinfo=SHANGHAI_TZ), authenticated_or_demo=True
    )
    assert banner.room == expected
