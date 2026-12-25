"""Tests for DES-01 Tongji IAM and DES-12 read-only tongji-cli campus adapter (ADR-004)."""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.privacy import hash_campus_uid
from app.main import create_app
from app.modules.auth.tongji_iam import (
    TONGJI_IAM_SUBJECT_KEY,
    reset_tongji_status_cache,
)
from app.modules.campus_adapter.runner import (
    BROWSER_WHITELIST,
    HTTP_WHITELIST,
    CliRunResult,
    CommandNotAllowedError,
    TongjiCliRunner,
    classify_whitelisted_command,
    redact_sensitive_text,
    set_runner,
)
from app.modules.campus_adapter.schemas import YOURTJ_COMMUNITY_NOTICE, utc_iso_now
from app.modules.campus_adapter.tools import route_and_execute_tongji_tools
from app.persistence.models import (
    AppSession,
    DocumentChunk,
    KnowledgeEntry,
    QaTurn,
    User,
    UserRole,
)


class StubTongjiRunner(TongjiCliRunner):
    """Deterministic in-memory runner recording invoked whitelisted commands."""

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
        args: Any,
        *,
        timeout: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        _ = (cache_ttl_seconds, use_cache)
        classify_whitelisted_command(args)
        normalized = tuple(tok for tok in args if tok != "--json")
        self.calls.append(normalized)
        return self._handler(normalized, timeout)


def _ok_result(
    cmd: tuple[str, ...],
    payload: dict[str, Any],
    *,
    status: Any = "ok",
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
def campus_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    reset_tongji_status_cache()
    app = create_app()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        set_runner(None)
        reset_tongji_status_cache()


# ---------------------------------------------------------------------------
# 1. Whitelist, forbidden commands, browser lock, TTL cache, error mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "forbidden_args",
    [
        ["library", "renew", "00123", "--due", "2026-12-30"],
        [
            "library",
            "seats",
            "reserve",
            "--date",
            "2026-12-25",
            "--branch",
            "四平",
            "--floor",
            "2F",
            "--area",
            "A区",
            "--time",
            "08:00-22:00",
            "--seat",
            "001",
        ],
        ["library", "seats", "open"],
        ["library", "rooms", "reserve", "R1", "--date", "2026-12-25", "--time", "12:00-13:00"],
        ["canvas", "assignment", "submit", "100", "--course", "1", "--text", "ans"],
        [
            "canvas",
            "conversation",
            "send",
            "--course",
            "1",
            "--to",
            "2",
            "--subject",
            "hi",
            "--message",
            "body",
        ],
        ["jw", "enrollment", "apply", "10001", "--term", "2026-2027第1学期"],
        ["jw", "withdrawals", "--apply", "10001", "--term", "2026-2027第1学期"],
        ["jw", "notices", "image", "42", "--index", "1", "--output", "/tmp/x.png"],
        ["service", "apply", "在读证明"],
        ["session", "export", "/tmp/cookies.json"],
        ["session", "import", "/tmp/cookies.json"],
        ["sports", "reserve", "--venue", "网球"],
        ["yourtj", "messages"],
        ["calendar", "week", "--output", "/tmp/leak.json"],
        ["library", "search", "算法", "--file", "/etc/passwd"],
        ["status", "--site", "evil_site"],
        [],
        ["calendar", "week\x00;rm -rf /"],
    ],
)
def test_runner_strictly_rejects_non_whitelisted_and_write_commands(
    forbidden_args: list[str],
) -> None:
    runner = TongjiCliRunner(binary="/fake/bin/tongji")
    with pytest.raises(CommandNotAllowedError):
        runner.run(forbidden_args)


def test_whitelist_classification_separates_browser_and_http() -> None:
    assert ("status",) in BROWSER_WHITELIST
    assert ("jw", "timetable") in BROWSER_WHITELIST
    assert ("calendar", "week") in HTTP_WHITELIST
    assert ("yourtj", "courses") in HTTP_WHITELIST

    prefix_b, is_browser = classify_whitelisted_command(["jw", "timetable", "--week", "this"])
    assert prefix_b == ("jw", "timetable")
    assert is_browser is True

    prefix_h, is_http_browser = classify_whitelisted_command(["calendar", "week"])
    assert prefix_h == ("calendar", "week")
    assert is_http_browser is False

    prefix_s, is_seats_browser = classify_whitelisted_command(
        ["library", "seats", "availability", "--date", "2026-12-25"]
    )
    assert prefix_s == ("library", "seats")
    assert is_seats_browser is True


def test_runner_serializes_browser_commands_with_browser_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    active_count = 0
    max_concurrent = 0
    counter_lock = threading.Lock()
    shell_flags: list[bool] = []

    def fake_subprocess_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal active_count, max_concurrent
        shell_flags.append(bool(kwargs.get("shell", False)))
        with counter_lock:
            active_count += 1
            max_concurrent = max(max_concurrent, active_count)
        time.sleep(0.08)
        with counter_lock:
            active_count -= 1
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=json.dumps({"jw": {"status": "authenticated", "items": []}}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji")

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(runner.run, ["jw", "timetable", "--week", "this"]),
            pool.submit(runner.run, ["jw", "grades"]),
            pool.submit(runner.run, ["card", "balance"]),
        ]
        results = [f.result() for f in futures]

    assert max_concurrent == 1
    assert all(flag is False for flag in shell_flags)
    assert all(res.status == "ok" for res in results)


