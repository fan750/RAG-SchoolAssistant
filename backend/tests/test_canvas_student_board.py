"""Offline Canvas deadline scope, submission certainty, and student HUD counts."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.campus_adapter.runner import CliRunResult
from app.modules.hud.student_board import _build_demo_canvas_todos, _parse_canvas_todos

NOW = dt.datetime(2026, 12, 27, 9, 0, tzinfo=SHANGHAI_TZ)


def test_board_reads_backlog_and_seven_local_days_without_refetching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "vendor"))
    from tongji_cli.canvas import api

    def assignment(number: int, due_at: str | None, **fields: Any) -> dict[str, Any]:
        return {
            "id": number,
            "name": f"作业 {number}",
            "html_url": f"https://canvas.tongji.edu.cn/courses/23/assignments/{number}",
            "due_at": due_at,
            "submission": {"workflow_state": "unsubmitted"},
            **fields,
        }

    previous = "2026-12-26T15:59:00Z"
    midnight = "2026-12-26T16:00:00Z"
    last_minute = "2027-01-02T15:59:00Z"
    excluded = "2027-01-02T16:00:00Z"
    calls: list[str] = []

    def request(_context: object, url: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
        parsed = urlsplit(url)
        calls.append(parsed.path)
        if parsed.path == "/api/v1/courses":
            assert parse_qs(parsed.query)["enrollment_state"] == ["active"]
            return [{"id": 23, "name": "网络"}, {"id": 42, "name": "视觉"}], {}
        assert parse_qs(parsed.query)["include[]"] == ["submission"]
        if parsed.path == "/api/v1/courses/42/assignments":
            return [assignment(10, last_minute)], {}
        assert parsed.path == "/api/v1/courses/23/assignments"
        return [
            assignment(1, previous),
            assignment(2, previous, submission={"workflow_state": "submitted"}),
            assignment(3, previous, submission={"workflow_state": "unsubmitted", "excused": True}),
            assignment(4, midnight),
            assignment(5, excluded),
            assignment(6, None),
            assignment(7, midnight, submission_types=["discussion_topic"]),
            assignment(8, midnight, is_quiz_assignment=True),
            assignment(9, midnight, submission={"workflow_state": "submitted"}),
        ], {}

    monkeypatch.setattr(api, "request", request)
    result_data = api.board_tasks(None, NOW.date())
    rows = result_data["items"]
    assert [item["id"] for item in result_data["deadlines"]] == [1, 2, 4, 5, 9, 10]
    assert "url" not in result_data["deadlines"][0]
    assert calls == [
        "/api/v1/courses",
        "/api/v1/courses/23/assignments",
        "/api/v1/courses/42/assignments",
    ]
    assert [row["id"] for row in rows] == [1, 4, 9, 10]
    assert [row["id"] for row in api.tasks(None, NOW.date(), 7)] == [4, 9, 10]

    result = CliRunResult(
        command=("board-sync",),
        status="ok",
        fetched_at=NOW.isoformat(),
        payload={"canvas": result_data},
    )
    board = _parse_canvas_todos(result, NOW, syncing=False)
    assert board.overdue_known
    assert (board.total_pending, board.overdue_count) == (3, 2)
    assert [item.id for item in board.items] == ["10", "4", "1", "9"]
    assert board.items[0].course_id == "42"
    assert board.items[-1].submitted

    def unknown_submission(
        _context: object, url: str
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        if urlsplit(url).path == "/api/v1/courses":
            return [{"id": 23, "name": "网络"}], {}
        return [assignment(11, previous, submission=None)], {}

    monkeypatch.setattr(api, "request", unknown_submission)
    assert api.board_tasks(None, NOW.date())["items"][0]["submitted"] is None


def test_unknown_submission_is_visible_but_never_counted_as_missing() -> None:
    rows = [
        {"id": i, "title": str(i), "due": "2026-12-27T12:00:00+08:00", "submitted": False}
        for i in range(14)
    ]
    rows.extend(
        [
            {"id": 14, "due": "2026-12-27T08:00:00+08:00", "submitted": None},
            {"id": 15, "due": "2026-12-27T07:30:00+08:00", "submitted": True},
        ]
    )
    result = CliRunResult(
        command=("board-sync",),
        status="ok",
        fetched_at=NOW.isoformat(),
        payload={"canvas": {"items": rows, "overdue_known": True}},
    )
    board = _parse_canvas_todos(result, NOW, syncing=False)
    assert len(board.items) == 16
    assert board.total_pending == 14
    assert board.overdue_count == 0
    assert not board.overdue_known
    unknown, done = board.items[-2:]
    assert not unknown.submission_known
    assert unknown.urgency == "low"
    assert unknown.due_label == "今天 08:00"
    assert done.submission_known and done.submitted


def test_seven_day_only_and_loading_cannot_confirm_no_overdue_work() -> None:
    seven_days = CliRunResult(
        command=("canvas", "assignments", "--next", "7d"),
        status="ok",
        fetched_at=NOW.isoformat(),
        payload={"canvas": {"items": []}},
    )
    assert not _parse_canvas_todos(seven_days, NOW, syncing=False).overdue_known
    assert not _parse_canvas_todos(None, NOW, syncing=True).overdue_known
    demo = _build_demo_canvas_todos(NOW)
    assert demo.overdue_known and all(item.submission_known for item in demo.items)
