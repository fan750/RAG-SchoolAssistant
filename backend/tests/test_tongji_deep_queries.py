"""Tests for Wave 2 DES-12 Tongji deep campus queries, router, and runner hardening."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from collections.abc import Callable, Generator, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.main import create_app
from app.modules.campus_adapter.deep_queries import (
    BUS_NEXT_TIMEOUT_SECONDS,
    SHANGHAI_TZ,
    build_week_digest,
    explore_courses,
    fetch_rooms_info,
    fetch_shuttle_info,
    fetch_sports_info,
    infer_campus,
    route_deep_tongji_tools,
)
from app.modules.campus_adapter.deep_router import router as deep_router
from app.modules.campus_adapter.runner import (
    BROWSER_WHITELIST,
    HTTP_WHITELIST,
    CliRunResult,
    CommandNotAllowedError,
    TongjiCliRunner,
    classify_whitelisted_command,
    set_runner,
)
from app.modules.campus_adapter.schemas import (
    YOURTJ_COMMUNITY_NOTICE,
    CampusServiceStatus,
    utc_iso_now,
)


class RecordingStubRunner(TongjiCliRunner):
    """In-memory TongjiCliRunner validating whitelist and recording timeout overrides."""

    def __init__(
        self,
        handler: Callable[[tuple[str, ...], float | None], CliRunResult],
    ) -> None:
        super().__init__(binary="/fake/bin/tongji")
        self._handler = handler
        self.calls: list[tuple[tuple[str, ...], float | None]] = []

    def is_installed(self) -> bool:
        return True

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        _ = (cache_ttl_seconds, use_cache)
        classify_whitelisted_command(args)
        normalized = tuple(tok for tok in args if tok != "--json")
        resolved_timeout = timeout_override if timeout_override is not None else timeout
        self.calls.append((normalized, resolved_timeout))
        return self._handler(normalized, resolved_timeout)


def _make_result(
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


@pytest.fixture()
def deep_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    app = create_app()
    app.include_router(deep_router)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        set_runner(None)


def _login_mock_user(client: TestClient) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:2250999:同济同学:user"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert "campus_session" in resp.cookies


# ---------------------------------------------------------------------------
# 1. Runner whitelist expansion, timeout_override, and UNF-04 security hardening
# ---------------------------------------------------------------------------


def test_runner_whitelist_includes_deep_public_commands_and_moves_bus_shuttle_to_http() -> None:
    expected_http = {
        ("bus", "shuttle"),
        ("rooms", "buildings"),
        ("rooms", "search"),
        ("rooms", "status"),
        ("rooms", "list"),
        ("sports", "hours"),
        ("sports", "venues"),
        ("yourtj", "pk"),
    }
    assert expected_http.issubset(HTTP_WHITELIST)
    assert ("bus", "shuttle") not in BROWSER_WHITELIST
    assert ("bus", "next") in BROWSER_WHITELIST

    assert classify_whitelisted_command(["bus", "shuttle", "--line", "14"]) == (
        ("bus", "shuttle"),
        False,
    )
    assert classify_whitelisted_command(["bus", "next", "--from", "嘉定", "--to", "四平"]) == (
        ("bus", "next"),
        True,
    )
    assert classify_whitelisted_command(["rooms", "buildings", "--campus", "四平"]) == (
        ("rooms", "buildings"),
        False,
    )
    assert classify_whitelisted_command(["rooms", "search", "南楼"]) == (("rooms", "search"), False)
    assert classify_whitelisted_command(["rooms", "status", "南楼101"]) == (
        ("rooms", "status"),
        False,
    )
    assert classify_whitelisted_command(["rooms", "list", "--building", "01"]) == (
        ("rooms", "list"),
        False,
    )
    assert classify_whitelisted_command(["sports", "hours"]) == (("sports", "hours"), False)
    assert classify_whitelisted_command(["sports", "venues"]) == (("sports", "venues"), False)
    assert classify_whitelisted_command(["yourtj", "pk", "search", "--name", "算法"]) == (
        ("yourtj", "pk"),
        False,
    )
    assert classify_whitelisted_command(["yourtj", "pk", "terms"]) == (("yourtj", "pk"), False)


@pytest.mark.parametrize(
    "forbidden_args",
    [
        [
            "sports",
            "reserve",
            "--venue",
            "网球场",
            "--date",
            "2026-12-26",
            "--field",
            "1号",
            "--time",
            "10:00-11:00",
        ],
        ["sports", "orders"],
        ["sports", "slots", "--venue", "网球场", "--date", "2026-12-26"],
        ["rooms", "schedule", "--room", "101"],
        ["yourtj", "pk"],
        ["yourtj", "pk", "delete"],
        ["login", "--password", "secret"],
        ["login", "--passwd=secret"],
        ["login", "-p", "secret"],
        ["status", "--cookie", "JSESSIONID=abc"],
        ["rooms", "buildings", "--token", "secret-open-token"],
        ["today", ";rm -rf /"],
        ["rooms", "search", "南楼 | cat /etc/passwd"],
        ["rooms", "search", "南楼 && whoami"],
        ["rooms", "search", "`id`"],
        ["rooms", "search", "$(whoami)"],
        ["rooms", "search", "南楼\nrm -rf /"],
        ["rooms", "search", "南楼\rid"],
    ],
)
def test_runner_rejects_write_commands_credential_flags_and_shell_metacharacters(
    forbidden_args: list[str],
) -> None:
    runner = TongjiCliRunner(binary="/fake/bin/tongji")
    with pytest.raises(CommandNotAllowedError):
        classify_whitelisted_command(forbidden_args)
    with pytest.raises(CommandNotAllowedError):
        runner.run(forbidden_args)


def test_runner_honors_timeout_override_for_browser_commands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed_timeouts: list[float] = []

    def fake_subprocess_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        observed_timeouts.append(float(kwargs["timeout"]))
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=json.dumps({"bus": {"status": "ok", "items": []}}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", browser_timeout=25.0)
    res = runner.run(
        ["bus", "next", "--from", "嘉定", "--to", "四平"],
        timeout_override=6.0,
    )
    assert res.status == "ok"
    assert observed_timeouts == [6.0]


# ---------------------------------------------------------------------------
# 2. Week digest: campus inference, cross-campus detection, urgency bucketing
# ---------------------------------------------------------------------------


def test_infer_campus_from_buildings_and_keywords() -> None:
    assert infer_campus("南楼201") == "四平"
    assert infer_campus("中法中心B101") == "四平"
    assert infer_campus("济事楼417") == "嘉定"
    assert infer_campus("博楼B204") == "嘉定"
    assert infer_campus("彰武路校区东大楼") == "彰武"
    assert infer_campus("沪西教学楼302") == "沪西"
    assert infer_campus("线上腾讯会议") == "未知"
    assert infer_campus("301教室", explicit_campus="嘉定校区") == "嘉定"


def test_build_week_digest_cross_campus_urgency_free_blocks_and_partial_tolerance() -> None:
    ref_now = dt.datetime(2026, 12, 21, 9, 0, tzinfo=SHANGHAI_TZ)  # Monday 09:00

    week_payload: dict[str, Any] = {
        "jw": {"status": "authenticated"},
        "canvas": {"status": "authenticated"},
        "week": {
            "status": "ok",
            "items": [
                {
                    "date": "2026-12-21",  # Monday: back-to-back 四平 -> 嘉定 cross-campus!
                    "classes": [
                        {
                            "period": "1-2节",
                            "detail": "高等数学\n王教授\n南楼201",
                        },
                        {
                            "period": "3-4",
                            "detail": "操作系统",
                            "locations_as_listed": "济事楼417",
                            "teacher": "李老师",
                        },
                    ],
                    "assignments": [
                        {
                            "title": "高数习题集",
                            "course": "高等数学",
                            "due": "2026-12-21T21:00:00+08:00",  # +12h -> critical
                            "submitted": False,
                        }
                    ],
                },
                {
                    # Wednesday: same campus (四平), no warning; +48h high ddl
                    "date": "2026-12-23",
                    "classes": [
                        {
                            "name": "计算机网络",
                            "location": "衷和楼102",
                            "start_section": 5,
                            "end_section": 6,
                            "teacher": "赵老师",
                        },
                        {
                            "name": "编译原理",
                            "location": "北楼305",
                            "start_section": 7,
                            "end_section": 8,
                        },
                    ],
                    "assignments": [
                        {
                            "title": "OS 实验三",
                            "course": "操作系统",
                            "due": "2026-12-23T09:00:00+08:00",  # +48h -> high
                            "submitted": False,
                        }
                    ],
                },
                {
                    "date": "2026-12-25",  # Friday: medium ddl (+96h) + submitted ddl -> low
                    "assignments": [
                        {
                            "title": "计网抓包报告",
                            "course": "计算机网络",
                            "due": "2026-12-25T09:00:00+08:00",  # +96h -> medium
                            "submitted": False,
                        },
                        {
                            "title": "已交实验",
                            "course": "操作系统",
                            "due": "2026-12-21T18:00:00+08:00",
                            "submitted": True,  # submitted -> low
                        },
                    ],
                },
                {
                    "date": "2026-12-27",  # Sunday: low ddl (+144h)
                    "assignments": [
                        {
                            "title": "期末论文初稿",
                            "course": "软件工程",
                            "due": "2026-12-27T09:00:00+08:00",  # +144h -> low
                            "submitted": False,
                        }
                    ],
                },
            ],
        },
    }

    runner = RecordingStubRunner(lambda cmd, _t: _make_result(cmd, week_payload))
    env = build_week_digest(runner, now=ref_now)
    assert env.status == "ok"
    assert isinstance(env.data, dict)
    data = env.data

    assert len(data["days"]) == 7
    assert [d["weekday"] for d in data["days"]] == [1, 2, 3, 4, 5, 6, 7]
    assert [d["weekday_label"] for d in data["days"]] == [
        "周一",
        "周二",
        "周三",
        "周四",
        "周五",
        "周六",
        "周日",
    ]
    assert data["total_courses"] == 4
    assert data["total_deadlines"] == 5

    # Monday cross-campus warning & courses
    mon = data["days"][0]
    assert len(mon["courses"]) == 2
    assert mon["courses"][0]["name"] == "高等数学"
    assert mon["courses"][0]["campus"] == "四平"
    assert mon["courses"][0]["time_range"] == "08:00-09:35"
    assert mon["courses"][0]["teacher"] == "王教授"
    assert mon["courses"][1]["campus"] == "嘉定"
    assert mon["courses"][1]["time_range"] == "10:00-11:35"
    assert mon["cross_campus_warning"] is not None
    assert "跨校区" in mon["cross_campus_warning"]
    assert "四平" in mon["cross_campus_warning"] and "嘉定" in mon["cross_campus_warning"]
    assert len(data["cross_campus_warnings"]) == 1
    assert mon["free_blocks"] == [
        "下午 第5-8节 (13:30-17:05)",
        "晚间 第9-12节 (18:30-21:45)",
    ]

    # Wednesday same-campus courses produce no cross-campus warning
    wed = data["days"][2]
    assert wed["cross_campus_warning"] is None
    assert wed["free_blocks"] == [
        "上午 第1-4节 (08:00-11:35)",
        "晚间 第9-12节 (18:30-21:45)",
    ]

    # Urgency bucketing across critical / high / medium / low
    by_title = {dl["title"]: dl for day in data["days"] for dl in day["deadlines"]}
    assert by_title["高数习题集"]["urgency"] == "critical"
    assert by_title["高数习题集"]["hours_remaining"] == 12.0
    assert by_title["OS 实验三"]["urgency"] == "high"
    assert by_title["OS 实验三"]["hours_remaining"] == 48.0
    assert by_title["计网抓包报告"]["urgency"] == "medium"
    assert by_title["计网抓包报告"]["hours_remaining"] == 96.0
    assert by_title["期末论文初稿"]["urgency"] == "low"
    assert by_title["期末论文初稿"]["hours_remaining"] == 144.0
    assert by_title["已交实验"]["urgency"] == "low"

    assert [d["title"] for d in data["urgent_deadlines"]] == ["高数习题集", "OS 实验三"]

    # Partial tolerance: jw login_required, canvas ok (missing classes key)
    partial_payload = {
        "jw": {"status": "login_required"},
        "canvas": {"status": "authenticated"},
        "week": {
            "status": "partial",
            "items": [
                {
                    "date": "2026-12-22",
                    "assignments": [
                        {
                            "title": "Canvas作业",
                            "course": "算法",
                            "due": "2026-12-22T23:59:00+08:00",
                        }
                    ],
                }
            ],
        },
    }
    partial_runner = RecordingStubRunner(
        lambda cmd, _t: _make_result(cmd, partial_payload, status="partial")
    )
    partial_env = build_week_digest(partial_runner, now=ref_now)
    assert partial_env.status == "partial"
    assert partial_env.notice is not None and "教务课表" in partial_env.notice
    assert isinstance(partial_env.data, dict)
    assert partial_env.data["total_courses"] == 0
    assert partial_env.data["total_deadlines"] == 1


# ---------------------------------------------------------------------------
# 3. Course explorer, 6s shuttle fallback, rooms, sports
# ---------------------------------------------------------------------------


def test_explore_courses_merges_yourtj_courses_and_pk_with_community_notice() -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("yourtj", "courses"):
            return _make_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [
                            {
                                "id": 101,
                                "code": "100352",
                                "title": "数据结构",
                                "department": "软件学院",
                                "credit": 3.0,
                                "teacher": "张老师",
                                "rating_avg": 4.6,
                                "review_count": 32,
                                "url": "https://f.yourtj.de/courses/101",
                            }
                        ],
                    }
                },
            )
        if cmd[:3] == ("yourtj", "pk", "search"):
            return _make_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [
                            {
                                "code": "100352",
                                "title": "数据结构",
                                "faculty": "软件学院",
                                "credit": 3.0,
                                "course_nature": ["学科基础课"],
                                "campus": ["嘉定校区"],
                            }
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    runner = RecordingStubRunner(handler)
    env = explore_courses(runner, "数据结构", semester="2025-2026-1")
    assert env.status == "ok"
    assert env.notice == YOURTJ_COMMUNITY_NOTICE
    assert isinstance(env.data, dict)
    assert env.data["query"] == "数据结构"
    assert env.data["community_notice"] == YOURTJ_COMMUNITY_NOTICE
    assert len(env.data["courses"]) == 1
    assert env.data["courses"][0]["campus"] == ["嘉定校区"]
    assert env.data["courses"][0]["course_nature"] == ["学科基础课"]
    assert len(env.data["pk_sections"]) == 1

    called_cmds = [c for c, _ in runner.calls]
    assert (
        "yourtj",
        "courses",
        "--keyword",
        "数据结构",
        "--sort",
        "rating",
        "--size",
        "12",
        "--term",
        "2025-2026-1",
    ) in called_cmds
    assert ("yourtj", "pk", "search", "--name", "数据结构") in called_cmds

    # Numeric calendarId semester passes --term to `yourtj pk search`
    runner.calls.clear()
    explore_courses(runner, "100352", semester="120")
    pk_cmds = [c for c, _ in runner.calls if c[:2] == ("yourtj", "pk")]
    assert pk_cmds == [("yourtj", "pk", "search", "--code", "100352", "--term", "120")]


@pytest.mark.parametrize("status", ["unavailable", "partial"])
def test_fetch_shuttle_info_reports_incomplete_metro_line(status: CampusServiceStatus) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("bus", "next"):
            return _make_result(cmd, {"bus": {"items": [{"from": cmd[3], "to": cmd[5]}]}})
        if cmd[-1] == "14":
            return _make_result(cmd, None, status=status)
        return _make_result(cmd, {"bus": {"items": [{"line": "11号线"}]}})

    env = fetch_shuttle_info(RecordingStubRunner(handler))
    assert env.status == "partial"
    assert isinstance(env.data, dict)
    assert "14 号线" in env.data["degraded_notice"]
    assert "11 号线" not in env.data["degraded_notice"]
    assert env.data["shuttle_lines"][0]["line"] == "11号线"
    assert len(env.data["next_buses"]) == 2


def test_fetch_shuttle_info_enforces_6s_timeout_and_graceful_fallback() -> None:
    def degraded_handler(cmd: tuple[str, ...], timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("bus", "shuttle"):
            line = "14号线嘉定DZ1线" if "14" in cmd else "11号线短驳车"
            return _make_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [
                            {
                                "date": "2026-12-25",
                                "line": line,
                                "from": "嘉定",
                                "to": "封浜" if "14" in cmd else "上海汽车城",
                                "stop": "嘉三路近七号楼入口处",
                                "departures": ["08:10", "09:50"],
                                "schedule": "工作日",
                            }
                        ],
                    }
                },
            )
        if cmd[:2] == ("bus", "next"):
            assert timeout == BUS_NEXT_TIMEOUT_SECONDS
            raise subprocess.TimeoutExpired(cmd=list(cmd), timeout=BUS_NEXT_TIMEOUT_SECONDS)
        raise AssertionError(f"Unexpected cmd: {cmd}")

    runner = RecordingStubRunner(degraded_handler)
    env = fetch_shuttle_info(runner)
    assert env.status == "partial"
    assert isinstance(env.data, dict)
    assert env.data["next_buses"] == []
    assert len(env.data["shuttle_lines"]) == 2
    assert env.data["degraded_notice"] is not None
    assert "6秒" in env.data["degraded_notice"]

    # Short-circuited after the first `bus next` timeout so worst-case stays bounded at 6s.
    bus_next_calls = [(c, t) for c, t in runner.calls if c[:2] == ("bus", "next")]
    assert len(bus_next_calls) == 1
    assert bus_next_calls[0][1] == 6.0


def test_fetch_rooms_info_handles_public_search_and_building_list() -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("rooms", "buildings"):
            return _make_result(
                cmd,
                {
                    "rooms": {
                        "status": "ok",
                        "items": [{"building": "南楼", "code": "01", "campus": "四平"}],
                    }
                },
            )
        if cmd[:2] == ("rooms", "search"):
            return _make_result(
                cmd,
                {
                    "rooms": {
                        "status": "ok",
                        "items": [
                            {
                                "keyword": "南楼",
                                "rooms": ["南楼101", "南楼202"],
                                "source": "http://classroom.tongji.edu.cn:10010/classroom-info-release/",
                            }
                        ],
                    }
                },
            )
        if cmd[:2] == ("rooms", "list"):
            return _make_result(
                cmd,
                {
                    "rooms": {
                        "status": "ok",
                        "items": [
                            {
                                "room": "南楼101",
                                "id": "R101",
                                "building": "南楼",
                                "campus": "四平",
                                "floor": 1,
                                "type": "多媒体教室",
                            },
                            {
                                "room": "南楼303",
                                "id": "R303",
                                "building": "南楼",
                                "campus": "四平",
                                "floor": 3,
                                "type": "研讨室",
                            },
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    runner = RecordingStubRunner(handler)
    env = fetch_rooms_info(runner, query="南楼", building="南楼")
    assert env.status == "ok"
    assert isinstance(env.data, dict)
    assert env.data["query"] == "南楼"
    assert len(env.data["buildings"]) == 1
    room_names = [r["room"] for r in env.data["rooms"]]
    assert room_names == ["南楼101", "南楼202", "南楼303"]


def test_selected_room_probes_status_without_search(deep_client: TestClient) -> None:
    item = {
        "room": "南楼 201",
        "status": "空闲",
        "study_time": "剩余 40 分钟",
        "observed_at": "2026年12月27号 12:00:00",
    }
    runner = RecordingStubRunner(
        lambda cmd, _timeout: _make_result(cmd, {"rooms": {"status": "ok", "items": [item]}})
    )
    set_runner(runner)
    response = deep_client.get("/api/v1/campus-services/life/rooms", params={"room": "南楼 201"})
    assert response.status_code == 200
    assert runner.calls == [(("rooms", "status", "南楼 201"), None)]
    result = response.json()["data"]["rooms"][0]
    assert item.items() <= result.items()
    assert result["name"] == "南楼 201"


def test_fetch_sports_info_hours_and_venues_fallback() -> None:
    def hours_ok_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("sports", "hours"):
            return _make_result(
                cmd,
                {
                    "sports": {
                        "status": "ok",
                        "items": [
                            {
                                "campus": "四平路校区",
                                "title": "羽毛球馆",
                                "type": "室内场馆",
                                "hours": "08:00-21:30",
                                "source": "2026-2027 第一学期场馆开放方案",
                                "url": "https://sports.tongji.edu.cn/info/1049/3133.htm",
                            }
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    runner = RecordingStubRunner(hours_ok_handler)
    env = fetch_sports_info(runner)
    assert env.status == "ok"
    assert isinstance(env.data, dict)
    assert env.data["semester_label"] == "2026-2027 第一学期场馆开放方案"
    assert len(env.data["venues"]) == 1
    assert env.data["venues"][0]["campus_short"] == "四平"

    # When `sports hours` fails, gracefully falls back to `sports venues`.
    def fallback_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("sports", "hours"):
            return _make_result(cmd, None, status="unavailable", notice="体育部页面暂不可达")
        if cmd[:2] == ("sports", "venues"):
            return _make_result(
                cmd,
                {
                    "sports": {
                        "status": "ok",
                        "items": [
                            {
                                "campus": "嘉定校区",
                                "title": "嘉定游泳馆",
                                "address": "曹安公路4800号",
                                "hours": "12:00-21:00",
                            }
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    fb_runner = RecordingStubRunner(fallback_handler)
    fb_env = fetch_sports_info(fb_runner)
    assert fb_env.status == "partial"
    assert isinstance(fb_env.data, dict)
    assert fb_env.data["venues"][0]["title"] == "嘉定游泳馆"
    assert fb_env.data["venues"][0]["campus_short"] == "嘉定"


# ---------------------------------------------------------------------------
# 4. Deep tool router (`route_deep_tongji_tools`)
# ---------------------------------------------------------------------------


def test_route_deep_tongji_tools_covers_all_five_domains_and_personal_gate() -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[0] == "week":
            return _make_result(
                cmd,
                {
                    "jw": {"status": "authenticated"},
                    "canvas": {"status": "authenticated"},
                    "week": {
                        "status": "ok",
                        "items": [
                            {
                                "date": "2026-12-21",
                                "classes": [
                                    {
                                        "period": "1-2节",
                                        "detail": "线代",
                                        "locations_as_listed": "南楼101",
                                    },
                                    {
                                        "period": "3-4节",
                                        "detail": "软工",
                                        "locations_as_listed": "济事楼417",
                                    },
                                ],
                                "assignments": [],
                            }
                        ],
                    },
                },
            )
        if cmd[:2] == ("yourtj", "courses"):
            return _make_result(
                cmd,
                {"yourtj": {"status": "ok", "items": [{"title": "机器学习", "rating_avg": 4.8}]}},
            )
        if cmd[:3] == ("yourtj", "pk", "search"):
            return _make_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [{"code": "ML101", "title": "机器学习", "campus": ["嘉定"]}],
                    }
                },
            )
        if cmd[:2] == ("bus", "shuttle"):
            return _make_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [
                            {
                                "line": "11号线短驳车",
                                "from": "嘉定",
                                "to": "上海汽车城",
                                "departures": ["08:20"],
                            }
                        ],
                    }
                },
            )
        if cmd[:2] == ("bus", "next"):
            return _make_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [{"from": "嘉定", "to": "四平", "departure": "12:15"}],
                    }
                },
            )
        if cmd[:2] == ("rooms", "buildings"):
            return _make_result(
                cmd,
                {
                    "rooms": {
                        "status": "ok",
                        "items": [{"building": "南楼", "code": "01", "campus": "四平"}],
                    }
                },
            )
        if cmd[:2] == ("rooms", "search"):
            return _make_result(
                cmd,
                {"rooms": {"status": "ok", "items": [{"keyword": "南楼", "rooms": ["南楼201"]}]}},
            )
        if cmd[:2] == ("sports", "hours"):
            return _make_result(
                cmd,
                {
                    "sports": {
                        "status": "ok",
                        "items": [
                            {"campus": "四平路校区", "title": "羽毛球馆", "hours": "08:00-21:30"}
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    runner = RecordingStubRunner(handler)

    # Personal weekly digest blocked when include_personal=False
    blocked = route_deep_tongji_tools(
        "这周课表有跨校区冲突吗？", include_personal=False, runner=runner
    )
    assert blocked == []
    assert runner.calls == []

    # Enabled when include_personal=True
    week_traces = route_deep_tongji_tools(
        "这周课表有跨校区冲突吗？", include_personal=True, runner=runner
    )
    assert len(week_traces) == 1
    assert week_traces[0].tool_name == "week_digest"
    assert week_traces[0].source_kind == "official_tongji"
    assert "跨校区" in week_traces[0].summary_text

    # Course selection / PK / water courses -> community_yourtj
    course_traces = route_deep_tongji_tools(
        "选课推荐：机器学习给分怎么样？", include_personal=False, runner=runner
    )
    assert [t.tool_name for t in course_traces] == ["courses_explore"]
    assert course_traces[0].source_kind == "community_yourtj"
    assert "YourTJ" in course_traces[0].summary_text

    # Shuttle bus
    shuttle_traces = route_deep_tongji_tools(
        "嘉定到四平班车和14号线短驳车几点？", include_personal=False, runner=runner
    )
    assert [t.tool_name for t in shuttle_traces] == ["life_shuttle"]
    assert "12:15" in shuttle_traces[0].summary_text

    # Empty rooms / buildings
    room_traces = route_deep_tongji_tools(
        "南楼现在有哪些自习室空教室？", include_personal=False, runner=runner
    )
    assert [t.tool_name for t in room_traces] == ["life_rooms"]
    assert "南楼201" in room_traces[0].summary_text

    # Sports venues
    sports_traces = route_deep_tongji_tools(
        "四平体育馆羽毛球馆开放时间？", include_personal=False, runner=runner
    )
    assert [t.tool_name for t in sports_traces] == ["life_sports"]
    assert "羽毛球馆" in sports_traces[0].summary_text


# ---------------------------------------------------------------------------
# 5. FastAPI TestClient coverage for all 5 DES-12 deep endpoints
# ---------------------------------------------------------------------------


def test_deep_router_all_five_endpoints_and_auth_guard(deep_client: TestClient) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[0] == "week":
            return _make_result(
                cmd,
                {
                    "jw": {"status": "authenticated"},
                    "canvas": {"status": "authenticated"},
                    "week": {
                        "status": "ok",
                        "items": [
                            {
                                "date": "2026-12-21",
                                "classes": [
                                    {
                                        "period": "1-2节",
                                        "detail": "算法设计",
                                        "locations_as_listed": "博楼B201",
                                    }
                                ],
                                "assignments": [],
                            }
                        ],
                    },
                },
            )
        if cmd[:2] == ("yourtj", "courses"):
            return _make_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [
                            {"id": 1, "code": "CS101", "title": "算法设计", "rating_avg": 4.5}
                        ],
                    }
                },
            )
        if cmd[:3] == ("yourtj", "pk", "search"):
            return _make_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [{"code": "CS101", "title": "算法设计", "campus": ["嘉定"]}],
                    }
                },
            )
        if cmd[:2] == ("bus", "shuttle"):
            return _make_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [
                            {
                                "line": "11号线短驳车",
                                "from": "嘉定",
                                "to": "上海汽车城",
                                "departures": ["08:20"],
                            }
                        ],
                    }
                },
            )
        if cmd[:2] == ("bus", "next"):
            return _make_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [{"from": "嘉定", "to": "四平", "departure": "12:15"}],
                    }
                },
            )
        if cmd[:2] == ("rooms", "buildings"):
            return _make_result(
                cmd,
                {
                    "rooms": {
                        "status": "ok",
                        "items": [{"building": "博楼", "code": "JD01", "campus": "嘉定"}],
                    }
                },
            )
        if cmd[:2] == ("rooms", "search"):
            return _make_result(
                cmd,
                {"rooms": {"status": "ok", "items": [{"keyword": "博楼", "rooms": ["博楼B201"]}]}},
            )
        if cmd[:2] == ("sports", "hours"):
            return _make_result(
                cmd,
                {
                    "sports": {
                        "status": "ok",
                        "items": [
                            {
                                "campus": "嘉定校区",
                                "title": "嘉定体育馆",
                                "hours": "09:00-21:00",
                                "source": "2026-2027 第一学期",
                            }
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    set_runner(RecordingStubRunner(handler))

    # 1. `/week-digest` requires authentication (401 before login)
    unauth = deep_client.get("/api/v1/campus-services/week-digest")
    assert unauth.status_code == 401

    # 2-5. Public endpoints succeed without login
    explore_resp = deep_client.get(
        "/api/v1/campus-services/courses/explore",
        params={"q": "算法设计"},
    )
    assert explore_resp.status_code == 200
    explore_body = explore_resp.json()
    assert explore_body["status"] == "ok"
    assert explore_body["data"]["community_notice"] == YOURTJ_COMMUNITY_NOTICE
    assert explore_body["data"]["courses"][0]["title"] == "算法设计"

    shuttle_resp = deep_client.get("/api/v1/campus-services/life/shuttle")
    assert shuttle_resp.status_code == 200
    shuttle_body = shuttle_resp.json()
    assert shuttle_body["status"] == "ok"
    assert shuttle_body["data"]["degraded_notice"] is None
    assert len(shuttle_body["data"]["next_buses"]) == 2
    assert len(shuttle_body["data"]["shuttle_lines"]) == 2

    rooms_resp = deep_client.get(
        "/api/v1/campus-services/life/rooms",
        params={"q": "博楼"},
    )
    assert rooms_resp.status_code == 200
    rooms_body = rooms_resp.json()
    assert rooms_body["status"] == "ok"
    assert rooms_body["data"]["rooms"][0]["room"] == "博楼B201"
    assert rooms_body["data"]["buildings"][0]["building"] == "博楼"

    sports_resp = deep_client.get("/api/v1/campus-services/life/sports")
    assert sports_resp.status_code == 200
    sports_body = sports_resp.json()
    assert sports_body["status"] == "ok"
    assert sports_body["data"]["semester_label"] == "2026-2027 第一学期"
    assert sports_body["data"]["venues"][0]["title"] == "嘉定体育馆"

    # Authenticated `/week-digest` returns 200 with 7 Mon-Sun days
    _login_mock_user(deep_client)
    week_resp = deep_client.get("/api/v1/campus-services/week-digest")
    assert week_resp.status_code == 200
    week_body = week_resp.json()
    assert week_body["status"] == "ok"
    assert len(week_body["data"]["days"]) == 7
    assert week_body["data"]["total_courses"] == 1


def test_deep_queries_degraded_and_login_required_edge_cases(
    deep_client: TestClient,
) -> None:
    # 1. week-digest login_required returns clean empty digest without 500
    login_req_runner = RecordingStubRunner(
        lambda cmd, _t: _make_result(
            cmd,
            {"jw": {"status": "login_required"}, "canvas": {"status": "login_required"}},
            status="login_required",
            notice="需要完成同济统一身份认证。",
        )
    )
    login_env = build_week_digest(login_req_runner)
    assert login_env.status == "login_required"
    assert isinstance(login_env.data, dict)
    assert login_env.data["days"] == []
    assert login_env.data["total_courses"] == 0

    # 2. explore_courses partial when PK fails + 422 on whitespace-only query
    def partial_course_handler(cmd: tuple[str, ...], _t: float | None) -> CliRunResult:
        if cmd[:2] == ("yourtj", "courses"):
            return _make_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [{"id": 7, "title": "离散数学", "rating_avg": 4.4}],
                    }
                },
            )
        return _make_result(cmd, None, status="unavailable", notice="PK 暂不可达")

    set_runner(RecordingStubRunner(partial_course_handler))
    partial_explore = deep_client.get(
        "/api/v1/campus-services/courses/explore",
        params={"q": "离散数学"},
    )
    assert partial_explore.status_code == 200
    assert partial_explore.json()["status"] == "partial"
    assert YOURTJ_COMMUNITY_NOTICE in partial_explore.json()["notice"]

    empty_explore = deep_client.get(
        "/api/v1/campus-services/courses/explore",
        params={"q": "   "},
    )
    assert empty_explore.status_code == 422

    # 3. rooms partial when `rooms buildings` lacks TONGJI_OPEN_TOKEN while `rooms search` succeeds
    def partial_rooms_handler(cmd: tuple[str, ...], _t: float | None) -> CliRunResult:
        if cmd[:2] == ("rooms", "buildings"):
            return _make_result(
                cmd,
                None,
                status="unverified",
                notice="请通过 TONGJI_OPEN_TOKEN 提供授权令牌",
            )
        if cmd[:2] == ("rooms", "search"):
            return _make_result(
                cmd,
                {"rooms": {"status": "ok", "items": [{"keyword": "北楼", "rooms": ["北楼108"]}]}},
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    rooms_env = fetch_rooms_info(RecordingStubRunner(partial_rooms_handler), query="北楼")
    assert rooms_env.status == "partial"
    assert isinstance(rooms_env.data, dict)
    assert rooms_env.data["buildings"] == []
    assert [r["room"] for r in rooms_env.data["rooms"]] == ["北楼108"]

    # 4. shuttle fallback when `bus next` returns CliRunResult(status="unavailable")
    def unavailable_next_handler(cmd: tuple[str, ...], timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("bus", "shuttle"):
            return _make_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [
                            {
                                "line": "11号线短驳车",
                                "from": "嘉定",
                                "to": "上海汽车城",
                                "departures": ["09:30"],
                            }
                        ],
                    }
                },
            )
        assert timeout == BUS_NEXT_TIMEOUT_SECONDS
        return _make_result(cmd, None, status="unavailable", notice="查询超时")

    shuttle_env = fetch_shuttle_info(RecordingStubRunner(unavailable_next_handler))
    assert shuttle_env.status == "partial"
    assert isinstance(shuttle_env.data, dict)
    assert shuttle_env.data["next_buses"] == []
    assert len(shuttle_env.data["shuttle_lines"]) == 2
    assert shuttle_env.data["degraded_notice"] is not None
