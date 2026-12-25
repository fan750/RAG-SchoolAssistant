"""Tests for Wave-6 Tongji CLI SWR L1 cache, negative circuit-breaker, and prefetch engine."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from typing import Any

import pytest

import app.modules.campus_adapter.deep_queries as deep_queries_mod
import app.modules.campus_adapter.prefetch as prefetch_mod
from app.modules.campus_adapter.deep_queries import (
    clear_deep_query_caches,
    explore_courses,
    fetch_rooms_info,
    fetch_shuttle_info,
    fetch_sports_info,
)
from app.modules.campus_adapter.prefetch import CampusPrefetchEngine
from app.modules.campus_adapter.runner import (
    DEFAULT_HTTP_CACHE_TTL_SECONDS,
    FAST_HTTP_TIMEOUT_SECONDS,
    HTTP_TIMEOUT_SECONDS,
    NEGATIVE_CACHE_TTL_SECONDS,
    SWR_STALE_TTL_SECONDS,
    TongjiCliRunner,
    get_runner,
    is_live_subprocess,
    record_site_statuses,
    reset_runner,
    reset_site_status_cache,
)
from app.modules.campus_adapter.schemas import YOURTJ_COMMUNITY_NOTICE
from app.modules.campus_adapter.service import clear_overview_cache, get_campus_overview


def _completed_json(cmd: list[str], payload: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=cmd,
        returncode=0,
        stdout=json.dumps(payload, ensure_ascii=False),
        stderr="",
    )


@pytest.fixture(autouse=True)
def _clean_campus_caches() -> Any:
    reset_runner()
    reset_site_status_cache()
    try:
        yield
    finally:
        reset_runner()
        reset_site_status_cache()


# ---------------------------------------------------------------------------
# 1. Negative / Timeout Circuit-Breaker
# ---------------------------------------------------------------------------


def test_negative_circuit_breaker_fast_fails_timeouts_and_never_caches_status_or_login(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_timeout(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(cmd))
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=float(kwargs["timeout"]))

    monkeypatch.setattr(subprocess, "run", fake_timeout)
    assert is_live_subprocess() is False

    runner = TongjiCliRunner(
        binary="/fake/bin/tongji",
        enable_negative_cache=True,
        negative_cache_ttl=NEGATIVE_CACHE_TTL_SECONDS,
    )

    # 1. Non-interactive HTTP command: first call times out, subsequent calls fast-fail < 1 ms.
    first = runner.run(["library", "hours", "四平"])
    assert first.status == "unavailable"
    assert first.cached is False
    assert len(calls) == 1

    started = time.perf_counter()
    second = runner.run(["library", "hours", "四平"])
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    assert second.status == "unavailable"
    assert second.cached is True
    assert second.notice == first.notice
    assert elapsed_ms < 1.0, f"Negative circuit-breaker hit took {elapsed_ms:.3f}ms"
    assert len(calls) == 1

    # 2. Non-interactive browser read command (`bus next`): also circuit-broken for 90s.
    bus_first = runner.run(["bus", "next", "--from", "嘉定", "--to", "四平"])
    assert bus_first.status == "unavailable"
    assert bus_first.cached is False
    assert len(calls) == 2

    t0 = time.perf_counter()
    bus_second = runner.run(["bus", "next", "--from", "嘉定", "--to", "四平"])
    bus_ms = (time.perf_counter() - t0) * 1000.0
    assert bus_second.status == "unavailable"
    assert bus_second.cached is True
    assert bus_ms < 1.0
    assert len(calls) == 2

    # 3. Interactive `status` and `login` are NEVER negatively cached.
    status_1 = runner.run(["status"])
    status_2 = runner.run(["status"])
    assert status_1.status == "unavailable" and status_1.cached is False
    assert status_2.status == "unavailable" and status_2.cached is False
    assert len(calls) == 4

    login_1 = runner.run(["login", "--site", "jw"])
    login_2 = runner.run(["login", "--site", "jw"])
    assert login_1.status == "unavailable" and login_1.cached is False
    assert login_2.status == "unavailable" and login_2.cached is False
    assert len(calls) == 6

    # 4. clear_cache() resets negative circuit-breaker so next call executes subprocess again.
    runner.clear_cache()
    after_clear = runner.run(["library", "hours", "四平"])
    assert after_clear.status == "unavailable"
    assert after_clear.cached is False
    assert len(calls) == 7


def test_negative_circuit_breaker_caches_unavailable_but_not_login_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0
    mode = "login_required"

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal call_count
        call_count += 1
        if mode == "login_required":
            return _completed_json(cmd, {"jw": {"status": "login_required"}})
        if mode == "ok":
            return _completed_json(cmd, {"jw": {"status": "authenticated", "items": [{"k": 1}]}})
        return _completed_json(cmd, {"library": {"status": "unreachable", "detail": "down"}})

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_negative_cache=True)

    # `login_required` must NOT be negatively cached so login recovery works immediately.
    r1 = runner.run(["jw", "grades"])
    assert r1.status == "login_required" and r1.cached is False
    mode = "ok"
    r2 = runner.run(["jw", "grades"])
    assert r2.status == "ok" and r2.cached is False
    assert call_count == 2

    # `status == "unavailable"` IS negatively cached.
    mode = "unavailable"
    u1 = runner.run(["library", "hours", "嘉定"])
    u2 = runner.run(["library", "hours", "嘉定"])
    assert u1.status == "unavailable" and u1.cached is False
    assert u2.status == "unavailable" and u2.cached is True
    assert call_count == 3


def test_monkeypatched_subprocess_does_not_auto_enable_negative_cache_and_keeps_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert HTTP_TIMEOUT_SECONDS == 12.0
    assert FAST_HTTP_TIMEOUT_SECONDS == 2.5
    assert DEFAULT_HTTP_CACHE_TTL_SECONDS == 300.0
    assert SWR_STALE_TTL_SECONDS == 1800.0
    assert NEGATIVE_CACHE_TTL_SECONDS == 90.0

    observed_timeouts: list[float] = []
    attempt = 0

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal attempt
        attempt += 1
        observed_timeouts.append(float(kwargs["timeout"]))
        if attempt == 1:
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=float(kwargs["timeout"]))
        return _completed_json(cmd, {"library": {"status": "ok", "items": [{"branch": "四平"}]}})

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji")

    # Because subprocess.run is monkeypatched and enable_negative_cache was not set,
    # sequential tests on the same runner do NOT get stuck in a negative cache.
    r1 = runner.run(["library", "hours", "四平"])
    r2 = runner.run(["library", "hours", "四平"])
    assert r1.status == "unavailable"
    assert r2.status == "ok" and r2.cached is False
    assert observed_timeouts == [HTTP_TIMEOUT_SECONDS, HTTP_TIMEOUT_SECONDS]

    # Explicit timeout_seconds is always honored.
    runner.clear_cache()
    r3 = runner.run(["library", "hours", "四平"], timeout_seconds=5.5)
    assert r3.status == "ok"
    assert observed_timeouts[-1] == 5.5


def test_live_timeout_resolution_uses_fast_http_timeout_by_default() -> None:
    # subprocess.run is NOT monkeypatched here -> is_live_subprocess() is True.
    assert is_live_subprocess() is True
    runner = TongjiCliRunner(binary="/fake/bin/tongji")
    assert (
        runner._resolve_timeout(
            prefix=("library", "hours"),
            is_browser=False,
            timeout=None,
            timeout_override=None,
            timeout_seconds=None,
        )
        == FAST_HTTP_TIMEOUT_SECONDS
    )
    assert (
        runner._resolve_timeout(
            prefix=("library", "hours"),
            is_browser=False,
            timeout=None,
            timeout_override=None,
            timeout_seconds=7.0,
        )
        == 7.0
    )


# ---------------------------------------------------------------------------
# 2. Stale-While-Revalidate (SWR) L1 Cache with Deduplicated Background Refresh
# ---------------------------------------------------------------------------


def test_swr_serves_stale_immediately_and_refreshes_once_in_background(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0
    count_lock = threading.Lock()
    refresh_started = threading.Event()
    allow_refresh_finish = threading.Event()
    refresh_completed = threading.Event()

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal call_count
        with count_lock:
            call_count += 1
            seq = call_count
        if seq == 1:
            return _completed_json(cmd, {"library": {"status": "ok", "items": [{"ver": "v1"}]}})
        refresh_started.set()
        assert allow_refresh_finish.wait(timeout=3.0)
        try:
            return _completed_json(cmd, {"library": {"status": "ok", "items": [{"ver": "v2"}]}})
        finally:
            refresh_completed.set()

    monkeypatch.setattr(subprocess, "run", fake_run)

    runner = TongjiCliRunner(
        binary="/fake/bin/tongji",
        default_cache_ttl=0.03,
        stale_ttl=30.0,
        enable_swr=True,
    )

    # Initial cold fetch populates v1.
    r1 = runner.run(["library", "hours", "四平"])
    assert r1.status == "ok" and r1.cached is False
    assert r1.payload is not None and r1.payload["library"]["items"][0]["ver"] == "v1"
    assert call_count == 1

    # Wait until entry transitions from fresh -> stale (still well inside 30s stale window).
    time.sleep(0.05)

    # Multiple stale hits return v1 immediately (< 1 ms) and trigger ONLY ONE background refresh.
    stale_latencies_ms: list[float] = []
    for _ in range(4):
        t0 = time.perf_counter()
        stale_res = runner.run(["library", "hours", "四平"])
        stale_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert stale_res.status == "ok"
        assert stale_res.cached is True
        assert stale_res.payload is not None
        assert stale_res.payload["library"]["items"][0]["ver"] == "v1"

    assert refresh_started.wait(timeout=2.0)
    assert min(stale_latencies_ms) < 1.0
    assert max(stale_latencies_ms) < 25.0

    # Even after another stale hit while refresh is still blocked, no duplicate refresh starts.
    t_mid = time.perf_counter()
    mid_res = runner.run(["library", "hours", "四平"])
    assert (time.perf_counter() - t_mid) * 1000.0 < 1.0
    assert mid_res.cached is True
    assert call_count == 2

    # Release background refresh and wait briefly for cache swap.
    allow_refresh_finish.set()
    assert refresh_completed.wait(timeout=2.0)

    deadline = time.monotonic() + 2.0
    refreshed_ver = "v1"
    while time.monotonic() < deadline:
        fresh_res = runner.run(["library", "hours", "四平"])
        assert fresh_res.payload is not None
        refreshed_ver = fresh_res.payload["library"]["items"][0]["ver"]
        if refreshed_ver == "v2":
            assert fresh_res.cached is True
            break
        time.sleep(0.005)

    assert refreshed_ver == "v2"
    assert call_count == 2


# ---------------------------------------------------------------------------
# 3. explore_courses Parallel Execution + Response SWR Memoization
# ---------------------------------------------------------------------------


def test_explore_courses_executes_concurrently_and_memoizes_by_query_campus_page_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    barrier = threading.Barrier(2, timeout=2.0)
    calls: list[tuple[str, ...]] = []
    calls_lock = threading.Lock()
    use_barrier = True

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        normalized = tuple(tok for tok in cmd[1:] if tok != "--json")
        with calls_lock:
            calls.append(normalized)
        if use_barrier:
            # Would raise BrokenBarrierError if `yourtj courses` and `yourtj pk search`
            # were invoked sequentially instead of concurrently!
            barrier.wait()
        if normalized[:2] == ("yourtj", "courses"):
            return _completed_json(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [
                            {
                                "id": 42,
                                "code": "CS201",
                                "title": "数据结构",
                                "department": "软件学院",
                                "credit": 3.0,
                                "teacher": "陈老师",
                                "rating_avg": 4.8,
                                "review_count": 56,
                            }
                        ],
                    }
                },
            )
        if normalized[:3] == ("yourtj", "pk", "search"):
            return _completed_json(
                cmd,
                {
                    "yourtj": {
                        "status": "ok",
                        "items": [
                            {
                                "code": "CS201",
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
        raise AssertionError(f"Unexpected cmd: {normalized}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_swr=True)

    # First call proves concurrent execution via barrier and full merged schema.
    env1 = explore_courses(runner, "数据结构", campus="嘉定", page_size=10)
    assert env1.status == "ok"
    assert env1.notice == YOURTJ_COMMUNITY_NOTICE
    assert isinstance(env1.data, dict)
    assert env1.data["query"] == "数据结构"
    assert env1.data["community_notice"] == YOURTJ_COMMUNITY_NOTICE
    assert len(env1.data["courses"]) == 1
    assert env1.data["courses"][0]["campus"] == ["嘉定校区"]
    assert env1.data["courses"][0]["course_nature"] == ["学科基础课"]
    assert len(env1.data["pk_sections"]) == 1
    assert len(calls) == 2

    # Second identical call hits response-level SWR memoization in < 1 ms with 0 new calls.
    use_barrier = False
    t0 = time.perf_counter()
    env2 = explore_courses(runner, "数据结构", campus="嘉定", page_size=10)
    warm_ms = (time.perf_counter() - t0) * 1000.0
    assert warm_ms < 1.0, f"Warm explore_courses took {warm_ms:.3f}ms"
    assert env2.data == env1.data
    assert len(calls) == 2

    # Different campus filters out non-matching courses without colliding on cache key.
    env_siping = explore_courses(runner, "数据结构", campus="四平", page_size=10)
    assert isinstance(env_siping.data, dict)
    assert env_siping.data["courses"] == []
    assert env_siping.data["pk_sections"] == []

    # clear_deep_query_caches() and runner.clear_cache() invalidate memoized entries.
    clear_deep_query_caches()
    runner.clear_cache()
    explore_courses(runner, "数据结构", campus="嘉定", page_size=10)
    assert len(calls) == 4


def test_overview_sports_rooms_response_swr_memoization_and_cache_clearing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0
    count_lock = threading.Lock()

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        nonlocal call_count
        with count_lock:
            call_count += 1
        sub = tuple(cmd[1:3])
        if sub == ("calendar", "week"):
            return _completed_json(
                cmd,
                {
                    "calendar": {
                        "status": "ok",
                        "items": [{"semester": "2026-2027第1学期", "week": 15}],
                    }
                },
            )
        if sub == ("library", "hours"):
            return _completed_json(
                cmd,
                {
                    "library": {
                        "status": "ok",
                        "items": [{"branch": cmd[3], "hours": "08:00-22:30"}],
                    }
                },
            )
        if sub == ("clinic", "guide"):
            return _completed_json(
                cmd,
                {"clinic": {"status": "ok", "items": [{"title": "就医指南", "body": "预检分诊"}]}},
            )
        if sub == ("sports", "hours"):
            return _completed_json(
                cmd,
                {
                    "sports": {
                        "status": "ok",
                        "items": [{"campus": "四平", "title": "羽毛球馆", "hours": "08:00-21:30"}],
                    }
                },
            )
        if sub == ("rooms", "buildings"):
            return _completed_json(
                cmd,
                {
                    "rooms": {
                        "status": "ok",
                        "items": [{"building": "南楼", "code": "01", "campus": "四平"}],
                    }
                },
            )
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_swr=True)

    # Overview: cold executes 4 subcalls; warm hits SWR in < 1 ms.
    ov1 = get_campus_overview(runner=runner)
    assert ov1.status == "ok"
    count_after_ov = call_count
    assert count_after_ov == 4

    t0 = time.perf_counter()
    ov2 = get_campus_overview(runner=runner)
    assert (time.perf_counter() - t0) * 1000.0 < 1.0
    assert ov2.data == ov1.data
    assert call_count == count_after_ov

    # Sports & rooms warm hits < 1 ms.
    sp1 = fetch_sports_info(runner)
    rm1 = fetch_rooms_info(runner)
    assert sp1.status == "ok" and rm1.status == "ok"
    count_after_deep = call_count

    t1 = time.perf_counter()
    sp2 = fetch_sports_info(runner)
    rm2 = fetch_rooms_info(runner)
    assert (time.perf_counter() - t1) * 1000.0 < 1.0
    assert sp2.data == sp1.data and rm2.data == rm1.data
    assert call_count == count_after_deep

    # clear_overview_cache + clear_deep_query_caches + runner.clear_cache force fresh execution.
    clear_overview_cache()
    runner.clear_cache()
    get_campus_overview(runner=runner)
    fetch_sports_info(runner)
    fetch_rooms_info(runner)
    assert call_count == count_after_deep + 6


# ---------------------------------------------------------------------------
# 4. Shuttle Unauthenticated `bus next` Skip in Live Mode
# ---------------------------------------------------------------------------


def test_fetch_shuttle_skips_bus_next_when_unauthenticated_in_live_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoked: list[tuple[str, ...]] = []
    invoked_lock = threading.Lock()

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        normalized = tuple(tok for tok in cmd[1:] if tok != "--json")
        with invoked_lock:
            invoked.append(normalized)
        if normalized[:2] == ("bus", "shuttle"):
            line = "14号线" if "14" in normalized else "11号线"
            return _completed_json(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [
                            {
                                "line": line,
                                "from": "嘉定",
                                "to": "封浜" if "14" in normalized else "上海汽车城",
                                "departures": ["08:10"],
                            }
                        ],
                    }
                },
            )
        if normalized[:2] == ("bus", "next"):
            return _completed_json(
                cmd,
                {
                    "bus": {
                        "status": "ok",
                        "items": [{"from": "嘉定", "to": "四平", "departure": "12:15"}],
                    }
                },
            )
        raise AssertionError(f"Unexpected cmd: {normalized}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(deep_queries_mod, "is_live_cli_runner", lambda _cli: True)

    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_swr=True)

    # Unauthenticated site status -> skips `bus next` Chrome subprocess completely!
    env_unauth = fetch_shuttle_info(runner)
    assert env_unauth.status == "partial"
    assert isinstance(env_unauth.data, dict)
    assert len(env_unauth.data["shuttle_lines"]) == 2
    assert env_unauth.data["next_buses"] == []
    assert env_unauth.data["degraded_notice"] is not None
    assert not any(cmd[:2] == ("bus", "next") for cmd in invoked)

    # Warm hit returns in < 1 ms with 0 new invocations.
    count_before_warm = len(invoked)
    t0 = time.perf_counter()
    env_warm = fetch_shuttle_info(runner)
    assert (time.perf_counter() - t0) * 1000.0 < 1.0
    assert env_warm.data == env_unauth.data
    assert len(invoked) == count_before_warm

    # Once `jw` is authenticated, cache key switches and `bus next` executes normally.
    record_site_statuses({"jw": "authenticated"})
    env_auth = fetch_shuttle_info(runner)
    assert env_auth.status == "ok"
    assert isinstance(env_auth.data, dict)
    assert len(env_auth.data["next_buses"]) == 2
    assert any(cmd[:2] == ("bus", "next") for cmd in invoked)


# ---------------------------------------------------------------------------
# 5. CampusPrefetchEngine Safety & Bounded Warmup
# ---------------------------------------------------------------------------


def test_prefetch_engine_noops_in_pytest_and_warms_safely_when_forced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invoked: list[tuple[str, ...]] = []
    lock = threading.Lock()

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        normalized = tuple(tok for tok in cmd[1:] if tok != "--json")
        with lock:
            invoked.append(normalized)
        if normalized[:2] == ("sports", "hours"):
            raise RuntimeError("simulated unexpected failure")
        domain = normalized[0]
        return _completed_json(cmd, {domain: {"status": "ok", "items": []}})

    monkeypatch.setattr(subprocess, "run", fake_run)
    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_swr=True)
    engine = CampusPrefetchEngine(
        interval_seconds=180.0,
        max_workers=4,
        runner_provider=lambda: runner,
    )

    # Under pytest, auto-start is a safe no-op returning False.
    assert engine.start_background_warmup() is False
    assert engine.is_running is False
    assert engine.warm_once() == {}

    # Forced warmup runs all target endpoints concurrently and swallows errors cleanly.
    outcomes = engine.warm_once(force=True)
    assert engine.warmup_runs == 1
    assert engine.last_warmup_at is not None
    assert "calendar_week" in outcomes
    assert "campus_overview" in outcomes
    assert "shuttle_info" in outcomes
    assert "sports_info" in outcomes
    assert "rooms_info" in outcomes
    assert "library_hours_siping" in outcomes
    assert "explore_courses:数据结构" in outcomes
    assert "explore_courses:高等数学" in outcomes
    assert "explore_courses:人工智能" in outcomes
    assert "explore_courses:default" in outcomes
    assert outcomes["sports_info"] == "error"

    # Stopping when never started is idempotent.
    engine.stop_background_warmup()
    engine.stop_background_warmup()
    assert get_runner() is not None


def test_prefetch_engine_background_daemon_starts_idempotently_and_stops_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    warm_started = threading.Event()

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        warm_started.set()
        domain = cmd[1] if len(cmd) > 1 else "calendar"
        return _completed_json(cmd, {domain: {"status": "ok", "items": []}})

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(prefetch_mod, "is_live_subprocess", lambda: True)

    runner = TongjiCliRunner(binary="/fake/bin/tongji", enable_swr=True)
    monkeypatch.setattr(runner, "is_installed", lambda: True)
    engine = CampusPrefetchEngine(
        interval_seconds=180.0,
        max_workers=4,
        runner_provider=lambda: runner,
    )
    try:
        assert engine.start_background_warmup() is True
        assert engine.is_running is True
        # Idempotent second call does not raise or replace live worker.
        assert engine.start_background_warmup() is True
        assert warm_started.wait(timeout=2.0)
    finally:
        engine.stop_background_warmup(join_timeout=2.0)

    assert engine.is_running is False
    # Calling stop again is a safe no-op.
    engine.stop_background_warmup()
