"""Read-only public topic sampling through the real CLI runner and its in-memory cache."""

import importlib
import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.modules.campus_adapter.community_stats import fetch_community_stats
from app.modules.campus_adapter.runner import TongjiCliRunner, reset_runner, set_runner
from app.modules.hud.student_board import _parse_yourtj_hot

NEW = ["yourtj", "topics", "--sort", "new"]


def serve_pages(monkeypatch: pytest.MonkeyPatch, *pages: dict[str, object]) -> list[list[str]]:
    calls: list[list[str]] = []
    replies = iter(pages)

    def read(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd[1:])
        payload = {"yourtj": {"status": "ok", **next(replies)}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")

    monkeypatch.setattr(subprocess, "run", read)
    return calls


def test_public_topics_are_ordered_deduplicated_and_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    first = {
        "id": 42,
        "title": " 课程讨论 ",
        "categories": ["选课", "闲聊"],
        "reply_count": 0,
        "view_count": 91,
        "like_count": 0,
        "author": "不输出作者",
        "updated_at": "2026-12-27T09:00:00Z",
        "excerpt": "不输出正文",
    }
    calls = serve_pages(
        monkeypatch,
        {"items": [first], "has_next": True},
        {
            "items": [
                {**first, "id": "42", "reply_count": 1},
                {"id": 38, "title": "", "categories": [], "reply_count": 2},
            ],
            "has_next": True,
        },
        {"items": [{**first, "id": 32, "reply_count": 9}], "has_next": True},
    )
    runner = TongjiCliRunner(binary="test-cli")
    result = fetch_community_stats(runner)
    assert result.status == "ok"
    assert result.official_portal_url == "https://f.yourtj.de/?sort=new"
    assert isinstance(result.data, dict)
    assert result.data.keys() == {"pages_fetched", "topics"}
    assert result.data["pages_fetched"] == 3
    topics = result.data["topics"]
    assert [topic["id"] for topic in topics] == ["42", "38", "32"]
    assert topics[0] == {
        "id": "42",
        "title": "课程讨论",
        "category": "选课",
        "reply_count": 0,
        "view_count": 91,
        "like_count": 0,
        "url": "https://f.yourtj.de/p/post/42",
    }
    assert topics[1]["category"] == "未分类" and topics[1]["title"] == "无标题话题 #38"
    assert topics[1]["like_count"] is None and topics[1]["view_count"] is None
    assert result.fetched_at == runner.run(NEW).fetched_at
    assert fetch_community_stats(runner) == result
    assert calls == [
        [*NEW, "--json"],
        [*NEW, "--page", "2", "--json"],
        [*NEW, "--page", "3", "--json"],
    ]


def test_sample_stops_after_sixty_unique_topics(monkeypatch: pytest.MonkeyPatch) -> None:
    items = [{"id": i, "title": f"主题 {i}", "reply_count": 0} for i in range(100, 38, -1)]
    calls = serve_pages(monkeypatch, {"items": items, "has_next": True})
    result = fetch_community_stats(TongjiCliRunner(binary="test-cli"))
    assert isinstance(result.data, dict)
    assert len(result.data["topics"]) == 60 and result.data["topics"][-1]["id"] == "41"
    assert calls == [[*NEW, "--json"]]


def test_missing_counts_are_not_reported_as_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    items = [
        {"id": 6, "title": "未返回回复数"},
        {"id": 5, "title": "格式错误", "reply_count": False},
        {"id": 4, "title": "未知", "reply_count": -1},
        {"id": 3, "title": "有效", "reply_count": 1, "view_count": -1, "like_count": False},
    ]
    calls = serve_pages(monkeypatch, {"items": items, "has_next": False})
    result = fetch_community_stats(TongjiCliRunner(binary="test-cli"))
    assert result.status == "partial" and isinstance(result.data, dict)
    (topic,) = result.data["topics"]
    assert topic["id"] == "3" and topic["reply_count"] == 1
    assert topic["view_count"] is None and topic["like_count"] is None
    assert len(calls) == 1


def test_later_failure_preserves_only_the_successful_page(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = serve_pages(
        monkeypatch,
        {"items": [{"id": 7, "title": "校园活动", "reply_count": 0}], "has_next": True},
        {"status": "unavailable", "detail": "offline"},
    )
    runner = TongjiCliRunner(binary="test-cli")
    result = fetch_community_stats(runner)
    assert result.status == "partial" and isinstance(result.data, dict)
    assert result.data["pages_fetched"] == 1
    assert [topic["id"] for topic in result.data["topics"]] == ["7"]
    assert result.fetched_at == runner.run(NEW).fetched_at
    assert len(calls) == 2


def test_unavailable_cli_does_not_fabricate_an_empty_sample() -> None:
    result = fetch_community_stats(TongjiCliRunner(binary=""))
    assert result.status == "unavailable"
    assert result.data is None


def test_public_refresh_replaces_the_cached_sample_only_on_success(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = serve_pages(
        monkeypatch,
        {"items": [{"id": 1, "title": "旧主题", "reply_count": 0}]},
        {"items": [{"id": 2, "title": "新主题", "reply_count": 1}]},
        {"status": "unavailable"},
    )
    path = "/api/v1/public/community-topics"
    set_runner(TongjiCliRunner(binary="test-cli", enable_negative_cache=True))
    try:
        assert client.get(path).json()["data"]["topics"][0]["id"] == "1"
        fresh = client.get(path, params={"refresh": True}).json()
        assert fresh["data"]["topics"][0]["id"] == "2"
        assert client.get(path).json() == fresh
        assert client.get(path, params={"refresh": True}).json()["status"] == "unavailable"
        assert client.get(path).json() == fresh
        assert len(calls) == 3
    finally:
        reset_runner()


def test_refresh_recovers_without_waiting_for_a_cached_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = serve_pages(
        monkeypatch,
        {"status": "unavailable"},
        {"items": [{"id": 7, "title": "新主题", "reply_count": 0}]},
    )
    runner = TongjiCliRunner(binary="test-cli", enable_negative_cache=True)
    assert fetch_community_stats(runner).status == "unavailable"
    fresh = fetch_community_stats(runner, refresh=True)
    assert fresh.status == "ok"
    assert fetch_community_stats(runner) == fresh
    assert len(calls) == 2


def test_bundled_forum_distinguishes_missing_counts_from_confirmed_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "vendor"))
    forum = importlib.import_module("tongji_cli.yourtj.forum")
    source = "https://f.yourtj.de/?sort=new"
    items = [
        forum._format_topic_summary({"id": 5, "title": "回复未知"}, source),
        forum._format_topic_summary({"id": 4, "title": "确实无人回复", "replyCount": 0}, source),
    ]
    serve_pages(monkeypatch, {"items": items})
    runner = TongjiCliRunner(binary="test-cli")
    result = fetch_community_stats(runner)
    assert result.status == "partial" and isinstance(result.data, dict)
    (topic,) = result.data["topics"]
    assert topic["id"] == "4" and topic["reply_count"] == 0
    assert topic["view_count"] is None and topic["like_count"] is None
    board = _parse_yourtj_hot(runner.run(NEW))
    assert board.status == "ok" and [item.id for item in board.items] == ["5", "4"]
