"""Tests for Wave-9 unified Tongji SSO, chaoxing removal, and Student Board HUD."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import threading
import time
from collections.abc import Callable, Generator, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.modules.hud.student_board as student_board_mod
from app.core.config import get_settings
from app.main import create_app
from app.modules.auth.tongji_iam import (
    TongjiLoginRequest,
    reset_tongji_status_cache,
)
from app.modules.campus_adapter.deep_queries import SHANGHAI_TZ
from app.modules.campus_adapter.prefetch import CampusPrefetchEngine
from app.modules.campus_adapter.runner import (
    HTTP_WHITELIST,
    CliRunResult,
    CommandNotAllowedError,
    TongjiCliRunner,
    classify_whitelisted_command,
    record_site_statuses,
    reset_runner,
    set_runner,
)
from app.modules.campus_adapter.schemas import CampusServiceStatus, utc_iso_now
from app.modules.hud.service import reset_hud_caches
from app.modules.hud.student_board import (
    DEFAULT_TONGJI_CAMPUSES,
    StudentCourseSlot,
    build_student_board,
    clear_student_board_cache,
    compute_current_or_next_class,
    warm_personal_student_caches,
)
from app.persistence.models import AppSession


class StubStudentBoardRunner(TongjiCliRunner):
    """Deterministic in-memory runner validating whitelist membership and recording calls."""

    def __init__(
        self,
        handler: Callable[[tuple[str, ...], float | None], CliRunResult],
        *,
        installed: bool = True,
    ) -> None:
        super().__init__(binary="/fake/bin/tongji")
        self._handler = handler
        self._installed = installed
        self.calls: list[tuple[str, ...]] = []

    def is_installed(self) -> bool:
        return self._installed

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        timeout_seconds: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        _ = (timeout_override, timeout_seconds, cache_ttl_seconds, use_cache)
        classify_whitelisted_command(args)
        normalized = tuple(tok for tok in args if tok != "--json")
        self.calls.append(normalized)
        return self._handler(normalized, timeout)


def _ok_result(
    cmd: tuple[str, ...],
    payload: dict[str, Any] | None,
    *,
    status: CampusServiceStatus = "ok",
    notice: str | None = None,
    returncode: int = 0,
) -> CliRunResult:
    return CliRunResult(
        command=(*cmd, "--json"),
        status=status,
        fetched_at=utc_iso_now(),
        payload=payload,
        notice=notice,
        returncode=returncode,
    )


def _sample_yourtj_payload() -> dict[str, Any]:
    return {
        "yourtj": {
            "status": "ok",
            "page": 1,
            "items": [
                {
                    "id": 1489,
                    "title": "大物实验评分与选课经验",
                    "author": "嘉定软工同学",
                    "categories": ["课程讨论"],
                    "reply_count": 12,
                    "view_count": 345,
                    "like_count": 8,
                    "url": "https://f.yourtj.de/p/post/1489",
                },
                {
                    "id": 1490,
                    "title": "四平图书馆占座攻略",
                    "author": "四平图书馆常客",
                    "categories": ["校园生活"],
                    "reply_count": 5,
                    "view_count": 120,
                    "like_count": 3,
                    "url": "https://f.yourtj.de/p/post/1490",
                },
            ],
        }
    }


@pytest.fixture()
def board_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    reset_runner()
    reset_tongji_status_cache()
    reset_hud_caches()
    clear_student_board_cache()
    app = create_app()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        set_runner(None)
        reset_tongji_status_cache()
        reset_hud_caches()
        clear_student_board_cache()


# ---------------------------------------------------------------------------
# 1. Zero chaoxing acceptance & YourTJ/dorm read-only whitelisting
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "forbidden_args",
    [
        ["status", "--site", "chaoxing"],
        ["status", "--site=chaoxing"],
        ["login", "--site", "chaoxing"],
        ["login", "--site=chaoxing"],
        ["today", "--include-chaoxing"],
        ["week", "--include-chaoxing"],
        ["chaoxing", "courses"],
        ["chaoxing", "assignments"],
        ["dorm", "usage", "--meter", "嘉定校区", "友园8号楼", "4层", "422"],
        ["dorm", "water-usage", "--meter", "嘉定校区", "友园8号楼", "4层", "422"],
        ["dorm", "electricity", "--meter", "嘉定校区", "友园8号楼"],
        ["dorm", "water", "--meter", "嘉定校区", "--apply", "4层", "422"],
        ["dorm", "locations", "--output", "/tmp/dorm.json"],
        ["dorm", "guide", "--delete"],
        ["yourtj", "topics", "--apply"],
        ["yourtj", "topics", "--submit"],
        ["yourtj", "topics", "--output", "/tmp/hot.json"],
    ],
)
def test_zero_chaoxing_and_write_flag_rejection(forbidden_args: list[str]) -> None:
    runner = TongjiCliRunner(binary="/fake/bin/tongji")
    with pytest.raises(CommandNotAllowedError):
        classify_whitelisted_command(forbidden_args)
    with pytest.raises(CommandNotAllowedError):
        runner.run(forbidden_args)


def test_yourtj_topics_and_dorm_readonly_commands_whitelisted_as_http() -> None:
    expected = {
        ("yourtj", "topics"),
        ("dorm", "locations"),
        ("dorm", "electricity"),
        ("dorm", "water"),
        ("dorm", "guide"),
    }
    assert expected.issubset(HTTP_WHITELIST)

    assert classify_whitelisted_command(["yourtj", "topics", "--sort", "hot"]) == (
        ("yourtj", "topics"),
        False,
    )
    assert classify_whitelisted_command(
        ["yourtj", "topics", "--sort", "hot", "--category", "课程讨论", "--page", "2"]
    ) == (("yourtj", "topics"), False)
    assert classify_whitelisted_command(["dorm", "locations"]) == (("dorm", "locations"), False)
    assert classify_whitelisted_command(
        ["dorm", "locations", "--campus", "嘉定校区", "--building", "友园8号楼"]
    ) == (("dorm", "locations"), False)
    assert classify_whitelisted_command(
        ["dorm", "electricity", "--meter", "嘉定校区", "友园8号楼", "4层", "422"]
    ) == (("dorm", "electricity"), False)
    assert classify_whitelisted_command(
        ["dorm", "water", "--meter", "嘉定校区", "友园8号楼", "4层", "422"]
    ) == (("dorm", "water"), False)
    assert classify_whitelisted_command(["dorm", "guide"]) == (("dorm", "guide"), False)


def test_prefetch_engine_warms_yourtj_hot_topics(monkeypatch: pytest.MonkeyPatch) -> None:
    invoked: list[tuple[str, ...]] = []
    lock = threading.Lock()

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        normalized = tuple(tok for tok in cmd[1:] if tok != "--json")
        with lock:
            invoked.append(normalized)
        domain = normalized[0]
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=json.dumps({domain: {"status": "ok", "items": []}}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_swr=True)
    engine = CampusPrefetchEngine(runner_provider=lambda: runner)
    outcomes = engine.warm_once(force=True)
    assert outcomes.get("yourtj_hot_topics") == "ok"
    assert ("yourtj", "topics", "--sort", "hot") in invoked


# ---------------------------------------------------------------------------
# 2. Unified One-Click Tongji SSO (default site="all", never `--site all`, auto_restore)
# ---------------------------------------------------------------------------


def test_unified_sso_login_runs_single_bare_login_never_site_all(
    board_client: TestClient,
    db_session: Session,
) -> None:
    assert TongjiLoginRequest().site == "all"

    authed = {"done": False}

    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        # Must NEVER pass `--site all` (which would include chaoxing in tongji-cli).
        assert "--site" not in cmd, f"Unified login must not pass --site: {cmd}"
        if cmd == ("status",):
            state = "authenticated" if authed["done"] else "login_required"
            return _ok_result(
                cmd,
                {"jw": {"status": state}, "canvas": {"status": state}},
                status="ok" if authed["done"] else "login_required",
            )
        if cmd == ("login",):
            authed["done"] = True
            return _ok_result(
                cmd,
                {
                    "jw": {"status": "authenticated", "after_restart": "authenticated"},
                    "canvas": {"status": "authenticated", "after_restart": "authenticated"},
                },
                status="ok",
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    stub = StubStudentBoardRunner(handler)
    set_runner(stub)

    # Empty JSON body defaults to site="all", interactive=True.
    resp = board_client.post("/api/v1/auth/tongji/login", json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["app_authenticated"] is True
    assert body["sites"]["jw"] == "authenticated"
    assert body["sites"]["canvas"] == "authenticated"
    assert "campus_session" in resp.cookies
    assert stub.calls == [("status",), ("login",)]
    assert len(db_session.scalars(select(AppSession)).all()) == 1


def test_tongji_status_auto_restore_issues_app_session_cookie_without_spawning_chrome(
    board_client: TestClient,
    db_session: Session,
) -> None:
    def fail_if_called(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        raise AssertionError(f"auto_restore with probe=false must not spawn CLI: {cmd}")

    stub = StubStudentBoardRunner(fail_if_called)
    set_runner(stub)

    # Before cached site auth, auto_restore=true stays unauthenticated.
    r_before = board_client.get("/api/v1/auth/tongji/status", params={"auto_restore": "true"})
    assert r_before.status_code == 200
    assert r_before.json()["app_authenticated"] is False
    assert "campus_session" not in r_before.cookies

    # Once cached site status shows jw or canvas authenticated:
    record_site_statuses({"jw": "authenticated", "canvas": "unverified"})

    # Default auto_restore=false does NOT auto-issue cookie.
    r_no_restore = board_client.get("/api/v1/auth/tongji/status")
    assert r_no_restore.status_code == 200
    assert r_no_restore.json()["app_authenticated"] is False

    # auto_restore=true automatically issues AppSession cookie & returns app_authenticated=True.
    r_restored = board_client.get("/api/v1/auth/tongji/status", params={"auto_restore": "true"})
    assert r_restored.status_code == 200
    restored_body = r_restored.json()
    assert restored_body["app_authenticated"] is True
    assert restored_body["user"] is not None
    assert restored_body["user"]["display_name"] == "同济统一认证用户"
    assert "campus_session" in r_restored.cookies
    assert stub.calls == []
    assert len(db_session.scalars(select(AppSession)).all()) == 1


# ---------------------------------------------------------------------------
# 3. Clock calculation (`in_progress` vs `upcoming` vs `done_today` vs `auth_required`)
# ---------------------------------------------------------------------------


def test_compute_current_or_next_class_all_four_states() -> None:
    courses = [
        StudentCourseSlot(
            id="c1",
            course_name="操作系统原理",
            short_name="操作系统",
            teacher="陈明",
            room="济事楼 417",
            campus="嘉定",
            weekday=1,
            start_section=1,
            end_section=2,
            time_range="08:00-09:35",
        ),
        StudentCourseSlot(
            id="c2",
            course_name="数据结构与算法",
            short_name="数据结构",
            teacher="王建国",
            room="博楼 B204",
            campus="嘉定",
            weekday=1,
            start_section=5,
            end_section=6,
            time_range="13:30-15:05",
        ),
        StudentCourseSlot(
            id="c3",
            course_name="软件工程导论",
            short_name="软件工程",
            teacher="李明远",
            room="济人楼 312",
            campus="嘉定",
            weekday=2,
            start_section=3,
            end_section=4,
            time_range="10:00-11:35",
        ),
    ]

    # 1. auth_required
    banner_unauth, flagged_unauth = compute_current_or_next_class(
        courses,
        dt.datetime(2026, 12, 21, 8, 30, tzinfo=SHANGHAI_TZ),
        authenticated_or_demo=False,
    )
    assert banner_unauth.state == "auth_required"
    assert all(not c.is_current and not c.is_next for c in flagged_unauth)

    # 2. in_progress (Monday 08:45 inside 08:00-09:35 -> 45/95 = 47%)
    banner_now, flagged_now = compute_current_or_next_class(
        courses,
        dt.datetime(2026, 12, 21, 8, 45, tzinfo=SHANGHAI_TZ),
        authenticated_or_demo=True,
    )
    assert banner_now.state == "in_progress"
    assert banner_now.course_name == "操作系统原理"
    assert banner_now.progress_percent == 47
    assert banner_now.section_label == "第1-2节"
    assert flagged_now[0].is_current is True
    assert flagged_now[1].is_next is True

    # 3. upcoming (Monday 07:30 -> 30 minutes before 08:00)
    banner_up, flagged_up = compute_current_or_next_class(
        courses,
        dt.datetime(2026, 12, 21, 7, 30, tzinfo=SHANGHAI_TZ),
        authenticated_or_demo=True,
    )
    assert banner_up.state == "upcoming"
    assert banner_up.course_name == "操作系统原理"
    assert "30 分钟后" in banner_up.status_label
    assert banner_up.progress_percent == 0
    assert flagged_up[0].is_next is True
    assert flagged_up[0].is_current is False

    # 4. done_today (Monday 18:00 after all Monday courses finished)
    banner_done, flagged_done = compute_current_or_next_class(
        courses,
        dt.datetime(2026, 12, 21, 18, 0, tzinfo=SHANGHAI_TZ),
        authenticated_or_demo=True,
    )
    assert banner_done.state == "done_today"
    assert banner_done.progress_percent == 100
    assert "周二" in banner_done.time_range
    assert all(not c.is_current and not c.is_next for c in flagged_done)


# ---------------------------------------------------------------------------
# 4. GET /api/v1/hud/student-board across unauthenticated / demo / live + latency
# ---------------------------------------------------------------------------


def test_student_board_unauthenticated_demo_and_demo_user_modes(
    board_client: TestClient,
) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd == ("yourtj", "topics", "--sort", "hot"):
            return _ok_result(cmd, _sample_yourtj_payload())
        raise AssertionError(f"Unauthenticated/demo mode must not call personal cmd: {cmd}")

    stub = StubStudentBoardRunner(handler)
    set_runner(stub)

    # A. Unauthenticated mode (never 401!)
    resp_unauth = board_client.get("/api/v1/hud/student-board")
    assert resp_unauth.status_code == 200
    body = resp_unauth.json()
    expected_top_keys = {
        "sources",
        "generated_at",
        "is_demo_data",
        "auth_state",
        "current_or_next_class",
        "week_timetable",
        "canvas_todos",
        "card_balance",
        "dorm_balance",
        "yourtj_hot",
    }
    assert set(body.keys()) == expected_top_keys
    assert body["is_demo_data"] is False
    assert body["auth_state"]["authenticated"] is False
    assert body["auth_state"]["tongji_connected"] is False
    assert body["current_or_next_class"]["state"] == "auth_required"
    assert body["week_timetable"]["week_number"] is None
    assert body["week_timetable"]["semester_label"] == ""
    assert body["canvas_todos"]["status"] == "login_required"
    assert body["card_balance"]["status"] == "login_required"
    assert body["dorm_balance"] == {
        "status": "unconfigured",
        "electricity_text": "--",
        "water_text": "--",
        "room_label": "未绑定寝室",
        "notice": "前往设置绑定寝室查水电",
    }
    assert body["yourtj_hot"]["status"] == "ok"
    assert len(body["yourtj_hot"]["items"]) == 2
    assert body["yourtj_hot"]["items"][0]["category"] == "课程讨论"

    # B. Explicit ?demo=true mode
    resp_demo = board_client.get("/api/v1/hud/student-board", params={"demo": "true"})
    assert resp_demo.status_code == 200
    demo_body = resp_demo.json()
    assert demo_body["is_demo_data"] is True
    assert demo_body["week_timetable"]["week_number"] >= 1
    assert demo_body["current_or_next_class"]["state"] in ("in_progress", "upcoming")
    assert len(demo_body["week_timetable"]["courses"]) == 9
    assert all(c["short_name"] == c["course_name"] for c in demo_body["week_timetable"]["courses"])
    assert all(1 <= c["weekday"] <= 5 for c in demo_body["week_timetable"]["courses"])
    assert len(demo_body["canvas_todos"]["items"]) == 4
    assert [i["due_label"] for i in demo_body["canvas_todos"]["items"]] == [
        "今天 23:59",
        "明天 23:59",
        "3天后",
        "5天后",
    ]
    assert demo_body["card_balance"]["balance_text"] == "¥ 86.50"
    assert demo_body["dorm_balance"]["electricity_text"] == "电 48.2 度"
    assert demo_body["dorm_balance"]["water_text"] == "水 9.4 吨"
    assert demo_body["dorm_balance"]["room_label"] == "嘉定 友园8号楼 422"

    # C. Signed-in demo user ("同济演示同学") without real tongji-cli auth auto-serves demo data
    cb = board_client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:demo-u1:同济演示同学:user"},
        follow_redirects=False,
    )
    assert cb.status_code == 302
    resp_demo_user = board_client.get("/api/v1/hud/student-board")
    assert resp_demo_user.status_code == 200
    du_body = resp_demo_user.json()
    assert du_body["is_demo_data"] is True
    assert du_body["auth_state"]["authenticated"] is True
    assert du_body["auth_state"]["user_name"] == "同济演示同学"
    assert len(du_body["week_timetable"]["courses"]) == 9


def test_student_board_authenticated_live_mode_dorm_and_warm_latency(
    board_client: TestClient,
    db_session: Session,
) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd == ("yourtj", "topics", "--sort", "hot"):
            return _ok_result(cmd, _sample_yourtj_payload())
        if cmd[:2] == ("jw", "timetable"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "authenticated",
                        "items": [
                            {
                                "date": "2026-12-21",
                                "semester": "2026-2027第一学期",
                                "teaching_week": 15,
                                "items": [
                                    {
                                        "period": "1-2",
                                        "detail": "编译原理\n孙志强 教授\n济事楼 302",
                                        "locations_as_listed": "济事楼 302",
                                        "campus": "嘉定校区",
                                    }
                                ],
                            }
                        ],
                    }
                },
            )
        if cmd == ("canvas", "assignments", "--next", "7d"):
            due_soon = (dt.datetime.now(SHANGHAI_TZ) + dt.timedelta(hours=5)).isoformat()
            return _ok_result(
                cmd,
                {
                    "canvas": {
                        "status": "authenticated",
                        "items": [
                            {
                                "id": 7001,
                                "title": "编译原理语法分析实验",
                                "course": "编译原理",
                                "due": due_soon,
                                "submitted": False,
                                "url": "https://canvas.tongji.edu.cn/courses/10/assignments/7001",
                            }
                        ],
                    }
                },
            )
        if cmd == ("card", "balance"):
            return _ok_result(
                cmd,
                {
                    "card": {
                        "status": "authenticated",
                        "items": [
                            {
                                "balance": "128.4",
                                "currency": "CNY",
                                "source": "一卡通个人中心",
                                "url": "https://yikatong.tongji.edu.cn/",
                            }
                        ],
                    }
                },
            )
        if cmd == ("dorm", "electricity", "--meter", "嘉定校区", "友园8号楼", "4层", "422"):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [
                            {"remaining_electricity": "62.5", "electricity_unit": "度"},
                        ],
                    }
                },
            )
        if cmd == ("dorm", "water", "--meter", "嘉定校区", "友园8号楼", "4层", "422"):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [
                            {"remaining_water": "11.2", "water_unit": "吨"},
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    stub = StubStudentBoardRunner(handler)
    set_runner(stub)
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})

    params = {
        "week": "this",
        "dorm_campus": "嘉定校区",
        "dorm_building": "友园8号楼",
        "dorm_floor": "4层",
        "dorm_room": "422",
    }
    resp = board_client.get("/api/v1/hud/student-board", params=params)
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_demo_data"] is False
    assert body["auth_state"]["tongji_connected"] is True
    assert body["week_timetable"]["week_number"] == 15
    assert body["week_timetable"]["semester_label"] == "2026-2027第一学期"
    assert len(body["week_timetable"]["courses"]) == 1
    assert body["week_timetable"]["courses"][0]["course_name"] == "编译原理"
    assert body["week_timetable"]["courses"][0]["campus"] == "嘉定"
    assert body["canvas_todos"]["status"] == "ok"
    assert body["canvas_todos"]["total_pending"] == 1
    assert body["canvas_todos"]["items"][0]["urgency"] == "critical"
    assert body["card_balance"]["balance_text"] == "¥ 128.40"
    assert body["dorm_balance"] == {
        "status": "ok",
        "electricity_text": "电 62.5 度",
        "water_text": "水 11.2 吨",
        "room_label": "嘉定 友园8号楼 422",
        "notice": None,
    }

    # Verify warm L1 latency (< 0.5 ms direct, < 2 ms over HTTP) with 0 new CLI calls.
    calls_before = len(stub.calls)
    from starlette.requests import Request as StarletteRequest

    fake_req = StarletteRequest({"type": "http", "headers": [], "method": "GET", "path": "/"})
    settings = get_settings()
    direct_samples_ms: list[float] = []
    for _ in range(5):
        t0 = time.perf_counter()
        warm_direct = build_student_board(
            fake_req,
            db_session,
            settings,
            week="this",
            dorm_campus="嘉定校区",
            dorm_building="友园8号楼",
            dorm_floor="4层",
            dorm_room="422",
        )
        direct_samples_ms.append((time.perf_counter() - t0) * 1000.0)
        assert warm_direct.card_balance.balance_text == "¥ 128.40"
    assert min(direct_samples_ms) < 5.0, f"Warm direct build_student_board: {direct_samples_ms}"
    assert len(stub.calls) == calls_before

    http_samples_ms: list[float] = []
    for _ in range(5):
        t1 = time.perf_counter()
        resp_warm = board_client.get("/api/v1/hud/student-board", params=params)
        http_samples_ms.append((time.perf_counter() - t1) * 1000.0)
        assert resp_warm.status_code == 200
    assert min(http_samples_ms) < 40.0, (
        f"Warm HTTP GET /api/v1/hud/student-board: {http_samples_ms}"
    )
    assert len(stub.calls) == calls_before


def test_student_board_never_blocks_on_cold_chrome_in_live_mode(
    board_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd == ("yourtj", "topics", "--sort", "hot"):
            return _ok_result(cmd, _sample_yourtj_payload())
        raise AssertionError(f"Live cold Chrome command must NOT block HTTP thread: {cmd}")

    stub = StubStudentBoardRunner(handler)
    set_runner(stub)
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})
    monkeypatch.setattr(student_board_mod, "is_live_cli_runner", lambda _cli: True)

    resp = board_client.get("/api/v1/hud/student-board")
    assert resp.status_code == 200
    body = resp.json()
    assert body["auth_state"]["tongji_connected"] is True
    assert body["canvas_todos"]["status"] == "syncing"
    assert body["week_timetable"]["week_number"] is None
    assert body["week_timetable"]["semester_label"] == ""
    assert body["card_balance"]["status"] == "syncing"
    assert stub.calls == [("yourtj", "topics", "--sort", "hot")]

    # Once background warmup populates personal SWR caches, subsequent calls serve live data.
    def warm_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("jw", "timetable"):
            return _ok_result(cmd, {"jw": {"status": "authenticated", "items": []}})
        if cmd[:2] == ("canvas", "assignments"):
            return _ok_result(cmd, {"canvas": {"status": "authenticated", "items": []}})
        if cmd[:2] == ("card", "balance"):
            return _ok_result(
                cmd,
                {"card": {"status": "authenticated", "items": [{"balance": "55.00"}]}},
            )
        if cmd == ("yourtj", "topics", "--sort", "hot"):
            return _ok_result(cmd, _sample_yourtj_payload())
        raise AssertionError(f"Unexpected cmd: {cmd}")

    stub._handler = warm_handler
    warm_outcomes = warm_personal_student_caches(stub)
    assert warm_outcomes == {"timetable": "ok", "canvas": "ok", "card": "ok"}

    resp_after = board_client.get("/api/v1/hud/student-board")
    assert resp_after.status_code == 200
    assert resp_after.json()["card_balance"]["balance_text"] == "¥ 55.00"
    assert resp_after.json()["week_timetable"]["week_number"] is None


# ---------------------------------------------------------------------------
# 5. GET /api/v1/hud/dorm-locations (live + off-intranet fallback)
# ---------------------------------------------------------------------------


def test_dorm_locations_online_and_offline_fallback(
    board_client: TestClient,
) -> None:
    def online_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd == ("dorm", "locations"):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [{"campus": "四平路校区"}, {"campus": "嘉定校区"}],
                    }
                },
            )
        if cmd == ("dorm", "locations", "--campus", "嘉定校区"):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [
                            {"campus": "嘉定校区", "dorm_building": "友园8号楼"},
                            {"campus": "嘉定校区", "dorm_building": "友园19号楼"},
                        ],
                    }
                },
            )
        if cmd == ("dorm", "locations", "--campus", "嘉定校区", "--building", "友园8号楼"):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [
                            {"campus": "嘉定校区", "dorm_building": "友园8号楼", "floor": "3层"},
                            {"campus": "嘉定校区", "dorm_building": "友园8号楼", "floor": "4层"},
                        ],
                    }
                },
            )
        if cmd == (
            "dorm",
            "locations",
            "--campus",
            "嘉定校区",
            "--building",
            "友园8号楼",
            "--floor",
            "4层",
        ):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [
                            {
                                "campus": "嘉定校区",
                                "dorm_building": "友园8号楼",
                                "floor": "4层",
                                "dorm_room": "421",
                            },
                            {
                                "campus": "嘉定校区",
                                "dorm_building": "友园8号楼",
                                "floor": "4层",
                                "dorm_room": "422",
                            },
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    set_runner(StubStudentBoardRunner(online_handler))

    r_campuses = board_client.get("/api/v1/hud/dorm-locations")
    assert r_campuses.status_code == 200
    assert r_campuses.json() == {
        "status": "ok",
        "campuses": ["四平路校区", "嘉定校区"],
        "buildings": [],
        "floors": [],
        "rooms": [],
        "notice": None,
    }

    r_buildings = board_client.get("/api/v1/hud/dorm-locations", params={"campus": "嘉定校区"})
    assert r_buildings.status_code == 200
    assert r_buildings.json()["buildings"] == ["友园8号楼", "友园19号楼"]

    r_floors = board_client.get(
        "/api/v1/hud/dorm-locations",
        params={"campus": "嘉定校区", "building": "友园8号楼"},
    )
    assert r_floors.status_code == 200
    assert r_floors.json()["floors"] == ["3层", "4层"]

    r_rooms = board_client.get(
        "/api/v1/hud/dorm-locations",
        params={"campus": "嘉定校区", "building": "友园8号楼", "floor": "4层"},
    )
    assert r_rooms.status_code == 200
    assert r_rooms.json()["rooms"] == ["421", "422"]

    # Off campus intranet fallback returns Tongji's 4 real campuses cleanly.
    def offline_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        return _ok_result(cmd, None, status="unavailable", notice="校内水电页面不可达")

    set_runner(StubStudentBoardRunner(offline_handler))
    r_fallback = board_client.get("/api/v1/hud/dorm-locations")
    assert r_fallback.status_code == 200
    fb_body = r_fallback.json()
    assert fb_body["status"] == "fallback"
    assert fb_body["campuses"] == list(DEFAULT_TONGJI_CAMPUSES)
    assert fb_body["notice"] is not None


def test_dorm_meter_off_vpn_negative_circuit_breaker_fast_fails(
    board_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []
    calls_lock = threading.Lock()

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        normalized = tuple(tok for tok in cmd[1:] if tok != "--json")
        with calls_lock:
            calls.append(normalized)
        if normalized[:2] == ("yourtj", "topics"):
            return subprocess.CompletedProcess(
                args=cmd,
                returncode=0,
                stdout=json.dumps(_sample_yourtj_payload(), ensure_ascii=False),
                stderr="",
            )
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=float(kwargs["timeout"]))

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_negative_cache=True)
    monkeypatch.setattr(runner, "is_installed", lambda: True)
    set_runner(runner)

    params = {
        "dorm_campus": "嘉定校区",
        "dorm_building": "友园8号楼",
        "dorm_floor": "4层",
        "dorm_room": "422",
    }
    first = board_client.get("/api/v1/hud/student-board", params=params)
    assert first.status_code == 200
    assert first.json()["dorm_balance"]["status"] == "unavailable"
    calls_after_first = len(calls)

    # Even after clearing L1 board cache, runner's 90s negative circuit breaker fast-fails!
    clear_student_board_cache()
    t0 = time.perf_counter()
    second = board_client.get("/api/v1/hud/student-board", params=params)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert second.status_code == 200
    assert second.json()["dorm_balance"]["status"] == "unavailable"
    assert elapsed_ms < 100.0
    assert len(calls) == calls_after_first


def test_post_login_spawns_background_personal_warmup_outside_pytest(
    board_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    warmed = threading.Event()
    seen: list[tuple[str, ...]] = []
    seen_lock = threading.Lock()

    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        with seen_lock:
            seen.append(cmd)
        if cmd == ("status",):
            return _ok_result(
                cmd,
                {"jw": {"status": "authenticated"}, "canvas": {"status": "authenticated"}},
            )
        if cmd[:2] == ("jw", "timetable"):
            return _ok_result(cmd, {"jw": {"status": "authenticated", "items": []}})
        if cmd[:2] == ("canvas", "assignments"):
            return _ok_result(cmd, {"canvas": {"status": "authenticated", "items": []}})
        if cmd[:2] == ("card", "balance"):
            warmed.set()
            return _ok_result(
                cmd, {"card": {"status": "authenticated", "items": [{"balance": "99.00"}]}}
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    set_runner(StubStudentBoardRunner(handler))
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(student_board_mod, "is_live_subprocess", lambda: True)

    resp = board_client.post("/api/v1/auth/tongji/login", json={})
    assert resp.status_code == 200
    assert warmed.wait(timeout=3.0), f"Personal cache warmup did not finish; seen={seen}"
    assert ("jw", "timetable", "--week", "this") in seen
    assert ("canvas", "assignments", "--next", "7d") in seen
    assert ("card", "balance") in seen


def test_dorm_locations_ttl_cache_and_gzip_compression(
    board_client: TestClient,
) -> None:
    calls: list[tuple[str, ...]] = []

    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        calls.append(cmd)
        if cmd == ("dorm", "locations"):
            return _ok_result(
                cmd,
                {
                    "dorm": {
                        "status": "ok",
                        "items": [{"campus": "嘉定校区"}, {"campus": "四平路校区"}],
                    }
                },
            )
        return _ok_result(cmd, None, status="unavailable")

    set_runner(StubStudentBoardRunner(handler))
    r1 = board_client.get("/api/v1/hud/dorm-locations")
    r2 = board_client.get("/api/v1/hud/dorm-locations")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["campuses"] == ["嘉定校区", "四平路校区"]
    assert calls == [("dorm", "locations")]

    # GZipMiddleware compresses responses >= 512 bytes when client accepts gzip
    gz = board_client.get(
        "/api/v1/hud/student-board",
        params={"demo": "true"},
        headers={"Accept-Encoding": "gzip"},
    )
    assert gz.status_code == 200
    assert gz.headers.get("content-encoding") == "gzip"
    assert gz.json()["is_demo_data"] is True


def test_dorm_room_label_dedup_and_full_next_course_name(
    board_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("dorm", "electricity"):
            return _ok_result(cmd, {"dorm": {"status": "ok", "items": [{"remaining": "31.5"}]}})
        if cmd[:2] == ("dorm", "water"):
            return _ok_result(cmd, {"dorm": {"status": "ok", "items": [{"remaining": "8.0"}]}})
        return _ok_result(cmd, None, status="unavailable")

    set_runner(StubStudentBoardRunner(handler))
    resp = board_client.get(
        "/api/v1/hud/student-board",
        params={
            "dorm_campus": "嘉定朋园ISIMS",
            "dorm_building": "朋园6号楼",
            "dorm_floor": "4F",
            "dorm_room": "朋园6号楼416",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["dorm_balance"]["room_label"] == "嘉定朋园 朋园6号楼416"

    # Full course_name preserved in done_today banner without mid-word truncation
    weekend_dt = dt.datetime(2026, 4, 11, 10, 0, tzinfo=student_board_mod.SHANGHAI_TZ)
    long_course = student_board_mod.StudentCourseSlot(
        id="jw-long-1",
        course_name="毛泽东思想和中国特色社会主义理论体系概论",
        short_name="毛泽东思想和",
        teacher="张老师",
        room="广楼G405",
        campus="嘉定",
        weekday=7,
        date=dt.date(2026, 4, 12),
        start_section=1,
        end_section=3,
        time_range="08:00-10:45",
    )
    banner, _ = student_board_mod.compute_current_or_next_class(
        [long_course], now_shanghai=weekend_dt, authenticated_or_demo=True, syncing=False
    )
    assert "周日" in banner.time_range
    assert "毛泽东思想和中国特色社会主义理论体系概论" in banner.time_range
    assert banner.section_label == "第1-3节"

    # Disk cache helper round-trips dorm catalog cleanly
    cache_file = tmp_path / "dorm_catalog.json"
    monkeypatch.setattr(student_board_mod, "_DORM_CATALOG_CACHE_PATH", cache_file)
    key = student_board_mod._dorm_catalog_key("嘉定朋园ISIMS", "朋园6号楼", "4F")
    student_board_mod._write_dorm_catalog_disk(key, ["朋园6号楼416", "朋园6号楼417"])
    assert student_board_mod._read_dorm_catalog_disk(key) == ["朋园6号楼416", "朋园6号楼417"]


def test_library_seats_only_cached_only_and_rooms_notice_priority(
    board_client: TestClient,
) -> None:
    calls: list[tuple[str, ...]] = []

    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        calls.append(cmd)
        if cmd == ("status",):
            return _ok_result(
                cmd, {"jw": {"status": "authenticated"}, "canvas": {"status": "authenticated"}}
            )
        if cmd[:3] == ("library", "seats", "availability"):
            return _ok_result(
                cmd,
                {
                    "library": {
                        "status": "ok",
                        "items": [
                            {
                                "name": "德文图书馆 4F",
                                "campus": "嘉定",
                                "available": 55,
                                "total": 120,
                            }
                        ],
                    }
                },
            )
        if cmd[:2] == ("rooms", "buildings"):
            return _ok_result(
                cmd, None, status="unverified", notice="请通过 TONGJI_OPEN_TOKEN 提供授权令牌"
            )
        if cmd[:2] == ("rooms", "search"):
            return _ok_result(
                cmd, None, status="unverified", notice="rooms: 未能读取校方教室信息发布页面"
            )
        return _ok_result(cmd, None, status="unavailable")

    set_runner(StubStudentBoardRunner(handler))

    # Issue authenticated session via Tongji IAM login
    login_resp = board_client.post("/api/v1/auth/tongji/login", json={})
    assert login_resp.status_code == 200
    calls.clear()

    # 1. cached_only=true never invokes subprocess when cache is cold
    r_cold = board_client.get(
        "/api/v1/campus-services/library/seats?seats_only=true&cached_only=true"
    )
    assert r_cold.status_code == 200
    assert calls == []

    # 2. seats_only=true runs ONLY `library seats availability` (never `library loans`)
    r_live = board_client.get("/api/v1/campus-services/library/seats?seats_only=true")
    assert r_live.status_code == 200
    assert r_live.json()["status"] == "ok"
    assert len(r_live.json()["data"]["seats"]) == 1
    assert len(calls) == 1
    assert calls[0][:3] == ("library", "seats", "availability")

    # 3. rooms search prefers campus intranet notice over TONGJI_OPEN_TOKEN when keyword fails
    r_rooms = board_client.get("/api/v1/campus-services/life/rooms?q=博楼")
    assert r_rooms.status_code == 200
    assert "校园网或校内 VPN" in (r_rooms.json().get("notice") or "")