def test_runner_caches_http_commands_and_allows_concurrency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0
    use_barrier = True
    barrier = threading.Barrier(2, timeout=2.0)

    def fake_subprocess_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal call_count
        assert kwargs.get("shell") is False
        call_count += 1
        if use_barrier and "hours" in cmd:
            barrier.wait()
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=json.dumps({"library": {"status": "ok", "items": [{"branch": cmd[-2]}]}}),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_subprocess_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", default_cache_ttl=120.0)

    # Two distinct HTTP commands execute concurrently (would deadlock if browser lock were held).
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(runner.run, ["library", "hours", "四平"])
        f2 = pool.submit(runner.run, ["library", "hours", "嘉定"])
        r1, r2 = f1.result(), f2.result()

    use_barrier = False
    assert r1.status == "ok" and not r1.cached
    assert r2.status == "ok" and not r2.cached
    assert call_count == 2

    # Repeated HTTP call hits TTL cache without invoking subprocess again.
    r1_cached = runner.run(["library", "hours", "四平"])
    assert r1_cached.cached is True
    assert r1_cached.payload == r1.payload
    assert call_count == 2

    # Clearing cache forces a fresh subprocess call.
    runner.clear_cache()
    r1_fresh = runner.run(["library", "hours", "四平"])
    assert r1_fresh.cached is False
    assert call_count == 3


