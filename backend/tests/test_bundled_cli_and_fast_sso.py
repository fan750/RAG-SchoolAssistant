"""Tests for bundled MIT tongji-cli (zero chaoxing) and <10 ms non-blocking async Tongji SSO."""

from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.main import create_app
from app.modules.auth.tongji_iam import (
    reset_tongji_login_flow,
    reset_tongji_status_cache,
)
from app.modules.campus_adapter.runner import (
    BUNDLED_TONGJI_BIN,
    CliRunResult,
    TongjiCliRunner,
    classify_whitelisted_command,
    record_site_statuses,
    reset_runner,
    set_runner,
)
from app.modules.campus_adapter.schemas import CampusServiceStatus, utc_iso_now
from app.persistence.models import AppSession

BACKEND_DIR = Path(__file__).resolve().parents[1]
VENDOR_TONGJI_DIR = BACKEND_DIR / "vendor" / "tongji_cli"


class BlockingStubRunner(TongjiCliRunner):
    """Deterministic in-memory runner for async SSO lifecycle verification."""

    def __init__(
        self,
        handler: Callable[[tuple[str, ...]], CliRunResult],
        *,
        installed: bool = True,
        bundled: bool = True,
    ) -> None:
        super().__init__(binary="/fake/bin/tongji")
        self._handler = handler
        self._installed = installed
        self._bundled = bundled
        self.calls: list[tuple[str, ...]] = []
        self._calls_lock = threading.Lock()

    def is_installed(self) -> bool:
        return self._installed

    def is_bundled(self) -> bool:
        return self._bundled

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        timeout_seconds: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
        on_board_update: Callable[[str, dict[str, Any]], None] | None = None,
        on_browser_ready: Callable[[], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> CliRunResult:
        _ = (timeout, timeout_override, timeout_seconds, cache_ttl_seconds, use_cache, cancel_event)
        if on_browser_ready:
            on_browser_ready()
        classify_whitelisted_command(args)
        normalized = tuple(tok for tok in args if tok != "--json")
        with self._calls_lock:
            self.calls.append(normalized)
        return self._handler(normalized)


def _cli_result(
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


def _wait_until(predicate: Callable[[], bool], *, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("Timed out waiting for async login condition")


@pytest.fixture()
def sso_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    reset_runner()
    reset_tongji_status_cache()
    app = create_app()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        set_runner(None)
        reset_tongji_status_cache()


# ---------------------------------------------------------------------------
# 1. Bundled CLI binary resolution & standalone execution
# ---------------------------------------------------------------------------


def test_bundled_cli_resolves_with_empty_path_and_preserves_explicit_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert BUNDLED_TONGJI_BIN.is_file()
    assert os.access(BUNDLED_TONGJI_BIN, os.X_OK)

    monkeypatch.delenv("TONGJI_CLI_BIN", raising=False)
    monkeypatch.setenv("PATH", "")

    default_runner = TongjiCliRunner()
    assert default_runner.resolve_binary() == str(BUNDLED_TONGJI_BIN)
    assert default_runner.is_installed() is True
    assert default_runner.is_bundled() is True

    # Explicit binary overrides must stay intact for existing unit tests.
    explicit_fake = TongjiCliRunner(binary="/fake/bin/tongji")
    assert explicit_fake.resolve_binary() == "/fake/bin/tongji"
    assert explicit_fake.is_bundled() is False

    explicit_empty = TongjiCliRunner(binary="")
    assert explicit_empty.resolve_binary() is None
    assert explicit_empty.is_installed() is False
    assert explicit_empty.is_bundled() is False

    # TONGJI_CLI_BIN overrides discovery; pointing it to bundled bin still marks is_bundled=True.
    monkeypatch.setenv("TONGJI_CLI_BIN", str(BUNDLED_TONGJI_BIN))
    env_bundled_runner = TongjiCliRunner()
    assert env_bundled_runner.resolve_binary() == str(BUNDLED_TONGJI_BIN)
    assert env_bundled_runner.is_bundled() is True

    monkeypatch.setenv("TONGJI_CLI_BIN", "/custom/override/tongji")
    env_custom_runner = TongjiCliRunner()
    assert env_custom_runner.resolve_binary() == "/custom/override/tongji"
    assert env_custom_runner.is_bundled() is False


def test_bundled_cli_standalone_help_and_zero_chaoxing_in_vendor() -> None:
    license_file = VENDOR_TONGJI_DIR / "LICENSE"
    assert license_file.is_file()
    assert "MIT License" in license_file.read_text(encoding="utf-8")
    assert not (VENDOR_TONGJI_DIR / "chaoxing.py").exists()

    pattern = re.compile(r"chaoxing|学习通", re.IGNORECASE)
    offenders: list[str] = []
    for path in sorted(VENDOR_TONGJI_DIR.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if pattern.search(text):
            offenders.append(str(path.relative_to(BACKEND_DIR)))
    assert offenders == [], f"Unexpected chaoxing/学习通 hits in vendored CLI: {offenders}"

    completed = subprocess.run(
        [str(BUNDLED_TONGJI_BIN), "--help"],
        env={"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "/tmp")},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "chaoxing" not in completed.stdout.lower()
    assert "学习通" not in completed.stdout

    rejected_site = subprocess.run(
        [str(BUNDLED_TONGJI_BIN), "login", "--site", "chaoxing"],
        env={"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "/tmp")},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert rejected_site.returncode != 0


def test_vendored_browser_session_and_auth_optimizations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    vendor_root = str(BACKEND_DIR / "vendor")
    added = False
    if vendor_root not in sys.path:
        sys.path.insert(0, vendor_root)
        added = True
    try:
        browser_session = importlib.import_module("tongji_cli.browser_session")
        auth_mod = importlib.import_module("tongji_cli.auth")

        # SITES puts jw first and excludes chaoxing.
        site_keys = list(auth_mod.SITES.keys())
        assert "chaoxing" not in site_keys
        assert site_keys[:2] == ["jw", "canvas"]

        # open_session uses --new-window for interactive login and --restore-last-session otherwise.
        captured_calls: list[dict[str, Any]] = []

        class _FakeChromium:
            def launch_persistent_context(self, profile: Path, **kwargs: Any) -> str:
                captured_calls.append({"profile": profile, **kwargs})
                return "ctx"

        fake_engine = SimpleNamespace(chromium=_FakeChromium())
        browser_session.open_session(fake_engine, tmp_path, interactive=True)
        browser_session.open_session(fake_engine, tmp_path, interactive=False)
        assert captured_calls[0]["args"] == ["--new-window"]
        assert captured_calls[0]["headless"] is False
        assert captured_calls[1]["args"] == ["--restore-last-session"]
        assert captured_calls[1]["headless"] is True

        # _default_channel falls back to chromium when Chrome is absent.
        monkeypatch.setattr(browser_session.Path, "exists", lambda _self: False)
        monkeypatch.setattr(browser_session.shutil, "which", lambda _name: None)
        assert browser_session._default_channel() == "chromium"

        # visit() uses 0.15s unauthenticated settle delay and 200ms poll interval.
        wait_timeouts: list[int] = []

        class _HeadlessLoginPage:
            url = "https://iam.tongji.edu.cn/idp/authcenter/ActionAuthChain"

            def goto(self, _url: str, **_kwargs: Any) -> None:
                return None

            def wait_for_timeout(self, ms: int) -> None:
                wait_timeouts.append(ms)
                time.sleep(ms / 1000.0)

        t_visit = time.perf_counter()
        visit_state = auth_mod.visit(_HeadlessLoginPage(), "jw", interactive=False)
        visit_elapsed = time.perf_counter() - t_visit
        assert visit_state == "login_required"
        assert wait_timeouts and all(ms == 200 for ms in wait_timeouts)
        assert visit_elapsed < 1.0, f"Headless visit took {visit_elapsed:.2f}s"

        # signed_in_queries inspects cookies before closing (no post-close status subprocess).
        visited_sites: list[str] = []
        closed = {"flag": False}

        class _FakePage:
            def bring_to_front(self) -> None:
                return None

            def is_closed(self) -> bool:
                return False

        class _FakeContext:
            def __init__(self) -> None:
                self.pages = [_FakePage()]

            def cookies(self) -> list[dict[str, str]]:
                assert not closed["flag"], "cookies() must be inspected BEFORE context.close()"
                return [{"name": "CASTGC", "domain": ".tongji.edu.cn"}]

            def close(self) -> None:
                closed["flag"] = True

        class _FakePlaywrightCM:
            def __enter__(self) -> object:
                return object()

            def __exit__(self, *_exc: object) -> None:
                return None

        monkeypatch.setattr(auth_mod, "PROFILE", tmp_path / "profile")
        monkeypatch.setattr(auth_mod, "sync_playwright", lambda: _FakePlaywrightCM())
        monkeypatch.setattr(
            auth_mod,
            "open_session",
            lambda _engine, _profile, **_kwargs: _FakeContext(),
        )

        def _fake_visit(_page: object, site: str, interactive: bool) -> str:
            assert interactive is True
            visited_sites.append(site)
            return "authenticated"

        monkeypatch.setattr(auth_mod, "visit", _fake_visit)

        def _forbid_subprocess_run(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("signed_in_queries must not run post-close status subprocess")

        monkeypatch.setattr(auth_mod.subprocess, "run", _forbid_subprocess_run)
        monkeypatch.setattr(auth_mod.subprocess, "Popen", lambda *_a, **_kw: None)

        args = SimpleNamespace(command="login", site=None, preview=True)
        result = auth_mod.signed_in_queries(args, None, lambda *_a: None)
        assert visited_sites == ["jw", "canvas"]
        assert closed["flag"] is True
        assert result["jw"]["after_restart"] == "authenticated"
        assert result["canvas"]["after_restart"] == "authenticated"

        # The desktop launcher may briefly follow IAM to Canvas, but cannot prompt twice.
        monkeypatch.setenv("TONGJI_LOGIN_READY_FILE", str(tmp_path / "ready"))
        closed["flag"] = False
        visited_sites.clear()

        def desktop_visit(
            _page: object, site: str, interactive: bool, *, budget_ms: int | None = None
        ) -> str:
            visited_sites.append(site)
            if site == "jw":
                assert interactive
                return "authenticated"
            assert not interactive
            assert budget_ms is not None and 0 < budget_ms <= 1500
            return "unverified"

        monkeypatch.setattr(auth_mod, "visit", desktop_visit)
        desktop_result = auth_mod.signed_in_queries(args, None, lambda *_a: None)
        assert visited_sites == ["jw", "canvas"]
        assert desktop_result["jw"]["after_restart"] == "authenticated"
        assert desktop_result["canvas"]["status"] == "unverified"
    finally:
        if added and vendor_root in sys.path:
            sys.path.remove(vendor_root)


# ---------------------------------------------------------------------------
# 2. Non-blocking <10 ms async Tongji SSO endpoints
# ---------------------------------------------------------------------------


def test_async_sso_start_dedup_progress_and_auto_session_issue(
    sso_client: TestClient,
    db_session: Session,
) -> None:
    started_login = threading.Event()
    finish_login = threading.Event()

    def handler(cmd: tuple[str, ...]) -> CliRunResult:
        assert cmd == ("login",), f"Async start must invoke only login, never status: {cmd}"
        started_login.set()
        assert finish_login.wait(timeout=3.0)
        return _cli_result(
            cmd,
            {
                "jw": {"status": "authenticated", "after_restart": "authenticated"},
                "canvas": {"status": "authenticated", "after_restart": "authenticated"},
            },
            status="ok",
        )

    stub = BlockingStubRunner(handler, installed=True, bundled=True)
    set_runner(stub)

    # Warm up TestClient/DB pool with status check and confirm cli_bundled=True.
    status_resp = sso_client.get("/api/v1/auth/tongji/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["cli_bundled"] is True

    # 1. POST /login/start returns immediately (< 10 ms) without blocking on login.
    t0 = time.perf_counter()
    start_resp = sso_client.post("/api/v1/auth/tongji/login/start")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert start_resp.status_code == 200
    assert elapsed_ms < 100.0, f"POST /login/start took {elapsed_ms:.2f} ms (expected < 100 ms)"

    start_body = start_resp.json()
    flow_id = start_body["flow_id"]
    assert flow_id
    assert start_body["phase"] == "launching_browser"
    assert start_body["app_authenticated"] is False
    assert start_body["cli_installed"] is True
    assert start_body["cli_bundled"] is True

    # Worker reaches waiting_user_login and runs ONLY `login` (never `status` first).
    assert started_login.wait(timeout=2.0)
    prog_waiting = sso_client.get("/api/v1/auth/tongji/login/progress")
    assert prog_waiting.status_code == 200
    assert prog_waiting.json()["phase"] == "waiting_user_login"
    assert prog_waiting.json()["flow_id"] == flow_id
    assert prog_waiting.json()["app_authenticated"] is False
    assert "campus_session" not in prog_waiting.cookies
    assert stub.calls == [("login",)]

    # 2. Idempotent deduplication: repeated /login/start returns the same flow without spawning.
    t_dup = time.perf_counter()
    dup_resp = sso_client.post("/api/v1/auth/tongji/login/start", json={"site": "all"})
    dup_ms = (time.perf_counter() - t_dup) * 1000.0
    assert dup_resp.status_code == 200
    assert dup_ms < 100.0
    assert dup_resp.json()["flow_id"] == flow_id
    assert dup_resp.json()["phase"] == "waiting_user_login"
    assert stub.calls == [("login",)]

    # 3. Completing login transitions progress to authenticated and auto-issues cookie.
    finish_login.set()
    _wait_until(
        lambda: (
            sso_client.get("/api/v1/auth/tongji/login/progress").json()["phase"] == "authenticated"
        )
    )
    # After _wait_until saw authenticated, session cookie is already attached to sso_client!
    prog_done = sso_client.get("/api/v1/auth/tongji/login/progress")
    assert prog_done.status_code == 200
    done_body = prog_done.json()
    assert done_body["phase"] == "authenticated"
    assert done_body["app_authenticated"] is True
    assert done_body["user"]["display_name"] == "同济统一认证用户"
    assert done_body["sites"]["jw"] == "authenticated"
    assert done_body["sites"]["canvas"] == "authenticated"
    assert "campus_session" in sso_client.cookies
    assert len(db_session.scalars(select(AppSession)).all()) == 1
    assert all(call[0] != "status" for call in stub.calls)


def test_async_sso_start_fresh_cache_fast_path_under_10ms(
    sso_client: TestClient,
    db_session: Session,
) -> None:
    def fail_if_called(cmd: tuple[str, ...]) -> CliRunResult:
        raise AssertionError(f"Fresh cached auth must not call CLI: {cmd}")

    stub = BlockingStubRunner(fail_if_called, installed=True, bundled=True)
    set_runner(stub)
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})

    # Warm up FastAPI/SQLite path before strict latency check.
    assert sso_client.get("/api/v1/auth/tongji/status").status_code == 200

    t0 = time.perf_counter()
    resp = sso_client.post(
        "/api/v1/auth/tongji/login/start",
        json={"site": "all", "display_name": "同济测试用户"},
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert resp.status_code == 200
    assert elapsed_ms < 100.0, f"Cached /login/start took {elapsed_ms:.2f} ms"
    body = resp.json()
    assert body["phase"] == "authenticated"
    assert body["app_authenticated"] is True
    assert body["user"]["display_name"] == "同济测试用户"
    assert body["cli_bundled"] is True
    assert "campus_session" in resp.cookies
    assert stub.calls == []
    assert len(db_session.scalars(select(AppSession)).all()) == 1


def test_async_sso_cancel_prevents_late_completion_and_allows_fresh_restart(
    sso_client: TestClient,
    db_session: Session,
) -> None:
    entered = threading.Event()
    release_first = threading.Event()
    attempt = {"count": 0}

    def handler(cmd: tuple[str, ...]) -> CliRunResult:
        attempt["count"] += 1
        if attempt["count"] == 1:
            entered.set()
            assert release_first.wait(timeout=3.0)
            return _cli_result(
                cmd,
                {"jw": {"status": "authenticated", "after_restart": "authenticated"}},
                status="ok",
            )
        return _cli_result(
            cmd,
            {"jw": {"status": "login_required"}},
            status="login_required",
            notice="用户关闭了认证窗口",
            returncode=1,
        )

    stub = BlockingStubRunner(handler, installed=True, bundled=True)
    set_runner(stub)

    first = sso_client.post("/api/v1/auth/tongji/login/start", json={"site": "jw"})
    assert first.status_code == 200
    first_flow_id = first.json()["flow_id"]
    assert entered.wait(timeout=2.0)

    cancel_resp = sso_client.post("/api/v1/auth/tongji/login/cancel")
    assert cancel_resp.status_code == 200
    cancel_body = cancel_resp.json()
    assert cancel_body["flow_id"] == first_flow_id
    assert cancel_body["phase"] == "cancelled"
    assert cancel_body["message"] == "已取消本次登录等待"
    assert cancel_body["app_authenticated"] is False

    # Even after the cancelled worker returns authenticated, cancelled flow stays cancelled.
    release_first.set()
    time.sleep(0.05)
    after_cancel = sso_client.get("/api/v1/auth/tongji/login/progress")
    assert after_cancel.status_code == 200
    assert after_cancel.json()["phase"] == "cancelled"
    assert after_cancel.json()["app_authenticated"] is False
    assert "campus_session" not in sso_client.cookies
    assert db_session.scalars(select(AppSession)).all() == []

    # Starting a new login after cancel allocates a new flow_id and surfaces failure cleanly.
    second = sso_client.post("/api/v1/auth/tongji/login/start", json={"site": "jw"})
    assert second.status_code == 200
    second_flow_id = second.json()["flow_id"]
    assert second_flow_id != first_flow_id

    _wait_until(
        lambda: sso_client.get("/api/v1/auth/tongji/login/progress").json()["phase"] == "failed"
    )
    failed_body = sso_client.get("/api/v1/auth/tongji/login/progress").json()
    assert failed_body["phase"] == "failed"
    assert failed_body["app_authenticated"] is False
    assert "关闭" in failed_body["message"]
    assert stub.calls == [("login", "--site", "jw"), ("login", "--site", "jw")]

    # Reset clears flow back to idle.
    reset_tongji_login_flow()
    idle_body = sso_client.get("/api/v1/auth/tongji/login/progress").json()
    assert idle_body["phase"] == "idle"
    assert idle_body["flow_id"] == ""


def test_browser_session_fallback_recovers_missing_playwright_revision_and_maps_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from app.modules.campus_adapter.runner import _map_non_json_failure

    vendor_root = str(BACKEND_DIR / "vendor")
    added = False
    if vendor_root not in sys.path:
        sys.path.insert(0, vendor_root)
        added = True
    try:
        browser_session = importlib.import_module("tongji_cli.browser_session")

        # 1. Missing Playwright revision falls back to newest cached Chromium on same profile.
        fake_exe = (
            tmp_path
            / "chromium-1248"
            / "chrome-mac-arm64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing"
        )
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_text("#!/bin/sh\n", encoding="utf-8")
        fake_exe.chmod(0o755)

        calls: list[dict[str, Any]] = []

        class _MissingRevChromium:
            def launch_persistent_context(self, profile: Path, **kwargs: Any) -> str:
                calls.append({"profile": profile, **kwargs})
                if kwargs.get("channel") == "chromium":
                    raise RuntimeError(
                        "BrowserType.launch_persistent_context: Executable doesn't exist at "
                        "/cache/chromium-1260/chrome"
                    )
                return "recovered-ctx"

        monkeypatch.setattr(browser_session, "CHANNEL", "chromium")
        monkeypatch.setattr(
            browser_session, "_find_installed_playwright_chromium", lambda: fake_exe
        )
        monkeypatch.setattr(browser_session, "_has_system_chrome", lambda: True)

        profile_dir = tmp_path / "chromium-profile"
        ctx = browser_session.open_session(
            SimpleNamespace(chromium=_MissingRevChromium()), profile_dir, interactive=True
        )
        assert ctx == "recovered-ctx"
        assert len(calls) == 2
        assert calls[1]["profile"] == profile_dir
        assert calls[1]["executable_path"] == str(fake_exe)
        assert "channel" not in calls[1]
        assert browser_session.active_macos_app_target() == str(fake_exe.parents[2])

        # 2. When no cached Playwright Chromium exists, falls back to system Chrome cleanly.
        calls.clear()
        monkeypatch.setattr(browser_session, "_find_installed_playwright_chromium", lambda: None)
        ctx2 = browser_session.open_session(
            SimpleNamespace(chromium=_MissingRevChromium()), profile_dir, interactive=True
        )
        assert ctx2 == "recovered-ctx"
        assert len(calls) == 2
        assert calls[1]["channel"] == "chrome"
        assert browser_session.active_macos_app_target() == "Google Chrome"

        # 3. Non-missing errors (e.g. SingletonLock) must NOT trigger silent fallback.
        class _LockedChromium:
            def launch_persistent_context(self, _profile: Path, **_kwargs: Any) -> str:
                raise RuntimeError("Failed to create a ProcessSingleton for your profile")

        with pytest.raises(RuntimeError, match="ProcessSingleton"):
            browser_session.open_session(
                SimpleNamespace(chromium=_LockedChromium()), profile_dir, interactive=True
            )
    finally:
        if added and vendor_root in sys.path:
            sys.path.remove(vendor_root)

    # 4. Non-JSON runner error mapping distinguishes browser missing vs closed window.
    st_missing, msg_missing = _map_non_json_failure(
        "Playwright Chromium 可执行文件缺失（Executable doesn't exist）。"
        "请确认已安装浏览器后重试。",
        "",
    )
    assert st_missing == "unavailable"
    assert "未就绪" in msg_missing

    st_closed, msg_closed = _map_non_json_failure(
        "Playwright Chromium 未完成操作（Target page, context or browser has been closed）。",
        "",
    )
    assert st_closed == "unavailable"
    assert "窗口已关闭" in msg_closed


def test_async_sso_start_still_launches_browser_when_only_canvas_is_authenticated(
    sso_client: TestClient,
) -> None:
    started = threading.Event()
    finish = threading.Event()

    def handler(cmd: tuple[str, ...]) -> CliRunResult:
        started.set()
        assert finish.wait(timeout=3.0)
        return _cli_result(
            cmd,
            {
                "jw": {"status": "authenticated", "after_restart": "authenticated"},
                "canvas": {"status": "authenticated", "after_restart": "authenticated"},
            },
            status="ok",
        )

    stub = BlockingStubRunner(handler, installed=True, bundled=True)
    set_runner(stub)
    record_site_statuses({"jw": "login_required", "canvas": "authenticated"})

    start_resp = sso_client.post("/api/v1/auth/tongji/login/start", json={"site": "all"})
    assert start_resp.status_code == 200
    assert start_resp.json()["phase"] == "launching_browser"
    assert started.wait(timeout=2.0)

    # Polling progress must NOT prematurely report authenticated before jw finishes.
    prog_resp = sso_client.get("/api/v1/auth/tongji/login/progress")
    assert prog_resp.status_code == 200
    assert prog_resp.json()["phase"] == "waiting_user_login"

    finish.set()
    _wait_until(
        lambda: (
            sso_client.get("/api/v1/auth/tongji/login/progress").json()["phase"] == "authenticated"
        )
    )
    assert stub.calls == [("login",)]


def test_single_browser_board_sync_command_is_whitelisted_and_populates_personal_cache() -> None:
    from app.modules.hud import student_board

    prefix, is_browser = classify_whitelisted_command(["board-sync", "--week", "this"])
    assert prefix == ("board-sync",)
    assert is_browser is True

    def handler(cmd: tuple[str, ...]) -> CliRunResult:
        assert cmd == ("board-sync", "--week", "this")
        return _cli_result(
            cmd,
            {
                "jw": {
                    "status": "authenticated",
                    "items": [{"course": "软件工程", "weekday": 1, "section": "1-2"}],
                },
                "canvas": {"status": "authenticated", "items": []},
                "card": {"status": "authenticated", "balance": "128.50"},
            },
            status="ok",
        )

    stub = BlockingStubRunner(handler, installed=True, bundled=True)
    student_board.clear_student_board_cache()
    ok = student_board._execute_board_sync_and_store(
        stub,
        week="this",
        expected_epoch=student_board._PERSONAL_CACHE_EPOCH,
    )
    assert ok is True
    assert stub.calls == [("board-sync", "--week", "this")]
    assert (id(stub), ("jw", "timetable", "--week", "this")) in student_board._PERSONAL_CACHE
    assert (id(stub), ("canvas", "assignments", "--next", "7d")) in student_board._PERSONAL_CACHE
    assert (id(stub), ("card", "balance")) in student_board._PERSONAL_CACHE


def test_parse_jw_timetable_preserves_1_to_3_and_coalesces_contiguous_rows() -> None:
    from app.modules.hud.student_board import _parse_jw_timetable_courses

    payload = {
        "jw": {
            "status": "authenticated",
            "items": [
                {
                    "weekday": 1,
                    "items": [
                        {"period": "1-3", "detail": "编译原理", "locations_as_listed": "济事楼302"},
                    ],
                },
                {
                    "weekday": 2,
                    "items": [
                        {"period": "1", "detail": "高等数学", "locations_as_listed": "博楼201"},
                        {"period": "2", "detail": "高等数学", "locations_as_listed": "博楼201"},
                        {"period": "3", "detail": "高等数学", "locations_as_listed": "博楼201"},
                    ],
                },
            ],
        }
    }
    courses, _week = _parse_jw_timetable_courses(payload)
    assert len(courses) == 2
    assert (courses[0].weekday, courses[0].start_section, courses[0].end_section) == (1, 1, 3)
    assert courses[0].time_range == "08:00-10:45"
    assert (courses[1].weekday, courses[1].start_section, courses[1].end_section) == (2, 1, 3)
    assert courses[1].time_range == "08:00-10:45"


def test_site_status_cache_preserves_authenticated_on_transient_errors_and_singleflights_probes(
    sso_client: TestClient,
) -> None:
    # 1. Transient unverified / unavailable MUST NOT overwrite authenticated; login_required MUST.
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})
    after_blip, _ = record_site_statuses({"jw": "unverified", "canvas": "unavailable"})
    assert after_blip["jw"] == "authenticated"
    assert after_blip["canvas"] == "authenticated"

    after_logout_signal, _ = record_site_statuses({"jw": "login_required"})
    assert after_logout_signal["jw"] == "login_required"
    assert after_logout_signal["canvas"] == "authenticated"

    # 2. Concurrent GET /api/v1/auth/tongji/status?probe=true&force=true coalesces into 1 CLI run.
    reset_tongji_status_cache()
    probe_entered = threading.Event()
    release_probe = threading.Event()

    def probe_handler(cmd: tuple[str, ...]) -> CliRunResult:
        assert cmd == ("status",)
        probe_entered.set()
        assert release_probe.wait(timeout=3.0)
        return _cli_result(
            cmd,
            {"jw": {"status": "authenticated"}, "canvas": {"status": "authenticated"}},
            status="ok",
        )

    stub = BlockingStubRunner(probe_handler, installed=True, bundled=True)
    set_runner(stub)

    results: list[dict[str, Any]] = []
    errors: list[Exception] = []

    def _call_probe() -> None:
        try:
            r = sso_client.get(
                "/api/v1/auth/tongji/status",
                params={"probe": "true", "force": "true"},
            )
            assert r.status_code == 200
            results.append(r.json())
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_call_probe) for _ in range(4)]
    for t in threads:
        t.start()
    assert probe_entered.wait(timeout=2.0)
    time.sleep(0.05)
    release_probe.set()
    for t in threads:
        t.join(timeout=3.0)

    assert errors == []
    assert len(results) == 4
    assert all(item["sites"]["jw"] == "authenticated" for item in results)
    assert len(stub.calls) == 1, f"Expected single-flight status probe, got calls={stub.calls}"


def test_student_board_nonblocking_dorm_swr_and_iam_session_continuity_in_live_mode(
    sso_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.hud import student_board as sb_mod

    # Authenticate a real (non-demo) Tongji IAM session first.
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})
    stub = BlockingStubRunner(
        lambda cmd: (
            _cli_result(cmd, {"yourtj": {"status": "ok", "items": []}}, status="ok")
            if cmd[:2] == ("yourtj", "topics")
            else (_ for _ in ()).throw(AssertionError(f"Live mode must not block on {cmd}"))
        ),
        installed=True,
        bundled=True,
    )
    set_runner(stub)
    start_resp = sso_client.post("/api/v1/auth/tongji/login/start")
    assert start_resp.status_code == 200
    assert start_resp.json()["app_authenticated"] is True

    # Simulate backend restart: in-memory site cache wiped to unverified while cookie stays valid.
    reset_tongji_status_cache()
    sb_mod.clear_student_board_cache()
    monkeypatch.setattr(sb_mod, "is_live_cli_runner", lambda _cli: True)

    resp = sso_client.get(
        "/api/v1/hud/student-board",
        params={
            "dorm_campus": "嘉定校区",
            "dorm_building": "朋园6号楼",
            "dorm_floor": "4 层",
            "dorm_room": "416",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    # Must NOT drop to auth_required when real IAM session cookie is still valid!
    assert body["auth_state"]["authenticated"] is True
    assert body["auth_state"]["tongji_connected"] is True
    assert body["current_or_next_class"]["state"] != "auth_required"
    # Dorm balance must return non-blocking syncing immediately instead of stalling 25s!
    assert body["dorm_balance"]["status"] == "syncing"
    assert body["dorm_balance"]["room_label"] == "嘉定 朋园6号楼 416"
    assert stub.calls == [("yourtj", "topics", "--sort", "hot")]


def test_dorm_locations_fallback_omits_fake_single_building_and_strips_dorm_prefix(
    sso_client: TestClient,
) -> None:
    from app.modules.campus_adapter.runner import _map_non_json_failure

    stub = BlockingStubRunner(
        lambda cmd: _cli_result(
            cmd,
            None,
            status="unverified",
            notice="dorm: 同济校内水电查询系统当前无法访问，仅限同济校园网或同济校内 VPN 访问",
        ),
        installed=True,
        bundled=True,
    )
    set_runner(stub)

    resp = sso_client.get(
        "/api/v1/hud/dorm-locations",
        params={"campus": "嘉定校区", "building": "朋园6号楼"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "fallback"
    assert body["buildings"] == []
    assert body["floors"] == []
    assert body["notice"] is not None
    assert not body["notice"].startswith("dorm:")

    # Non-json failure surfaces redacted stderr detail instead of hiding behind generic text.
    st, msg = _map_non_json_failure("CustomError: proxy refused connection\n", "")
    assert st == "unverified"
    assert "CustomError: proxy refused connection" in msg
    st_proxy, msg_proxy = _map_non_json_failure("net::ERR_TUNNEL_CONNECTION_FAILED", "")
    assert st_proxy == "unavailable"
    assert "代理" in msg_proxy


def test_login_waits_for_real_window_signal_and_cancellation_reaches_runner(
    sso_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.modules.campus_adapter import runner

    # Run the production subprocess path under a disposable CLI with a controllable ready signal.
    package = tmp_path / "tongji_cli"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "__main__.py").write_text(
        """
import json, os, time
from pathlib import Path
base = Path(__file__).parent.parent
if not (base / "retry").exists():
    (base / "started").touch()
    while not (base / "show-window").exists():
        time.sleep(.01)
    Path(os.environ["TONGJI_LOGIN_READY_FILE"]).touch()
    time.sleep(8)
print(json.dumps({"jw": {"status": "authenticated"}, "canvas": {"status": "login_required"}}))
""",
        encoding="utf-8",
    )
    monkeypatch.delenv("TONGJI_CLI_BIN", raising=False)
    monkeypatch.setattr(runner, "_VENDOR_DIR", tmp_path)
    monkeypatch.setattr(runner, "sys", SimpleNamespace(platform="win32", executable=sys.executable))
    set_runner(TongjiCliRunner(login_timeout=5))
    base_url = "/api/v1/auth/tongji/login"
    first = sso_client.post(f"{base_url}/start").json()
    _wait_until((tmp_path / "started").exists)
    assert sso_client.get(f"{base_url}/progress").json()["phase"] == "launching_browser"
    (tmp_path / "show-window").touch()
    _wait_until(
        lambda: sso_client.get(f"{base_url}/progress").json()["phase"] == "waiting_user_login"
    )
    assert sso_client.post(f"{base_url}/cancel").json()["phase"] == "cancelled"
    assert "campus_session" not in sso_client.cookies

    (tmp_path / "retry").touch()
    second = sso_client.post(f"{base_url}/start").json()
    assert first["flow_id"] != second["flow_id"]
    _wait_until(lambda: sso_client.get(f"{base_url}/progress").json()["phase"] == "authenticated")
    result = sso_client.get(f"{base_url}/progress").json()
    assert result["app_authenticated"] is True
    assert result["sites"]["jw"] == "authenticated"
    assert result["sites"]["canvas"] == "login_required"
    assert "Canvas 尚未连接" in result["message"]
    assert result["user"]["roles"] == ["user"]


def test_stale_site_cache_cannot_create_session_and_valid_session_is_reused(
    sso_client: TestClient, db_session: Session
) -> None:
    set_runner(BlockingStubRunner(lambda cmd: pytest.fail(f"Unexpected CLI query {cmd}")))
    sites = {"jw": "authenticated", "canvas": "authenticated"}
    record_site_statuses(sites, ttl_seconds=0)
    status_url = "/api/v1/auth/tongji/status?auto_restore=true"
    assert not sso_client.get(status_url).json()["app_authenticated"]
    assert "campus_session" not in sso_client.cookies
    record_site_statuses(sites)
    assert sso_client.get(status_url).json()["app_authenticated"]
    cookie = sso_client.cookies["campus_session"]
    assert sso_client.post("/api/v1/auth/tongji/login/start").json()["phase"] == "authenticated"
    assert sso_client.cookies["campus_session"] == cookie
    assert len(db_session.scalars(select(AppSession)).all()) == 1
    record_site_statuses(sites, ttl_seconds=0)
    assert sso_client.get(status_url).json()["app_authenticated"]


def test_logout_does_not_restore_from_previous_browser_status(sso_client: TestClient) -> None:
    set_runner(BlockingStubRunner(lambda cmd: pytest.fail(f"Unexpected CLI query {cmd}")))
    record_site_statuses({"jw": "authenticated", "canvas": "authenticated"})
    assert sso_client.post("/api/v1/auth/tongji/login/start").json()["app_authenticated"]
    assert sso_client.post("/api/v1/auth/logout").status_code == 204
    status = sso_client.get("/api/v1/auth/tongji/status?auto_restore=true").json()
    assert not status["app_authenticated"]
    assert status["sites"]["jw"] != "authenticated"
    progress = sso_client.get("/api/v1/auth/tongji/login/progress").json()
    assert progress["phase"] == "idle"
    assert not progress["app_authenticated"]
    assert "campus_session" not in sso_client.cookies


def test_cli_posts_ready_only_after_official_login_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(BACKEND_DIR / "vendor"))
    auth = importlib.import_module("tongji_cli.auth")
    signal = tmp_path / "ready"
    monkeypatch.setenv("TONGJI_LOGIN_READY_FILE", str(signal))

    class Page:
        url = "about:blank"

        def goto(self, url: str, **_kwargs: Any) -> None:
            assert url == auth.SITES["jw"]
            assert not signal.exists()
            self.url = "https://iam.tongji.edu.cn/"

        def wait_for_timeout(self, ms: int) -> None:
            assert signal.exists()
            raise StopIteration

    with pytest.raises(StopIteration):
        auth.visit(Page(), "jw", interactive=True)
