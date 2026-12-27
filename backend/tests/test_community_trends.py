"""Title-based trends from the public YourTJ index. No live requests."""

import datetime as dt
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.modules.campus_adapter import community_trends as trends
from app.modules.campus_adapter.community_history import (
    CommunityHistory,
    CommunityHistoryUnavailable,
    HistoryTopic,
    HistoryWindow,
)

DAY = dt.date(2026, 12, 27)
STAMP = "2026-12-27T11:00:00Z"


def _window(
    current: list[str], previous: list[str] | None, *, partial: bool = False, days: int = 7
) -> HistoryWindow:
    def topics(rows: list[str], first: int) -> tuple[HistoryTopic, ...]:
        return tuple(HistoryTopic(str(first - n), text, "课程讨论") for n, text in enumerate(rows))

    return HistoryWindow(
        days,
        DAY - dt.timedelta(days=days - 1),
        DAY,
        DAY - dt.timedelta(days=days * 2 - 1),
        topics(current, 1000),
        topics(previous, 500) if previous is not None else None,
        partial,
    )


def test_distinct_threads_count_once_per_theme_and_keep_evidence() -> None:
    window = _window(
        ["校车，班车怎么坐", "选课时间和校车安排", "选课选课！", "求助"],
        ["班车", "求助", "选课", "选课", "选课"],
    )
    summary = trends.summarize_window(window)
    assert (summary["total"], summary["previous_total"]) == (4, 5)
    by_name = {row["name"]: row for row in summary["themes"]}
    assert set(by_name) == {"校车", "选课"}
    assert by_name["校车"]["count"] == 2
    assert by_name["校车"]["previous_count"] == 1
    assert by_name["选课"]["previous_count"] == 3
    assert by_name["校车"]["examples"][0] == {
        "category": "课程讨论",
        "title": "校车，班车怎么坐",
        "url": "https://f.yourtj.de/p/post/1000",
    }
    assert len(by_name["选课"]["examples"]) == 2


def test_repeated_titles_can_introduce_a_new_theme_without_filler_or_false_substrings() -> None:
    window = _window(
        ["求助，校园戏剧节", "关于校园戏剧节", "校园戏剧节！", "体育馆", "体育馆", "求助", "求助"],
        ["第一届校园戏剧节开始了"],
    )
    (theme,) = trends.summarize_window(window)["themes"]
    assert theme["name"] == "校园戏剧节"
    assert (theme["count"], theme["previous_count"]) == (3, 1)


def test_common_names_and_course_spellings_are_normalized_across_periods() -> None:
    window = _window(
        ["ＳＩＴＰ 项目", "Sitp组队", "大物实验", "大学物理实验期末", "大雾实验"],
        ["sitp", "物理实验评分"],
    )
    result = trends.summarize_window(window)
    assert [(row["name"], row["count"], row["previous_count"]) for row in result["themes"]] == [
        ("大学物理实验", 3, 1),
        ("SITP", 2, 1),
    ]


@pytest.mark.parametrize(
    ("previous", "partial", "expected"),
    [([], False, 0), (None, False, None), (["选课"], True, None)],
)
def test_missing_history_is_not_reported_as_an_increase_from_zero(
    previous: list[str] | None,
    partial: bool,
    expected: int | None,
) -> None:
    data = trends.summarize_window(_window(["选课", "抢课"], previous, partial=partial))
    assert data["previous_total"] == expected
    assert data["themes"][0]["previous_count"] == expected


@pytest.fixture()
def cached_trends() -> Iterator[None]:
    trends._TRENDS.clear()
    yield
    trends._TRENDS.clear()


def test_public_api_reads_both_periods_once_and_failed_refresh_keeps_previous_data(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, cached_trends: None
) -> None:
    calls = []

    def history(*, refresh: bool) -> CommunityHistory:
        calls.append(refresh)
        if refresh:
            raise CommunityHistoryUnavailable
        return CommunityHistory(
            STAMP, (_window(["宿舍", "寝室"], []), _window(["宿舍", "寝室"], None, days=30))
        )

    monkeypatch.setattr(trends, "read_community_history", history)
    path = "/api/v1/public/community-trends"
    initial = client.get(path).json()
    assert initial["status"] == "partial" and initial["fetched_at"] == STAMP
    week, month = initial["data"]["windows"]
    assert (week["start_date"], week["previous_start_date"]) == ("2026-12-21", "2026-12-14")
    assert (month["start_date"], month["previous_start_date"]) == ("2026-11-28", "2026-10-29")
    assert client.get(path).json() == initial
    assert client.get(path, params={"refresh": True}).json()["status"] == "unavailable"
    assert client.get(path).json() == initial
    assert calls == [False, True]


def test_incomplete_refresh_keeps_the_pair_and_original_timestamp(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, cached_trends: None
) -> None:
    week = _window(["图书馆", "嘉图"], [])
    month = _window(["图书馆", "嘉图", "德图"], ["图书馆"], days=30)
    reads = iter(
        [
            CommunityHistory(STAMP, (week, month)),
            CommunityHistory("2026-12-27T11:05:00Z", (week,)),
            CommunityHistory("2026-12-27T11:10:00Z", (week, month)),
        ]
    )
    monkeypatch.setattr(trends, "read_community_history", lambda **kwargs: next(reads))
    path = "/api/v1/public/community-trends"
    initial = client.get(path).json()
    assert initial["status"] == "ok"
    stale = client.get(path, params={"refresh": True}).json()
    assert stale["status"] == "partial" and stale["fetched_at"] == STAMP
    assert stale["data"]["stale"] is True
    assert stale["data"]["windows"] == initial["data"]["windows"]
    recovered = client.get(path, params={"refresh": True}).json()
    assert recovered["status"] == "ok"
    assert recovered["fetched_at"] == "2026-12-27T11:10:00Z"