def test_runner_parses_nonzero_json_and_maps_singleton_lock_timeout_and_missing_cli(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    runner = TongjiCliRunner(binary="/fake/bin/tongji")

    # 1. Non-zero exit code with valid JSON stdout -> login_required / partial
    def fake_nonzero_json(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=1,
            stdout=json.dumps(
                {
                    "jw": {"status": "authenticated", "items": [{"title": "软件工程"}]},
                    "canvas": {"status": "login_required"},
                },
                ensure_ascii=False,
            ),
            stderr="Cookie=secret-cookie-value-xyz password=supersecret",
        )

    monkeypatch.setattr(subprocess, "run", fake_nonzero_json)
    with caplog.at_level(logging.INFO):
        res_partial = runner.run(["today"])
    assert res_partial.status == "partial"
    assert res_partial.returncode == 1
    assert res_partial.payload is not None
    assert "secret-cookie-value-xyz" not in caplog.text
    assert "supersecret" not in caplog.text

    # 2. Chrome SingletonLock stderr -> unavailable with actionable Chinese notice
    def fake_singleton_lock(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=1,
            stdout="",
            stderr="Error: ProcessSingleton / SingletonLock in Chrome profile",
        )

    monkeypatch.setattr(subprocess, "run", fake_singleton_lock)
    res_lock = runner.run(["status"])
    assert res_lock.status == "unavailable"
    assert res_lock.notice is not None
    assert "SingletonLock" in res_lock.notice

    # 3. TimeoutExpired -> unavailable with timeout notice
    def fake_timeout(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=float(kwargs["timeout"]))

    monkeypatch.setattr(subprocess, "run", fake_timeout)
    res_timeout = runner.run(["login", "--site", "jw"])
    assert res_timeout.status == "unavailable"
    assert res_timeout.notice is not None
    assert "超时" in res_timeout.notice

    # 4. Missing CLI binary -> unavailable
    monkeypatch.delenv("TONGJI_CLI_BIN", raising=False)
    monkeypatch.setattr(
        "app.modules.campus_adapter.runner.BUNDLED_TONGJI_BIN",
        Path("/nonexistent/tongji"),
    )
    monkeypatch.setattr("shutil.which", lambda _name: None)
    missing_runner = TongjiCliRunner()
    assert missing_runner.is_installed() is False
    res_missing = missing_runner.run(["calendar", "week"])
    assert res_missing.status == "unavailable"
    assert res_missing.notice is not None
    assert "tongji" in res_missing.notice

    # 5. Sensitive text redaction strips cookies, passwords, phone numbers, campus IDs
    redacted = redact_sensitive_text(
        "Cookie: JSESSIONID=abc12345 password=my-pass 手机13812345678 学号2250001"
    )
    assert "abc12345" not in redacted
    assert "my-pass" not in redacted
    assert "13812345678" not in redacted
    assert "2250001" not in redacted


# ---------------------------------------------------------------------------
# 2. DES-01 Tongji IAM status & login endpoints
# ---------------------------------------------------------------------------


def test_tongji_iam_status_probe_caching_and_login_flow(
    campus_client: TestClient,
    db_session: Session,
) -> None:
    site_state = {"jw": "login_required", "canvas": "login_required"}

    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[0] == "status":
            if "--site" in cmd:
                target = cmd[cmd.index("--site") + 1]
                if target == "all":
                    return _ok_result(
                        cmd,
                        {k: {"status": v} for k, v in site_state.items()},
                        status="ok" if "authenticated" in site_state.values() else "login_required",
                    )
                st = site_state.get(target, "unverified")
                return _ok_result(
                    cmd,
                    {target: {"status": st}},
                    status="ok" if st == "authenticated" else "login_required",
                )
            return _ok_result(
                cmd,
                {
                    "jw": {"status": site_state["jw"]},
                    "canvas": {"status": site_state["canvas"]},
                },
                status="ok" if "authenticated" in site_state.values() else "login_required",
            )
        if cmd[0] == "login":
            site_state["jw"] = "authenticated"
            return _ok_result(
                cmd,
                {"jw": {"status": "authenticated", "after_restart": "authenticated"}},
                status="ok",
            )
        raise AssertionError(f"Unexpected command: {cmd}")

    stub = StubTongjiRunner(handler)
    set_runner(stub)

    # Default probe=false returns 200 without 401 and without spawning CLI (<50ms).
    t0 = time.monotonic()
    resp_unauth = campus_client.get("/api/v1/auth/tongji/status")
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert resp_unauth.status_code == 200
    assert elapsed_ms < 250.0
    body_unauth = resp_unauth.json()
    assert body_unauth["app_authenticated"] is False
    assert body_unauth["user"] is None
    assert body_unauth["cli_installed"] is True
    assert set(body_unauth["sites"].keys()) >= {"jw", "canvas", "space", "card"}
    assert stub.calls == []

    # probe=true calls `tongji status --json` once and caches for 60s.
    resp_probe1 = campus_client.get("/api/v1/auth/tongji/status", params={"probe": "true"})
    assert resp_probe1.status_code == 200
    assert resp_probe1.json()["sites"]["jw"] == "login_required"
    assert len(stub.calls) == 1

    resp_probe2 = campus_client.get("/api/v1/auth/tongji/status", params={"probe": "true"})
    assert resp_probe2.status_code == 200
    assert len(stub.calls) == 1  # Served from 60s cache

    # Non-interactive login fails with 401 when unauthenticated.
    resp_fail = campus_client.post(
        "/api/v1/auth/tongji/login",
        json={"site": "jw", "interactive": False},
    )
    assert resp_fail.status_code == 401
    assert resp_fail.json()["code"] == "TONGJI_IAM_LOGIN_REQUIRED"
    assert db_session.scalars(select(AppSession)).all() == []

    # Interactive login opens official IAM flow, upserts user + roles + HttpOnly cookie.
    resp_login = campus_client.post(
        "/api/v1/auth/tongji/login",
        json={"site": "jw", "interactive": True},
    )
    assert resp_login.status_code == 200
    assert "campus_session" in resp_login.cookies
    set_cookie_header = resp_login.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_header
    assert "samesite=lax" in set_cookie_header

    login_body = resp_login.json()
    assert login_body["app_authenticated"] is True
    assert login_body["user"]["display_name"] == "同济统一认证用户"
    assert login_body["user"]["roles"] == ["kb_admin", "organizer", "user"]
    assert login_body["sites"]["jw"] == "authenticated"

    # Verify DB hash matches hash_campus_uid("tongji-iam:local-profile", salt).
    settings = get_settings()
    expected_hash = hash_campus_uid(TONGJI_IAM_SUBJECT_KEY, settings.campus_uid_hash_salt)
    users = db_session.scalars(select(User)).all()
    assert len(users) == 1
    assert users[0].campus_uid_hash == expected_hash
    roles = sorted(
        db_session.scalars(select(UserRole.role_code).where(UserRole.user_id == users[0].id)).all()
    )
    assert roles == ["kb_admin", "organizer", "user"]

    # Subsequent probe=false sees the active session cookie without invoking CLI.
    calls_before = len(stub.calls)
    resp_after = campus_client.get("/api/v1/auth/tongji/status")
    assert resp_after.status_code == 200
    assert resp_after.json()["app_authenticated"] is True
    assert resp_after.json()["user"]["user_id"] == login_body["user"]["user_id"]
    assert len(stub.calls) == calls_before

    # Re-login with custom display_name upserts existing user (no duplicate User rows).
    resp_relogin = campus_client.post(
        "/api/v1/auth/tongji/login",
        json={"site": "jw", "interactive": True, "display_name": "罗臻"},
    )
    assert resp_relogin.status_code == 200
    assert resp_relogin.json()["user"]["display_name"] == "罗臻"
    assert len(db_session.scalars(select(User)).all()) == 1


# ---------------------------------------------------------------------------
# 3. DES-12 Cockpit endpoints + GuardG0 + ADR-004 DB isolation
# ---------------------------------------------------------------------------


def test_public_calendar_online_offline_fallback_and_validation(
    campus_client: TestClient,
) -> None:
    def online_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("calendar", "range"):
            return _ok_result(
                cmd,
                {
                    "calendar": {
                        "status": "ok",
                        "items": [
                            {
                                "date": "2026-04-06",
                                "day_type": "节假日",
                                "source": "https://api.tongji.edu.cn/v1/rt/onetongji/calendar",
                            },
                            {
                                "date": "2026-04-07",
                                "day_type": "工作日",
                                "source": "https://api.tongji.edu.cn/v1/rt/onetongji/calendar",
                            },
                        ],
                    }
                },
            )
        if cmd[:2] == ("calendar", "week"):
            return _ok_result(
                cmd,
                {
                    "calendar": {
                        "status": "ok",
                        "items": [
                            {
                                "date": "2026-04-06",
                                "semester": "2025-2026第2学期",
                                "week": 7,
                                "week_start": "2026-04-06",
                                "week_end": "2026-04-12",
                            }
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    set_runner(StubTongjiRunner(online_handler))
    resp = campus_client.get(
        "/api/v1/public/calendar",
        params={"from_date": "2026-04-06", "end_date": "2026-04-07"},
    )
    assert resp.status_code == 200
    days = resp.json()
    assert len(days) == 2
    assert days[0]["day_type"] == "holiday"
    assert days[0]["label"] == "节假日"
    assert days[0]["semester"] == "2025-2026第2学期"
    assert days[0]["week"] == 7
    assert days[0]["term_week"] == 7
    assert days[1]["day_type"] == "workday"

    # Offline fallback returns deterministic weekday/weekend items.
    def offline_handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        return CliRunResult(
            command=(*cmd, "--json"),
            status="unavailable",
            fetched_at=utc_iso_now(),
            payload=None,
            notice="offline",
        )

    set_runner(StubTongjiRunner(offline_handler))
    resp_fb = campus_client.get(
        "/api/v1/public/calendar",
        params={"from_date": "2026-04-11", "end_date": "2026-04-13"},
    )
    assert resp_fb.status_code == 200
    fb_days = resp_fb.json()
    assert [d["day_type"] for d in fb_days] == ["weekend", "weekend", "workday"]
    assert all(d["source"] == "fallback:local-calendar" for d in fb_days)

    # Inverted date range rejected with 422.
    bad = campus_client.get(
        "/api/v1/public/calendar",
        params={"from_date": "2026-04-10", "end_date": "2026-04-01"},
    )
    assert bad.status_code == 422


def test_campus_cockpit_endpoints_guard_g0_and_zero_db_persistence(
    campus_client: TestClient,
    db_session: Session,
) -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("calendar", "week"):
            return _ok_result(
                cmd,
                {
                    "calendar": {
                        "status": "ok",
                        "items": [
                            {"date": "2026-12-25", "semester": "2026-2027第1学期", "week": 15}
                        ],
                    }
                },
            )
        if cmd[:2] == ("library", "hours") and "四平" in cmd:
            return _ok_result(
                cmd,
                {
                    "library": {
                        "status": "ok",
                        "items": [{"branch": "四平路校区", "hours": "07:30-22:30"}],
                    }
                },
            )
        if cmd[:2] == ("library", "hours") and "嘉定" in cmd:
            return CliRunResult(
                command=(*cmd, "--json"),
                status="unavailable",
                fetched_at=utc_iso_now(),
                payload=None,
                notice="查询超时",
            )
        if cmd[:2] == ("clinic", "guide"):
            return _ok_result(
                cmd,
                {
                    "clinic": {
                        "status": "ok",
                        "items": [{"title": "校医院就医指南", "body": "先预检分诊再挂号"}],
                    }
                },
            )
        if cmd[0] == "status":
            return _ok_result(
                cmd,
                {"jw": {"status": "authenticated"}, "canvas": {"status": "authenticated"}},
            )
        if cmd[0] == "today":
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "authenticated",
                        "items": [{"title": "软件工程", "period": "3-4节"}],
                    },
                    "canvas": {
                        "status": "authenticated",
                        "items": [{"title": "第16周实验", "due": "2026-12-25"}],
                    },
                },
            )
        if cmd[:2] == ("jw", "timetable"):
            return _ok_result(
                cmd,
                {"jw": {"status": "authenticated", "items": [{"date": "2026-12-28", "items": []}]}},
            )
        if cmd[:2] == ("jw", "grades"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "authenticated",
                        "items": [{"course": "编译原理", "grade": "优"}],
                    }
                },
            )
        if cmd[:2] == ("jw", "credits"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "authenticated",
                        "items": [{"category": "专业必修", "earned": 48}],
                    }
                },
            )
        if cmd[:2] == ("canvas", "assignments"):
            return _ok_result(
                cmd,
                {
                    "canvas": {
                        "status": "authenticated",
                        "items": [{"title": "课程设计报告", "due": "2026-12-29"}],
                    }
                },
            )
        if cmd[:3] == ("library", "seats", "availability"):
            return _ok_result(
                cmd,
                {
                    "library": {
                        "status": "authenticated",
                        "items": [{"branch": "嘉定图书馆", "available": 120}],
                    }
                },
            )
        if cmd[:2] == ("library", "loans"):
            return _ok_result(
                cmd,
                {"library": {"status": "login_required"}},
                status="login_required",
                notice="需要登录图书馆",
            )
        if cmd[:2] == ("library", "search"):
            return _ok_result(
                cmd,
                {"library": {"status": "ok", "items": [{"title": "算法导论", "id": 1001}]}},
            )
        if cmd[:2] == ("card", "balance"):
            return _ok_result(
                cmd,
                {"card": {"status": "authenticated", "items": [{"balance": "86.50"}]}},
            )
        if cmd[:2] == ("notices", "search"):
            return _ok_result(
                cmd,
                {"notices": {"status": "ok", "items": [{"title": "关于学术讲座的通知"}]}},
            )
        if cmd[:2] == ("service", "find"):
            return _ok_result(
                cmd,
                {"service": {"status": "ok", "items": [{"title": "在读证明办理指南"}]}},
            )
        if cmd[:2] == ("yourtj", "courses"):
            return _ok_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "total": 1,
                        "scope": "共匹配 1 门课程",
                        "items": [{"id": 14775, "title": "软件工程", "rating_avg": 4.5}],
                    }
                },
            )
        if cmd[:2] == ("yourtj", "wiki"):
            return _ok_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [{"title": "图书馆自习指南", "path": "lib/index"}],
                    }
                },
            )
        raise AssertionError(f"Unhandled cmd: {cmd}")

    set_runner(StubTongjiRunner(handler))

    # Public overview handles partial subcall timeouts gracefully.
    overview_resp = campus_client.get("/api/v1/campus-services/overview")
    assert overview_resp.status_code == 200
    ov = overview_resp.json()
    assert ov["status"] == "partial"
    assert ov["data"]["calendar_week"]["week"] == 15
    assert ov["data"]["library_hours_siping"] is not None
    assert ov["data"]["library_hours_jiading"] is None
    assert ov["data"]["clinic_guide"]["title"] == "校医院就医指南"
    assert ov["data"]["shuttle_hint"]["routes"]

    # Public browserless search + YourTJ disclaimer checks (no auth required).
    books = campus_client.get("/api/v1/campus-services/library/books", params={"keyword": "算法"})
    assert books.status_code == 200 and books.json()["data"]["items"][0]["title"] == "算法导论"

    notices = campus_client.get("/api/v1/campus-services/notices", params={"keyword": "讲座"})
    assert notices.status_code == 200 and len(notices.json()["data"]["items"]) == 1

    guides = campus_client.get(
        "/api/v1/campus-services/service-guides", params={"keyword": "在读证明"}
    )
    assert guides.status_code == 200 and len(guides.json()["data"]["items"]) == 1

    ytj_courses = campus_client.get(
        "/api/v1/campus-services/yourtj/courses",
        params={"keyword": "软件工程"},
    )
    assert ytj_courses.status_code == 200
    assert ytj_courses.json()["notice"] == YOURTJ_COMMUNITY_NOTICE
    assert ytj_courses.json()["data"]["items"][0]["id"] == 14775

    ytj_wiki = campus_client.get(
        "/api/v1/campus-services/yourtj/wiki",
        params={"keyword": "图书馆"},
    )
    assert ytj_wiki.status_code == 200
    assert ytj_wiki.json()["notice"] == YOURTJ_COMMUNITY_NOTICE

    # GuardG0 enforces 401 on all personal endpoints before login.
    protected_paths = [
        "/api/v1/campus-services/connections",
        "/api/v1/campus-services/today",
        "/api/v1/campus-services/timetable",
        "/api/v1/campus-services/academics",
        "/api/v1/campus-services/assignments",
        "/api/v1/campus-services/library/seats",
        "/api/v1/campus-services/card",
    ]
    for path in protected_paths:
        assert campus_client.get(path).status_code == 401

    # Authenticate via Tongji IAM endpoint.
    login = campus_client.post(
        "/api/v1/auth/tongji/login", json={"site": "jw", "interactive": False}
    )
    assert login.status_code == 200

    # All personal endpoints succeed with distilled structures.
    conn = campus_client.get("/api/v1/campus-services/connections")
    assert conn.status_code == 200 and conn.json()["data"]["sites"]["jw"] == "authenticated"

    today = campus_client.get("/api/v1/campus-services/today")
    assert today.status_code == 200
    today_data = today.json()["data"]
    assert today_data["courses_today"][0]["title"] == "软件工程"
    assert today_data["assignments_due_today"][0]["title"] == "第16周实验"
    assert "jw" in today_data["raw_sources"] and "canvas" in today_data["raw_sources"]

    tt = campus_client.get("/api/v1/campus-services/timetable", params={"week": "next"})
    assert tt.status_code == 200 and tt.json()["data"]["week"] == "next"

    acad = campus_client.get("/api/v1/campus-services/academics")
    assert acad.status_code == 200
    assert acad.json()["data"]["grades"][0]["course"] == "编译原理"
    assert acad.json()["data"]["credits"][0]["earned"] == 48

    asgn_up = campus_client.get("/api/v1/campus-services/assignments", params={"scope": "upcoming"})
    assert asgn_up.status_code == 200 and asgn_up.json()["data"]["scope"] == "upcoming"
    asgn_over = campus_client.get(
        "/api/v1/campus-services/assignments", params={"scope": "overdue"}
    )
    assert asgn_over.status_code == 200 and asgn_over.json()["data"]["scope"] == "overdue"

    seats = campus_client.get("/api/v1/campus-services/library/seats")
    assert seats.status_code == 200
    assert seats.json()["status"] == "partial"
    assert seats.json()["data"]["seats"][0]["available"] == 120
    assert seats.json()["data"]["loans"] == []

    card = campus_client.get("/api/v1/campus-services/card")
    assert card.status_code == 200 and card.json()["data"]["balance"]["balance"] == "86.50"

    # ADR-004: Zero personal tongji-cli payloads written to PostgreSQL/SQLite tables.
    assert db_session.scalars(select(KnowledgeEntry)).all() == []
    assert db_session.scalars(select(DocumentChunk)).all() == []
    assert db_session.scalars(select(QaTurn)).all() == []


# ---------------------------------------------------------------------------
# 4. Assistant natural-language tool router (`tools.py`)
# ---------------------------------------------------------------------------


def test_route_and_execute_tongji_tools_maps_intents_and_respects_allow_personal() -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("calendar", "week"):
            return _ok_result(
                cmd,
                {
                    "calendar": {
                        "status": "ok",
                        "items": [
                            {"semester": "2026-2027第1学期", "week": 15, "date": "2026-12-25"}
                        ],
                    }
                },
            )
        if cmd[0] == "today":
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "authenticated",
                        "items": [
                            {
                                "title": "操作系统",
                                "period": "1-2节",
                                "locations_as_listed": "济事楼417",
                            }
                        ],
                    },
                    "canvas": {"status": "authenticated", "items": []},
                },
            )
        if cmd[:2] == ("jw", "grades"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "authenticated",
                        "items": [{"course": "操作系统", "grade": "良"}],
                    }
                },
            )
        if cmd[:2] == ("bus", "next"):
            return _ok_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [{"from": "嘉定", "to": "四平", "departure": "12:30"}],
                    }
                },
            )
        if cmd[:2] == ("bus", "shuttle"):
            return _ok_result(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [{"from": "封浜", "to": "嘉定", "departure": "08:15"}],
                    }
                },
            )
        if cmd[:2] == ("yourtj", "courses"):
            return _ok_result(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [{"title": "软件工程", "rating_avg": 4.2, "teacher": "张三"}],
                    }
                },
            )
        if cmd[:2] == ("yourtj", "wiki"):
            return _ok_result(
                cmd,
                {"yourtj": {"status": "ok", "items": [{"title": "嘉定宿舍攻略"}]}},
            )
        if cmd[:2] == ("library", "hours"):
            return _ok_result(
                cmd,
                {
                    "library": {
                        "status": "ok",
                        "items": [{"branch": "嘉定图书馆", "hours": "08:00-22:00"}],
                    }
                },
            )
        if cmd[:2] == ("clinic", "hours"):
            return _ok_result(
                cmd,
                {
                    "clinic": {
                        "status": "ok",
                        "items": [{"department": "内科", "hours": "周一至周五"}],
                    }
                },
            )
        if cmd[:2] == ("service", "find"):
            return _ok_result(
                cmd,
                {"service": {"status": "ok", "items": [{"title": "在读证明"}]}},
            )
        raise AssertionError(f"Unexpected routed command: {cmd}")

    stub = StubTongjiRunner(handler)

    # Personal query allowed -> executes `today`
    traces_personal = route_and_execute_tongji_tools(
        "今天有什么课？", allow_personal=True, runner=stub
    )
    assert len(traces_personal) == 1
    assert traces_personal[0].tool_name == "today_schedule"
    assert traces_personal[0].source_kind == "official_tongji"
    assert "操作系统" in traces_personal[0].summary_text

    # Personal query disallowed -> skips personal tools completely!
    stub.calls.clear()
    traces_blocked = route_and_execute_tongji_tools(
        "今天有什么课，另外查一下我的成绩",
        allow_personal=False,
        runner=stub,
    )
    assert traces_blocked == []
    assert stub.calls == []

    # Public + community queries work even when allow_personal=False
    traces_mixed = route_and_execute_tongji_tools(
        "现在是第几教学周？软件工程评课怎么样？",
        allow_personal=False,
        runner=stub,
    )
    assert [t.tool_name for t in traces_mixed] == ["calendar_week", "yourtj_courses"]
    assert traces_mixed[0].source_kind == "official_tongji"
    assert traces_mixed[1].source_kind == "community_yourtj"
    assert "YourTJ" in traces_mixed[1].summary_text

    # Bus inter-campus and metro shuttle routing
    traces_bus = route_and_execute_tongji_tools(
        "嘉定到四平下一班校车几点？", allow_personal=False, runner=stub
    )
    assert traces_bus[0].tool_name == "bus_next"
    assert stub.calls[-1] == ("bus", "next", "--from", "嘉定", "--to", "四平")

    traces_shuttle = route_and_execute_tongji_tools(
        "14号线封浜短驳车时刻", allow_personal=False, runner=stub
    )
    assert traces_shuttle[0].tool_name == "bus_shuttle"
    assert stub.calls[-1] == ("bus", "shuttle", "--line", "14", "--from", "封浜")

    # Library hours + clinic department + YourTJ wiki + service guide
    traces_pub = route_and_execute_tongji_tools(
        "嘉定图书馆几点开门？校医院内科门诊时间？",
        allow_personal=False,
        runner=stub,
    )
    assert [t.tool_name for t in traces_pub] == ["library_hours", "clinic_hours"]

    traces_wiki = route_and_execute_tongji_tools(
        "同济宿舍攻略 wiki", allow_personal=False, runner=stub
    )
    assert traces_wiki[0].tool_name == "yourtj_wiki"
    assert traces_wiki[0].source_kind == "community_yourtj"

    traces_svc = route_and_execute_tongji_tools(
        "在读证明怎么办理？", allow_personal=False, runner=stub
    )
    assert traces_svc[0].tool_name == "service_find"
    assert traces_svc[0].source_kind == "official_tongji"


def test_tool_router_covers_remaining_intents_and_login_required_summary() -> None:
    def handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:2] == ("jw", "timetable"):
            return _ok_result(cmd, {"jw": {"status": "login_required"}}, status="login_required")
        if cmd[:2] == ("canvas", "assignments"):
            return _ok_result(
                cmd,
                {
                    "canvas": {
                        "status": "authenticated",
                        "items": [{"title": "编译实验", "due": "2026-12-20"}],
                    }
                },
            )
        if cmd[:2] == ("library", "search"):
            return _ok_result(
                cmd,
                {"library": {"status": "ok", "items": [{"title": "深入理解计算机系统"}]}},
            )
        if cmd[:2] == ("library", "loans"):
            return _ok_result(cmd, {"library": {"status": "authenticated", "items": []}})
        if cmd[:3] == ("library", "seats", "availability"):
            return _ok_result(
                cmd,
                {
                    "library": {
                        "status": "authenticated",
                        "items": [{"branch": "四平图书馆", "available": 42, "total": 200}],
                    }
                },
            )
        if cmd[:2] == ("card", "balance"):
            return _ok_result(
                cmd,
                {"card": {"status": "authenticated", "items": [{"balance": "50.00"}]}},
            )
        if cmd[:2] == ("notices", "search"):
            return _ok_result(
                cmd,
                {
                    "notices": {
                        "status": "ok",
                        "items": [{"title": "奖学金评定通知", "date": "2026-12-20"}],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    stub = StubTongjiRunner(handler)

    tt_traces = route_and_execute_tongji_tools("下周课表是什么？", allow_personal=True, runner=stub)
    assert tt_traces[0].tool_name == "jw_timetable_next"
    assert tt_traces[0].status == "login_required"
    assert "统一身份认证" in tt_traces[0].summary_text

    asgn_traces = route_and_execute_tongji_tools(
        "我有哪些逾期没交的作业？", allow_personal=True, runner=stub
    )
    assert asgn_traces[0].tool_name == "canvas_assignments_overdue"
    assert "编译实验" in asgn_traces[0].summary_text

    book_traces = route_and_execute_tongji_tools(
        "图书馆有没有《深入理解计算机系统》这本书？查书",
        allow_personal=False,
        runner=stub,
    )
    assert book_traces[0].tool_name == "library_search"
    assert stub.calls[-1] == ("library", "search", "深入理解计算机系统")

    loan_traces = route_and_execute_tongji_tools("我借了哪些书？", allow_personal=True, runner=stub)
    assert loan_traces[0].tool_name == "library_loans"
    assert "0 条" in loan_traces[0].summary_text

    seat_traces = route_and_execute_tongji_tools(
        "图书馆今天还有余座吗？", allow_personal=True, runner=stub
    )
    assert seat_traces[0].tool_name == "library_seats"
    assert "42" in seat_traces[0].summary_text

    card_traces = route_and_execute_tongji_tools(
        "查一下我的一卡通余额", allow_personal=True, runner=stub
    )
    assert card_traces[0].tool_name == "card_balance"
    assert "50.00" in card_traces[0].summary_text

    notice_traces = route_and_execute_tongji_tools(
        "查一下奖学金通知", allow_personal=False, runner=stub
    )
    assert notice_traces[0].tool_name == "notices_search"
    assert "奖学金评定通知" in notice_traces[0].summary_text


def test_combined_app_openapi_includes_tongji_iam_and_campus_adapter_routes() -> None:
    app = create_app()
    schema = app.openapi()
    paths = set(schema["paths"].keys())
    expected = {
        "/api/v1/auth/tongji/status",
        "/api/v1/auth/tongji/login",
        "/api/v1/public/calendar",
        "/api/v1/campus-services/overview",
        "/api/v1/campus-services/connections",
        "/api/v1/campus-services/today",
        "/api/v1/campus-services/timetable",
        "/api/v1/campus-services/academics",
        "/api/v1/campus-services/jw/notices",
        "/api/v1/campus-services/jw/notices/{notice_id}",
        "/api/v1/campus-services/jw/schemes",
        "/api/v1/campus-services/jw/schemes/{scheme_id}",
        "/api/v1/campus-services/jw/exams",
        "/api/v1/campus-services/assignments",
        "/api/v1/campus-services/library/seats",
        "/api/v1/campus-services/library/books",
        "/api/v1/campus-services/card",
        "/api/v1/campus-services/notices",
        "/api/v1/campus-services/notices/latest",
        "/api/v1/campus-services/service-guides",
        "/api/v1/campus-services/yourtj/courses",
        "/api/v1/campus-services/yourtj/wiki",
    }
    assert expected.issubset(paths)


def test_jw_notices_schemes_exams_and_latest_public_notices_endpoints(
    campus_client: TestClient,
) -> None:
    def _handler(cmd: tuple[str, ...], _timeout: float | None) -> CliRunResult:
        if cmd[:3] == ("jw", "notices", "list"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "ok",
                        "items": [
                            {"id": "n-100", "title": "2026春选课通知", "date": "2026-04-01"}
                        ],
                    }
                },
            )
        if cmd[:3] == ("jw", "notices", "show"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "ok",
                        "items": [
                            {
                                "id": cmd[3],
                                "title": "2026春选课通知",
                                "date": "2026-04-01",
                                "body": "选课正文详情",
                                "links": [],
                                "attachments": ["附件.pdf"],
                            }
                        ],
                    }
                },
            )
        if cmd[:3] == ("jw", "schemes", "list"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "ok",
                        "items": [{"id": "sch-1", "名称": "软件工程培养方案", "年级": "2023"}],
                    }
                },
            )
        if cmd[:3] == ("jw", "schemes", "show"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "ok",
                        "items": [
                            {
                                "id": cmd[3],
                                "名称": "软件工程培养方案",
                                "章节": [{"标题": "培养目标", "正文": "目标说明", "表格": []}],
                            }
                        ],
                    }
                },
            )
        if cmd[:2] == ("jw", "exams"):
            return _ok_result(
                cmd,
                {
                    "jw": {
                        "status": "ok",
                        "items": [{"课程名称": "编译原理", "考试时间": "2026-06-18 09:00"}],
                    }
                },
            )
        if cmd[:2] == ("notices", "list"):
            return _ok_result(
                cmd,
                {
                    "notices": {
                        "status": "ok",
                        "items": [
                            {
                                "title": "本科生院教学安排",
                                "date": "2026-04-01",
                                "source": "本科生院",
                                "url": "https://bksy.tongji.edu.cn/1",
                            }
                        ],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {cmd}")

    stub = StubTongjiRunner(_handler)
    set_runner(stub)

    # Public latest notices endpoint works without login
    latest_resp = campus_client.get("/api/v1/campus-services/notices/latest?source=undergraduate")
    assert latest_resp.status_code == 200
    assert latest_resp.json()["data"]["items"][0]["title"] == "本科生院教学安排"

    # Personal 1系统 notices / schemes / exams require authentication
    assert campus_client.get("/api/v1/campus-services/jw/notices").status_code == 401
    assert campus_client.get("/api/v1/campus-services/jw/schemes").status_code == 401
    assert campus_client.get("/api/v1/campus-services/jw/exams").status_code == 401

    # Authenticate via mock callback
    cb = campus_client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:u-jw-tb:同济同学:user"},
        follow_redirects=False,
    )
    assert cb.status_code in (200, 302, 307)

    notices_resp = campus_client.get("/api/v1/campus-services/jw/notices?search=选课")
    assert notices_resp.status_code == 200
    assert notices_resp.json()["data"]["items"][0]["id"] == "n-100"
    assert ("jw", "notices", "list", "--search", "选课") in stub.calls

    detail_resp = campus_client.get("/api/v1/campus-services/jw/notices/n-100")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["data"]["item"]["body"] == "选课正文详情"

    schemes_resp = campus_client.get("/api/v1/campus-services/jw/schemes")
    assert schemes_resp.status_code == 200
    assert schemes_resp.json()["data"]["items"][0]["名称"] == "软件工程培养方案"

    scheme_detail_resp = campus_client.get("/api/v1/campus-services/jw/schemes/sch-1")
    assert scheme_detail_resp.status_code == 200
    assert scheme_detail_resp.json()["data"]["item"]["章节"][0]["标题"] == "培养目标"

    exams_resp = campus_client.get("/api/v1/campus-services/jw/exams")
    assert exams_resp.status_code == 200
    assert exams_resp.json()["data"]["items"][0]["课程名称"] == "编译原理"

    # Mutating nested subcommand `jw schemes image` stays strictly forbidden
    with pytest.raises(CommandNotAllowedError):
        classify_whitelisted_command(["jw", "schemes", "image", "sch-1"])
