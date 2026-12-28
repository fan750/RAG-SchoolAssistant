"""Wave-9 Tongji Student Edge HUD board & dorm locations API implementation.

Design invariants:
- Never raises HTTP 401 on unauthenticated callers (uses optional session cookie resolution).
- Never blocks HTTP request threads on cold browser/Chrome spawns: in live CLI mode,
  personal sources (`jw timetable`, `canvas assignments`, `card balance`) are served strictly
  from an in-memory SWR cache populated by non-blocking background daemon threads.
- Wire JSON schema matches `frontend/src/api/studentBoard.ts` snake_case contract 100%.
- Full response is memoized in a fast 3.0s L1 dict (`< 0.5 ms` warm latency).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from fastapi import Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.auth.router import UserProfile
from app.modules.campus_adapter.parsing import (
    LOCATION_HINT_RE as _LOCATION_HINT_RE,
)
from app.modules.campus_adapter.parsing import (
    SECTION_TIMES,
    SHANGHAI_TZ,
    WEEKDAY_LABELS,
    extract_block,
    infer_campus,
)
from app.modules.campus_adapter.parsing import (
    TEACHER_LABEL_RE as _TEACHER_LABEL_RE,
)
from app.modules.campus_adapter.parsing import (
    clamp_section as _clamp_section,
)
from app.modules.campus_adapter.parsing import (
    clock_to_minutes as _clock_to_minutes,
)
from app.modules.campus_adapter.parsing import (
    extract_items as _extract_items,
)
from app.modules.campus_adapter.parsing import (
    first_non_empty_str as _first_non_empty_str,
)
from app.modules.campus_adapter.parsing import (
    parse_due_datetime as _parse_due_datetime,
)
from app.modules.campus_adapter.parsing import (
    parse_section_bounds as _parse_section_bounds,
)
from app.modules.campus_adapter.parsing import (
    section_time_range as _section_time_range,
)
from app.modules.campus_adapter.runner import (
    CliRunResult,
    TongjiCliRunner,
    get_runner,
    is_live_cli_runner,
    is_live_subprocess,
    read_cached_site_statuses,
    record_site_statuses,
    register_cache_reset_hook,
)
from app.modules.campus_adapter.schemas import (
    OFFICIAL_PORTAL_URLS,
    CampusServiceStatus,
    utc_iso_now,
)
from app.modules.campus_adapter.service import get_jw_exams
from app.modules.hud.service import resolve_optional_user
from app.persistence.database import release_read_session_if_clean

logger = logging.getLogger(__name__)

NextClassState = Literal[
    "in_progress", "upcoming", "done_today", "auth_required", "syncing", "unavailable"
]
TodoUrgency = Literal["critical", "high", "medium", "low"]
TimetableWeekMode = Literal["this", "next"]

DEFAULT_TONGJI_CAMPUSES: tuple[str, ...] = ("四平路校区", "嘉定校区", "沪西校区", "彰武校区")
DEMO_DISPLAY_NAMES: frozenset[str] = frozenset({"同济演示同学", "同济演示管理员"})
YOURTJ_HOT_URL = "https://f.yourtj.de/?sort=hot"
CANVAS_PORTAL_URL = OFFICIAL_PORTAL_URLS["canvas"]
CARD_PORTAL_URL = OFFICIAL_PORTAL_URLS["card"]

STUDENT_BOARD_L1_TTL_SECONDS: float = 3.0
PERSONAL_SWR_FRESH_SECONDS: float = 180.0
PERSONAL_SWR_STALE_SECONDS: float = 1800.0
DORM_SWR_FRESH_SECONDS: float = 300.0
DORM_SWR_STALE_SECONDS: float = 1800.0
DORM_NEGATIVE_COOLDOWN_SECONDS: float = 180.0
DORM_LOCATIONS_OK_TTL_SECONDS: float = 300.0
DORM_LOCATIONS_FALLBACK_TTL_SECONDS: float = 45.0
_MAX_L1_ENTRIES: int = 128

_STANDARD_BLOCKS: tuple[tuple[int, int], ...] = (
    (1, 2),
    (3, 4),
    (5, 6),
    (7, 8),
    (9, 10),
    (11, 12),
)


class StudentAuthState(BaseModel):
    """Authentication & Tongji site readiness snapshot for the student board."""

    authenticated: bool
    tongji_connected: bool
    user_name: str | None = None
    sites: dict[str, str]


class StudentClassBanner(BaseModel):
    """Live current/next class banner shown in Edge HUD State 1 & State 2."""

    state: NextClassState
    course_name: str
    status_label: str
    time_range: str
    room: str
    section_label: str
    campus: str
    progress_percent: int = Field(ge=0, le=100)


class StudentCourseSlot(BaseModel):
    """Single course slot in the weekly Tongji student timetable."""

    id: str
    course_name: str
    short_name: str
    teacher: str
    room: str
    campus: str
    weekday: int = Field(ge=1, le=7)
    date: dt.date | None = None
    start_section: int = Field(ge=1, le=12)
    end_section: int = Field(ge=1, le=12)
    time_range: str
    is_current: bool = False
    is_next: bool = False


class StudentWeekTimetable(BaseModel):
    """Weekly student timetable container for this/next week."""

    semester_label: str
    week_number: int | None = Field(ge=1)
    week_mode: TimetableWeekMode
    today_weekday: int = Field(ge=1, le=7)
    courses: list[StudentCourseSlot]


class StudentCanvasTodoItem(BaseModel):
    """Single Canvas assignment deadline entry."""

    id: str
    title: str
    course_id: str | None = None
    course_name: str
    due_at: str | None = None
    due_label: str
    urgency: TodoUrgency
    submitted: bool = False
    submission_known: bool = False
    url: str


class StudentCanvasTodos(BaseModel):
    """Aggregated Canvas assignment deadlines block."""

    status: str
    total_pending: int = Field(ge=0)
    overdue_count: int = Field(ge=0)
    overdue_known: bool = False
    official_url: str
    items: list[StudentCanvasTodoItem]


class StudentCardBalance(BaseModel):
    """Tongji campus card balance widget block."""

    status: str
    balance_text: str
    subtitle: str
    official_url: str


class StudentDormBalance(BaseModel):
    """Tongji dormitory water & electricity balance widget block."""

    status: str
    electricity_text: str
    water_text: str
    room_label: str
    notice: str | None = None


class YourtjHotItem(BaseModel):
    """Single trending YourTJ community topic."""

    id: str
    title: str
    category: str
    author: str
    reply_count: int = Field(ge=0)
    view_count: int = Field(ge=0)
    like_count: int = Field(ge=0)
    url: str


class StudentYourtjHot(BaseModel):
    """Live YourTJ hot discussions block."""

    status: str
    official_url: str
    items: list[YourtjHotItem]


BoardRefresh = Literal["all", "jw", "canvas", "card", "yourtj", "dorm"]


class BoardSource(BaseModel):
    status: str
    fetched_at: str | None = None
    refreshing: bool = False


class StudentBoardResponse(BaseModel):
    """Unified wire payload for GET /api/v1/hud/student-board."""

    generated_at: str
    sources: dict[str, BoardSource] = Field(default_factory=dict)
    is_demo_data: bool
    auth_state: StudentAuthState
    current_or_next_class: StudentClassBanner
    week_timetable: StudentWeekTimetable
    canvas_todos: StudentCanvasTodos
    card_balance: StudentCardBalance
    dorm_balance: StudentDormBalance
    yourtj_hot: StudentYourtjHot


class DormLocationsResponse(BaseModel):
    """Wire payload for GET /api/v1/hud/dorm-locations."""

    status: str
    campuses: list[str]
    buildings: list[str]
    floors: list[str]
    rooms: list[str] = Field(default_factory=list)
    notice: str | None = None


@dataclass(slots=True)
class _L1BoardEntry:
    expires_at: float
    value: StudentBoardResponse


@dataclass(slots=True)
class _PersonalCacheEntry:
    fresh_until: float
    stale_until: float
    result: CliRunResult
    status: str


@dataclass(slots=True)
class _DormCacheEntry:
    fresh_until: float
    stale_until: float
    value: StudentDormBalance
    fetched_at: str | None
    status: str


_DormCacheKey = tuple[int, str, str, str, str]


_BoardL1Key = tuple[
    int,  # id(runner)
    bool,  # cli_installed
    str,  # user_key
    tuple[tuple[str, str], ...],  # sites_sig
    str,  # week
    bool,  # demo
    tuple[str, str, str, str],  # dorm meter tuple
    str,  # minute bucket YYYY-MM-DD HH:MM
    int,  # personal cache version
]

_BOARD_L1_LOCK = threading.Lock()
_BOARD_L1_CACHE: dict[_BoardL1Key, _L1BoardEntry] = {}

_PERSONAL_LOCK = threading.Condition()
_PERSONAL_CACHE: dict[tuple[int, tuple[str, ...]], _PersonalCacheEntry] = {}
_PERSONAL_INFLIGHT: set[tuple[int, tuple[str, ...]]] = set()
_DORM_SWR_CACHE: dict[_DormCacheKey, _DormCacheEntry] = {}
_DORM_INFLIGHT: set[_DormCacheKey] = set()
_DORM_LOCATIONS_CACHE: dict[
    tuple[int, str | None, str | None, str | None], tuple[float, DormLocationsResponse]
] = {}
_PERSONAL_CACHE_EPOCH: int = 0
_PERSONAL_CACHE_VERSION = 1
_HOT = ("yourtj", "topics", "--sort", "hot")
_EXAMS = ("jw", "exams")


def _notify_board_change() -> None:
    global _PERSONAL_CACHE_VERSION
    _PERSONAL_CACHE_VERSION += 1
    _PERSONAL_LOCK.notify_all()


def wait_for_board_update(since: int, timeout: float = 20.0) -> int:
    with _PERSONAL_LOCK:
        _PERSONAL_LOCK.wait_for(lambda: _PERSONAL_CACHE_VERSION != since, timeout=timeout)
        return _PERSONAL_CACHE_VERSION


def clear_student_board_cache() -> None:
    """Clear the 3.0s student-board L1 cache and personal SWR cache (primarily for tests)."""
    global _PERSONAL_CACHE_EPOCH
    with _BOARD_L1_LOCK:
        _BOARD_L1_CACHE.clear()
    with _PERSONAL_LOCK:
        _PERSONAL_CACHE_EPOCH += 1
        _notify_board_change()
        _PERSONAL_CACHE.clear()
        _PERSONAL_INFLIGHT.clear()
        _DORM_SWR_CACHE.clear()
        _DORM_INFLIGHT.clear()
        _DORM_LOCATIONS_CACHE.clear()


register_cache_reset_hook(clear_student_board_cache)


def _should_skip_background_threads() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ or not is_live_subprocess()


def _section_label(start_section: int, end_section: int) -> str:
    s = _clamp_section(start_section)
    e = _clamp_section(max(start_section, end_section))
    return f"第{s}节" if s == e else f"第{s}-{e}节"


def _derive_semester_meta(today: dt.date, week_mode: TimetableWeekMode) -> tuple[str, int]:
    """Deterministically derive Tongji semester label and week number in < 0.01 ms."""
    if today.month >= 9:
        semester = f"{today.year}-{today.year + 1}学年第一学期"
        anchor = dt.date(today.year, 9, 1)
    elif today.month == 1 or (today.month == 2 and today.day < 20):
        semester = f"{today.year - 1}-{today.year}学年第一学期"
        anchor = dt.date(today.year - 1, 9, 1)
    else:
        semester = f"{today.year - 1}-{today.year}学年第二学期"
        anchor = dt.date(today.year, 2, 23)

    offset = (7 - anchor.weekday()) % 7
    term_start = anchor + dt.timedelta(days=offset)
    raw_week = ((today - term_start).days // 7) + 1
    week_num = max(1, min(18, raw_week))
    if week_mode == "next":
        week_num = min(18, week_num + 1)
    return semester, week_num


def _board_commands(week: TimetableWeekMode) -> dict[str, tuple[str, ...]]:
    return {
        "jw": ("jw", "timetable", "--week", week),
        "canvas": ("canvas", "assignments", "--next", "7d"),
        "card": ("card", "balance"),
    }


def _store_personal_result(
    runner: TongjiCliRunner, cmd_tuple: tuple[str, ...], result: CliRunResult, expected_epoch: int
) -> None:
    now = time.monotonic()
    key = (id(runner), cmd_tuple)
    with _PERSONAL_LOCK:
        if _PERSONAL_CACHE_EPOCH != expected_epoch:
            return
        status = result.status
        previous = _PERSONAL_CACHE.get(key)
        if status in ("ok", "partial"):
            ttl = 60.0 if cmd_tuple[0] == "canvas" else PERSONAL_SWR_FRESH_SECONDS
            stale_until = now + PERSONAL_SWR_STALE_SECONDS
        else:
            # A failed source must not restart the whole batch on the next HUD read.
            ttl = 45.0
            stale_until = now + ttl
            if (
                status != "login_required"
                and previous
                and previous.stale_until > now
                and previous.result.status in ("ok", "partial")
            ):
                result = previous.result
                stale_until = previous.stale_until
        _PERSONAL_CACHE[key] = _PersonalCacheEntry(
            min(now + ttl, stale_until), stale_until, result, status
        )
        _PERSONAL_INFLIGHT.discard(key)
        if cmd_tuple != _HOT and result.payload:
            source = cmd_tuple[0]
            block = result.payload.get(source)
            if (
                isinstance(block, dict)
                and isinstance(block.get("status"), str)
                and status == result.status
            ):
                record_site_statuses({source: block["status"]}, checked_at=result.fetched_at)
        _notify_board_change()


def _execute_personal_cmd_and_store(
    runner: TongjiCliRunner,
    cmd_tuple: tuple[str, ...],
    expected_epoch: int,
    *,
    bypass_cache: bool = False,
) -> CliRunResult:
    try:
        if cmd_tuple == _EXAMS:
            exams = get_jw_exams(runner=runner, force=bypass_cache)
            res = CliRunResult(
                command=cmd_tuple,
                status=exams.status,
                fetched_at=exams.fetched_at,
                payload={"jw": exams.data},
            )
        else:
            res = runner.run(list(cmd_tuple), use_cache=not bypass_cache)
    except Exception:
        logger.warning("Could not read board source %s", cmd_tuple[0], exc_info=True)
        res = CliRunResult(
            command=cmd_tuple, status="unavailable", fetched_at=utc_iso_now(), payload=None
        )
    _store_personal_result(runner, cmd_tuple, res, expected_epoch)
    return res


def warm_personal_student_caches(
    runner: TongjiCliRunner | None = None,
    *,
    week: TimetableWeekMode = "this",
) -> dict[str, str]:
    cli = runner or get_runner()
    if not cli.is_installed():
        return {}
    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
    return {
        ("timetable" if site == "jw" else site): _execute_personal_cmd_and_store(
            cli, cmd, epoch
        ).status
        for site, cmd in _board_commands(week).items()
    }


def _execute_board_sync_and_store(
    runner: TongjiCliRunner,
    *,
    week: TimetableWeekMode,
    expected_epoch: int,
    sites: tuple[str, ...] = ("jw", "canvas", "card"),
) -> bool:
    commands = _board_commands(week)
    pending = set(sites)

    def publish(site: str, block: dict[str, Any]) -> None:
        if site not in pending:
            return
        pending.remove(site)
        raw = block.get("status")
        status: CampusServiceStatus = "unavailable"
        if raw in ("ok", "authenticated"):
            status = "ok"
        elif raw in ("partial", "login_required", "unverified"):
            status = raw
        cmd = commands[site]
        _store_personal_result(
            runner,
            cmd,
            CliRunResult(
                command=(*cmd, "--json"),
                status=status,
                fetched_at=utc_iso_now(),
                payload={site: block},
            ),
            expected_epoch,
        )

    args = ["board-sync", "--week", week]
    if len(sites) < len(commands):
        for site in sites:
            args.extend(["--site", site])
    try:
        result = runner.run(args, use_cache=False, on_board_update=publish)
        for site in sites:
            block = (result.payload or {}).get(site)
            if isinstance(block, dict):
                publish(site, block)
    except Exception:
        logger.warning("Board sync interrupted", exc_info=True)
    complete = not pending
    for site in tuple(pending):
        publish(site, {"status": "unavailable"})
    return complete


def spawn_personal_cache_warmup(
    runner: TongjiCliRunner | None = None,
    *,
    week: TimetableWeekMode = "this",
    force: bool = False,
    refresh: BoardRefresh | None = None,
    sites: tuple[str, ...] = ("jw", "canvas", "card"),
) -> bool:
    """Coalesce warmups across windows. A cold card never delays a completed timetable."""
    cli = runner or get_runner()
    if not force and (_should_skip_background_threads() or not cli.is_installed()):
        return False
    commands = _board_commands(week)
    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
        selected = []
        now = time.monotonic()
        for site in sites:
            cmd = commands[site]
            key = (id(cli), cmd)
            if key in _PERSONAL_INFLIGHT:
                continue
            entry = _PERSONAL_CACHE.get(key)
            if entry and now < entry.fresh_until and refresh not in ("all", site):
                continue
            _PERSONAL_INFLIGHT.add(key)
            selected.append(site)
        if not selected:
            return False
        _notify_board_change()

    def worker() -> None:
        if is_live_cli_runner(cli) and cli.is_bundled():
            _execute_board_sync_and_store(
                cli, week=week, expected_epoch=epoch, sites=tuple(selected)
            )
        else:
            for site in selected:
                _execute_personal_cmd_and_store(
                    cli, commands[site], epoch, bypass_cache=refresh in ("all", site)
                )

    threading.Thread(target=worker, name="tongji-personal-warmup", daemon=True).start()
    return True


def _read_board_source(
    runner: TongjiCliRunner,
    cmd: tuple[str, ...],
    refresh: BoardRefresh | None = None,
) -> tuple[CliRunResult | None, BoardSource]:
    key = (id(runner), cmd)
    bypass = refresh in ("all", cmd[0])
    with _PERSONAL_LOCK:
        now = time.monotonic()
        epoch = _PERSONAL_CACHE_EPOCH
        entry = _PERSONAL_CACHE.get(key)
        if entry and entry.stale_until <= now:
            entry = None
        busy = key in _PERSONAL_INFLIGHT
        needs_fetch = not busy and (bypass or not entry or now >= entry.fresh_until)
        if needs_fetch and cmd in (_HOT, _EXAMS) and not _should_skip_background_threads():
            _PERSONAL_INFLIGHT.add(key)
            threading.Thread(
                target=_execute_personal_cmd_and_store,
                args=(runner, cmd, epoch),
                kwargs={"bypass_cache": bypass},
                name="yourtj-hot" if cmd == _HOT else "jw-exams",
                daemon=True,
            ).start()
            busy = True
    if needs_fetch and not busy and (not is_live_cli_runner(runner) or cmd == _HOT):
        value = _execute_personal_cmd_and_store(runner, cmd, epoch, bypass_cache=bypass)
        return value, BoardSource(
            status=value.status,
            fetched_at=value.fetched_at if value.status in ("ok", "partial") else None,
        )
    if not entry:
        return None, BoardSource(status="syncing", refreshing=True)
    result = entry.result
    has_data = result.status in ("ok", "partial")
    return result, BoardSource(
        status=entry.status, fetched_at=result.fetched_at if has_data else None, refreshing=busy
    )


def read_semester_snapshots(
    runner: TongjiCliRunner,
    *,
    refresh: bool,
) -> dict[str, tuple[CliRunResult | None, BoardSource]]:
    """Reuse the board's term records and queue personal exams only on demand."""
    mode: BoardRefresh | None = "all" if refresh else None
    sites = ("jw", "canvas")
    if is_live_cli_runner(runner):
        spawn_personal_cache_warmup(runner, refresh=mode, sites=sites)
    commands = _board_commands("this")
    snapshots = {site: _read_board_source(runner, commands[site], mode) for site in sites}
    timetable, source = snapshots["jw"]
    if timetable is None or source.status == "login_required":
        snapshots["exams"] = (timetable, source)
    else:
        snapshots["exams"] = _read_board_source(runner, _EXAMS, mode)
    return snapshots


def compute_current_or_next_class(
    courses: list[StudentCourseSlot],
    now_shanghai: dt.datetime,
    *,
    authenticated_or_demo: bool,
    syncing: bool = False,
    unavailable: bool = False,
) -> tuple[StudentClassBanner, list[StudentCourseSlot]]:
    """Compute live class banner & course highlight flags against Asia/Shanghai clock."""
    cleaned_courses = [
        c.model_copy(update={"is_current": False, "is_next": False}) for c in courses
    ]

    if not authenticated_or_demo:
        return (
            StudentClassBanner(
                state="auth_required",
                course_name="点击登录同济认证",
                status_label="未登录",
                time_range="同步课表与 Canvas",
                room="",
                section_label="",
                campus="",
                progress_percent=0,
            ),
            cleaned_courses,
        )

    today = now_shanghai.date()
    today_weekday = today.isoweekday()
    monday = today - dt.timedelta(days=today_weekday - 1)
    next_monday = monday + dt.timedelta(days=7)
    # Weekday-only rows are supported for demo and legacy weekly feeds.
    this_week = [
        (idx, c)
        for idx, c in enumerate(cleaned_courses)
        if c.date is None or monday <= c.date < next_monday
    ]
    if not this_week and (syncing or unavailable or cleaned_courses):
        return (
            StudentClassBanner(
                state="syncing" if syncing else "unavailable",
                course_name="正在同步课表" if syncing else "课表暂不可用",
                status_label="同步中" if syncing else "待重试",
                time_range="",
                room="",
                section_label="",
                campus="",
                progress_percent=0,
            ),
            cleaned_courses,
        )

    now_minutes = now_shanghai.hour * 60 + now_shanghai.minute
    todays_indexed = sorted(
        [(idx, c) for idx, c in this_week if c.weekday == today_weekday],
        key=lambda pair: (pair[1].start_section, pair[1].end_section),
    )

    for pos, (idx, course) in enumerate(todays_indexed):
        start_min = _clock_to_minutes(SECTION_TIMES[_clamp_section(course.start_section)][0])
        end_min = _clock_to_minutes(SECTION_TIMES[_clamp_section(course.end_section)][1])
        if start_min <= now_minutes < end_min:
            duration = max(1, end_min - start_min)
            elapsed = max(0, now_minutes - start_min)
            progress = max(0, min(100, round((elapsed * 100) / duration)))
            remaining_min = max(1, end_min - now_minutes)

            cleaned_courses[idx] = course.model_copy(update={"is_current": True, "is_next": False})
            if pos + 1 < len(todays_indexed):
                next_idx, next_course = todays_indexed[pos + 1]
                cleaned_courses[next_idx] = next_course.model_copy(update={"is_next": True})

            return (
                StudentClassBanner(
                    state="in_progress",
                    course_name=course.course_name,
                    status_label=f"进行中 · 剩 {remaining_min} 分钟",
                    time_range=course.time_range,
                    room=course.room,
                    section_label=_section_label(course.start_section, course.end_section),
                    campus=course.campus,
                    progress_percent=progress,
                ),
                cleaned_courses,
            )

    for idx, course in todays_indexed:
        start_min = _clock_to_minutes(SECTION_TIMES[_clamp_section(course.start_section)][0])
        if now_minutes < start_min:
            wait_min = start_min - now_minutes
            if wait_min < 60:
                status_label = f"{wait_min} 分钟后上课"
            else:
                hours, mins = divmod(wait_min, 60)
                status_label = f"{hours}小时{mins}分后" if mins else f"{hours} 小时后上课"

            cleaned_courses[idx] = course.model_copy(update={"is_current": False, "is_next": True})
            return (
                StudentClassBanner(
                    state="upcoming",
                    course_name=course.course_name,
                    status_label=status_label,
                    time_range=course.time_range,
                    room=course.room,
                    section_label=_section_label(course.start_section, course.end_section),
                    campus=course.campus,
                    progress_percent=0,
                ),
                cleaned_courses,
            )

    future_this_week = sorted(
        (c for _, c in this_week if c.weekday > today_weekday),
        key=lambda c: (c.weekday, c.start_section),
    )
    if future_this_week:
        next_c = future_this_week[0]
        wd_label = WEEKDAY_LABELS[next_c.weekday]
        return (
            StudentClassBanner(
                state="done_today",
                course_name="今日课程已结束" if todays_indexed else "今日暂无课程",
                status_label="已完成" if todays_indexed else "今日无课",
                time_range=f"{wd_label} {next_c.time_range} · {next_c.course_name}",
                room=next_c.room,
                section_label=_section_label(next_c.start_section, next_c.end_section),
                campus=next_c.campus,
                progress_percent=100 if todays_indexed else 0,
            ),
            cleaned_courses,
        )

    return (
        StudentClassBanner(
            state="done_today",
            course_name="今日课程已结束" if todays_indexed else "今日无课",
            status_label="已完成" if todays_indexed else "本周已无排课",
            time_range="",
            room="",
            section_label="",
            campus="",
            progress_percent=100 if todays_indexed else 0,
        ),
        cleaned_courses,
    )


def _pick_demo_active_block(now_minutes: int) -> tuple[int, int] | None:
    """Return the first 2-section block whose end time is after `now_minutes`, or None."""
    for start_sec, end_sec in _STANDARD_BLOCKS:
        end_min = _clock_to_minutes(SECTION_TIMES[end_sec][1])
        if now_minutes < end_min:
            return start_sec, end_sec
    return None


_DEMO_COURSE_BLUEPRINT: tuple[tuple[str, str, str, str, str, int, int, int], ...] = (
    ("demo-os", "操作系统原理", "陈明", "济事楼 417", "嘉定", 1, 1, 2),
    ("demo-ds", "数据结构与算法", "王建国", "博楼 B204", "嘉定", 1, 5, 6),
    ("demo-se", "软件工程导论", "李明远", "济人楼 312", "嘉定", 2, 3, 4),
    ("demo-net", "计算机网络", "赵晓峰", "安楼 A108", "嘉定", 2, 7, 8),
    ("demo-math", "高等数学（下）", "周立", "南楼 201", "四平", 3, 1, 2),
    ("demo-ai", "人工智能基础", "刘思远", "智信馆 205", "嘉定", 3, 5, 6),
    ("demo-compiler", "编译原理", "孙志强", "济事楼 302", "嘉定", 4, 3, 4),
    ("demo-db", "数据库系统原理", "林静", "衷和楼 403", "四平", 4, 7, 8),
    ("demo-eng", "大学英语学术写作", "张薇", "北楼 305", "四平", 5, 1, 2),
)

_DEMO_TODO_BLUEPRINT: tuple[tuple[str, str, str, int, str, TodoUrgency], ...] = (
    (
        "demo-todo-1",
        "操作系统 Lab 3：页表与缺页中断实验",
        "操作系统原理",
        0,
        "今天 23:59",
        "critical",
    ),
    ("demo-todo-2", "软件工程迭代二需求规格说明书", "软件工程导论", 1, "明天 23:59", "high"),
    ("demo-todo-3", "计算机网络 TCP 拥塞控制抓包分析", "计算机网络", 3, "3天后", "medium"),
    ("demo-todo-4", "AI 基础作业四：贝叶斯网络推理", "人工智能基础", 5, "5天后", "low"),
)


def _build_demo_courses(
    now_shanghai: dt.datetime,
    week_mode: TimetableWeekMode,
) -> list[StudentCourseSlot]:
    """Generate 9 realistic Tongji Mon-Fri courses anchored to current Asia/Shanghai clock."""
    rows: list[list[Any]] = [list(item) for item in _DEMO_COURSE_BLUEPRINT]

    today_weekday = now_shanghai.isoweekday()
    now_minutes = now_shanghai.hour * 60 + now_shanghai.minute
    target_block = _pick_demo_active_block(now_minutes)

    if 1 <= today_weekday <= 5 and target_block is not None:
        t_start, t_end = target_block
        today_entries = [row for row in rows if row[5] == today_weekday]
        already_matches = any(row[6] <= t_end and row[7] >= t_start for row in today_entries)
        if not already_matches and today_entries:
            chosen = min(today_entries, key=lambda row: abs(int(row[6]) - t_start))
            chosen[6], chosen[7] = t_start, t_end

    suffix = "-next" if week_mode == "next" else ""
    courses = [
        StudentCourseSlot(
            id=f"{cid}{suffix}",
            course_name=name,
            short_name=name,
            teacher=teacher,
            room=room,
            campus=campus,
            weekday=wd,
            start_section=start_s,
            end_section=end_s,
            time_range=_section_time_range(start_s, end_s),
            is_current=False,
            is_next=False,
        )
        for cid, name, teacher, room, campus, wd, start_s, end_s in rows
    ]
    courses.sort(key=lambda c: (c.weekday, c.start_section, c.end_section))
    return courses


def _build_demo_canvas_todos(now_shanghai: dt.datetime) -> StudentCanvasTodos:
    today = now_shanghai.date()
    items = [
        StudentCanvasTodoItem(
            id=tid,
            title=title,
            course_name=course_name,
            due_at=dt.datetime.combine(
                today + dt.timedelta(days=offset), dt.time(23, 59, 0), tzinfo=SHANGHAI_TZ
            ).isoformat(),
            due_label=due_label,
            urgency=urgency,
            submitted=False,
            submission_known=True,
            url=CANVAS_PORTAL_URL,
        )
        for tid, title, course_name, offset, due_label, urgency in _DEMO_TODO_BLUEPRINT
    ]
    return StudentCanvasTodos(
        status="ok",
        total_pending=len(items),
        overdue_count=0,
        overdue_known=True,
        official_url=CANVAS_PORTAL_URL,
        items=items,
    )


def _room_for_teaching_week(room: str, teaching_week: int | None) -> str:
    if teaching_week is None or not re.search(r"[;；]", room):
        return room

    matches = []
    for segment in re.split(r"[;；]", room):
        span = re.fullmatch(r"([1-9]\d?)(?:-([1-9]\d?))?周\s*([^周单双()（）\n]+)", segment.strip())
        if not span:
            return room
        first, last, location = span.groups()
        start, end = int(first), int(last or first)
        if start > end:
            return room
        if start <= teaching_week <= end:
            matches.append(location)
    return matches[0] if len(matches) == 1 else room


def _parse_single_jw_course(
    raw: dict[str, Any],
    *,
    weekday: int,
    idx: int,
    teaching_week: int | None,
    course_date: dt.date | None = None,
) -> StudentCourseSlot:
    detail_raw = raw.get("detail")
    detail_lines = (
        [line.strip() for line in detail_raw.splitlines() if line.strip()]
        if isinstance(detail_raw, str)
        else []
    )
    name = _first_non_empty_str(raw, ("course_name", "name", "title", "course"))
    if not name and detail_lines:
        name = detail_lines[0]
    if not name:
        name = "未命名课程"

    room = _first_non_empty_str(raw, ("room", "location", "locations_as_listed", "classroom"))
    if not room and len(detail_lines) >= 2:
        for line in detail_lines[1:]:
            if _LOCATION_HINT_RE.search(line):
                room = line
                break

    teacher = _first_non_empty_str(raw, ("teacher", "instructor", "teacher_name"))
    if not teacher and isinstance(detail_raw, str):
        label_match = _TEACHER_LABEL_RE.search(detail_raw)
        if label_match:
            teacher = label_match.group(1).strip()
        elif len(detail_lines) >= 2:
            for line in detail_lines[1:]:
                if line == room:
                    continue
                if any(hint in line for hint in ("老师", "教授", "讲师", "副教授")):
                    teacher = line
                    break

    room = _room_for_teaching_week(room, teaching_week)
    explicit_campus = _first_non_empty_str(raw, ("campus",))
    inferred = infer_campus(
        room,
        explicit_campus=explicit_campus or None,
        extra_text=detail_raw if isinstance(detail_raw, str) else None,
    )
    campus = inferred if inferred != "未知" else explicit_campus.removesuffix("校区")

    start_sec, end_sec = _parse_section_bounds(raw)
    explicit_time = _first_non_empty_str(raw, ("time_range", "time"))
    time_range = explicit_time or _section_time_range(start_sec, end_sec)
    raw_id = raw.get("id")
    day_key = course_date.isoformat() if course_date else f"w{weekday}"
    slot_id = str(raw_id) if raw_id not in (None, "") else f"jw-{day_key}-s{start_sec}-{idx}"

    return StudentCourseSlot(
        id=slot_id,
        course_name=name,
        short_name=name,
        teacher=teacher,
        room=room,
        campus=campus,
        weekday=weekday,
        date=course_date,
        start_section=start_sec,
        end_section=end_sec,
        time_range=time_range,
        is_current=False,
        is_next=False,
    )


def _parse_jw_timetable_courses(
    payload: dict[str, Any] | None,
) -> tuple[list[StudentCourseSlot], int | None]:
    raw_entries = _extract_items(payload, "jw")
    courses: list[StudentCourseSlot] = []
    observed_week: int | None = None

    for day_idx, entry in enumerate(raw_entries):
        raw_tw = entry.get("teaching_week")
        teaching_week = None
        if isinstance(raw_tw, int) and not isinstance(raw_tw, bool) and raw_tw >= 1:
            teaching_week = observed_week = raw_tw

        course_date = None
        raw_date = entry.get("date")
        if raw_date is not None:
            if not isinstance(raw_date, str):
                continue
            try:
                course_date = dt.date.fromisoformat(raw_date[:10])
            except ValueError:
                continue
            weekday = course_date.isoweekday()
        else:
            raw_wd = entry.get("weekday")
            if not isinstance(raw_wd, int) or isinstance(raw_wd, bool) or not 1 <= raw_wd <= 7:
                continue
            weekday = raw_wd

        for key in ("items", "classes", "courses"):
            nested = entry.get(key)
            if isinstance(nested, list):
                for idx, item in enumerate(nested):
                    if isinstance(item, dict):
                        courses.append(
                            _parse_single_jw_course(
                                item,
                                weekday=weekday,
                                idx=idx,
                                course_date=course_date,
                                teaching_week=teaching_week,
                            )
                        )
                break
        else:
            if any(k in entry for k in ("course_name", "name", "title", "detail", "period")):
                courses.append(
                    _parse_single_jw_course(
                        entry,
                        weekday=weekday,
                        idx=day_idx,
                        course_date=course_date,
                        teaching_week=teaching_week,
                    )
                )

    # Coalesce contiguous rows of the exact same course (e.g. separate 1, 2, 3 rows -> 1-3).
    courses.sort(
        key=lambda c: (
            c.date or dt.date.min,
            c.weekday,
            c.course_name,
            c.room,
            c.teacher,
            c.start_section,
            c.end_section,
        )
    )
    merged: list[StudentCourseSlot] = []
    for slot in courses:
        if (
            merged
            and merged[-1].date == slot.date
            and merged[-1].weekday == slot.weekday
            and merged[-1].course_name == slot.course_name
            and merged[-1].room == slot.room
            and merged[-1].teacher == slot.teacher
            and slot.start_section <= merged[-1].end_section + 1
        ):
            prev = merged[-1]
            new_end = max(prev.end_section, slot.end_section)
            merged[-1] = prev.model_copy(
                update={
                    "end_section": new_end,
                    "time_range": _section_time_range(prev.start_section, new_end),
                }
            )
        else:
            merged.append(slot)

    merged.sort(key=lambda c: (c.weekday, c.start_section, c.end_section, c.course_name))
    return merged, observed_week


def _format_due_label(
    due_dt: dt.datetime | None,
    now_shanghai: dt.datetime,
    *,
    submitted: bool | None,
) -> str:
    if due_dt is None:
        return "待定"
    if due_dt < now_shanghai and submitted is False:
        return "已逾期"
    delta_days = (due_dt.date() - now_shanghai.date()).days
    hhmm = due_dt.strftime("%H:%M")
    if delta_days == 0:
        return f"今天 {hhmm}"
    if delta_days == 1:
        return f"明天 {hhmm}"
    if delta_days == 2:
        return f"后天 {hhmm}"
    if delta_days > 2:
        return f"{delta_days}天后"
    return due_dt.strftime("%m-%d %H:%M")


def _classify_todo_urgency(
    hours_remaining: float | None,
    *,
    submitted: bool | None,
) -> TodoUrgency:
    if submitted is not False:
        return "low"
    if hours_remaining is None:
        return "medium"
    if hours_remaining <= 24.0:
        return "critical"
    if hours_remaining <= 72.0:
        return "high"
    if hours_remaining <= 120.0:
        return "medium"
    return "low"


def _parse_canvas_todos(
    result: CliRunResult | None,
    now_shanghai: dt.datetime,
    *,
    syncing: bool,
) -> StudentCanvasTodos:
    if result is None:
        return StudentCanvasTodos(
            status="syncing" if syncing else "unavailable",
            total_pending=0,
            overdue_count=0,
            official_url=CANVAS_PORTAL_URL,
            items=[],
        )

    raw_items = _extract_items(result.payload, "canvas")
    canvas = extract_block(result.payload, "canvas")
    overdue_known = result.status == "ok" and canvas.get("overdue_known") is True
    parsed: list[tuple[int, float, StudentCanvasTodoItem]] = []
    overdue_count = 0
    total_pending = 0

    for idx, raw in enumerate(raw_items):
        title = _first_non_empty_str(raw, ("title", "name", "assignment_name")) or "未命名作业"
        course_name = (
            _first_non_empty_str(raw, ("course", "course_name", "context_name")) or "Canvas"
        )
        due_raw = _first_non_empty_str(raw, ("due", "due_at", "deadline", "due_as_listed")) or None
        submitted_val = raw.get("submitted")
        submitted = submitted_val if isinstance(submitted_val, bool) else None
        course_id = raw.get("course_id")
        url = _first_non_empty_str(raw, ("url", "html_url")) or CANVAS_PORTAL_URL
        raw_id = raw.get("id")
        item_id = str(raw_id) if raw_id not in (None, "") else f"canvas-{idx}"

        due_dt = _parse_due_datetime(due_raw)
        hours_remaining: float | None = None
        if due_dt is not None:
            hours_remaining = (due_dt - now_shanghai).total_seconds() / 3600.0
        past_due = hours_remaining is not None and hours_remaining < 0
        # Keep the nearest upcoming deadline ahead of older overdue work in the compact HUD.
        if submitted is False:
            rank = 1 if past_due else 0
            total_pending += 1
            if past_due:
                overdue_count += 1
        elif submitted is None:
            rank = 2
            if past_due:
                overdue_known = False
        else:
            rank = 3

        item = StudentCanvasTodoItem(
            id=item_id,
            title=title,
            course_id=str(course_id) if course_id is not None else None,
            course_name=course_name,
            due_at=due_dt.isoformat() if due_dt is not None else due_raw,
            due_label=_format_due_label(due_dt, now_shanghai, submitted=submitted),
            urgency=_classify_todo_urgency(hours_remaining, submitted=submitted),
            submitted=submitted is True,
            submission_known=submitted is not None,
            url=url,
        )
        distance = abs(hours_remaining) if hours_remaining is not None else float("inf")
        parsed.append((rank, distance, item))

    parsed.sort(key=lambda row: (row[0], row[1], row[2].title))
    return StudentCanvasTodos(
        status=result.status,
        total_pending=total_pending,
        overdue_count=overdue_count,
        overdue_known=overdue_known,
        official_url=CANVAS_PORTAL_URL,
        items=[row[2] for row in parsed],
    )


def _parse_card_balance(
    result: CliRunResult | None,
    *,
    syncing: bool,
) -> StudentCardBalance:
    if result is None:
        return StudentCardBalance(
            status="syncing" if syncing else "unavailable",
            balance_text="--",
            subtitle="正在同步一卡通余额..." if syncing else "一卡通余额暂不可用",
            official_url=CARD_PORTAL_URL,
        )

    items = _extract_items(result.payload, "card")
    if not items and result.payload:
        items = [extract_block(result.payload, "card")]
    if items:
        first = items[0]
        raw_bal = first.get("balance")
        if raw_bal is not None and str(raw_bal).strip():
            bal_str = str(raw_bal).strip()
            try:
                bal_text = f"¥ {float(bal_str):.2f}"
            except ValueError:
                bal_text = bal_str if bal_str.startswith("¥") else f"¥ {bal_str}"
            subtitle = _first_non_empty_str(first, ("source", "subtitle")) or "校园一卡通"
            url = _first_non_empty_str(first, ("url",)) or CARD_PORTAL_URL
            return StudentCardBalance(
                status="ok",
                balance_text=bal_text,
                subtitle=subtitle,
                official_url=url,
            )

    if result.status == "login_required":
        return StudentCardBalance(
            status="login_required",
            balance_text="--",
            subtitle="需完成一卡通认证",
            official_url=CARD_PORTAL_URL,
        )
    return StudentCardBalance(
        status="unavailable" if result.status == "ok" else result.status,
        balance_text="--",
        subtitle=result.notice or "一卡通余额暂未获取到",
        official_url=CARD_PORTAL_URL,
    )


def _parse_yourtj_hot(res: CliRunResult | None) -> StudentYourtjHot:
    if res is None:
        return StudentYourtjHot(status="syncing", official_url=YOURTJ_HOT_URL, items=[])

    raw_items = _extract_items(res.payload, "yourtj")
    if not raw_items:
        return StudentYourtjHot(
            status="ok" if res.status == "ok" else "unavailable",
            official_url=YOURTJ_HOT_URL,
            items=[],
        )

    items: list[YourtjHotItem] = []
    for idx, raw in enumerate(raw_items[:12]):
        title = _first_non_empty_str(raw, ("title", "name"))
        if not title:
            continue
        raw_id = raw.get("id")
        topic_id = str(raw_id) if raw_id not in (None, "") else f"hot-{idx}"
        category = "热议"
        raw_cats = raw.get("categories")
        if isinstance(raw_cats, list):
            for cat in raw_cats:
                if isinstance(cat, str) and cat.strip():
                    category = cat.strip()
                    break
        elif isinstance(raw.get("category"), str) and raw["category"].strip():
            category = raw["category"].strip()

        def _nonneg_int(val: Any) -> int:
            if isinstance(val, int) and not isinstance(val, bool):
                return max(0, val)
            if isinstance(val, float):
                return max(0, round(val))
            return 0

        items.append(
            YourtjHotItem(
                id=topic_id,
                title=title,
                category=category,
                author=_first_non_empty_str(raw, ("author", "username")) or "同济同学",
                reply_count=_nonneg_int(raw.get("reply_count")),
                view_count=_nonneg_int(raw.get("view_count")),
                like_count=_nonneg_int(raw.get("like_count")),
                url=_first_non_empty_str(raw, ("url",)) or YOURTJ_HOT_URL,
            )
        )

    return StudentYourtjHot(
        status="ok" if items else "unavailable",
        official_url=YOURTJ_HOT_URL,
        items=items,
    )


def _format_meter_reading(
    result: CliRunResult | None,
    *,
    prefix_label: str,
    value_keys: tuple[str, ...],
    unit_key: str,
    default_unit: str,
) -> str | None:
    if result is None or result.status not in ("ok", "partial"):
        return None
    items = _extract_items(result.payload, "dorm")
    if not items:
        return None
    first = items[0]
    unit = _first_non_empty_str(first, (unit_key, "unit")) or default_unit
    for key in value_keys:
        val = first.get(key)
        if val is not None and str(val).strip():
            return f"{prefix_label} {str(val).strip()} {unit}"
    return None


def _clean_dorm_notice(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    cleaned = re.sub(r"^\s*dorm\s*[:：]\s*", "", raw.strip(), flags=re.IGNORECASE)
    return cleaned or None


def _query_dorm_balance_sync(
    runner: TongjiCliRunner,
    *,
    c: str,
    b: str,
    f: str,
    r: str,
    room_label: str,
    refresh: bool = False,
) -> StudentDormBalance:
    elec_args = ["dorm", "electricity", "--meter", c, b, f, r]
    water_args = ["dorm", "water", "--meter", c, b, f, r]

    def _safe_run(args: list[str]) -> CliRunResult | None:
        try:
            return runner.run(args, use_cache=not refresh)
        except Exception:
            logger.debug("dorm meter query failed for args=%s", args[:2], exc_info=True)
            return None

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="dorm-meter") as pool:
        elec_fut = pool.submit(_safe_run, elec_args)
        water_fut = pool.submit(_safe_run, water_args)
        elec_res = elec_fut.result()
        water_res = water_fut.result()

    elec_text = _format_meter_reading(
        elec_res,
        prefix_label="电",
        value_keys=("remaining_electricity", "remaining", "balance", "electricity"),
        unit_key="electricity_unit",
        default_unit="度",
    )
    water_text = _format_meter_reading(
        water_res,
        prefix_label="水",
        value_keys=("remaining_water", "remaining", "balance", "water"),
        unit_key="water_unit",
        default_unit="吨",
    )

    if elec_text and water_text:
        return StudentDormBalance(
            status="ok",
            electricity_text=elec_text,
            water_text=water_text,
            room_label=room_label,
            notice=None,
        )
    if elec_text or water_text:
        notice = (
            _clean_dorm_notice(
                (water_res.notice if water_res and not water_text else None)
                or (elec_res.notice if elec_res and not elec_text else None)
            )
            or "部分水电数据暂未获取到（需校内网或 VPN）"
        )
        return StudentDormBalance(
            status="partial",
            electricity_text=elec_text or "--",
            water_text=water_text or "--",
            room_label=room_label,
            notice=notice,
        )

    fallback_notice = (
        _clean_dorm_notice(
            (elec_res.notice if elec_res else None) or (water_res.notice if water_res else None)
        )
        or "同济校内宿舍水电查询仅限校园网或校内 VPN 访问"
    )
    return StudentDormBalance(
        status="unavailable",
        electricity_text="--",
        water_text="--",
        room_label=room_label,
        notice=fallback_notice,
    )


def _store_dorm_swr(
    key: _DormCacheKey,
    value: StudentDormBalance,
    expected_epoch: int,
) -> None:
    now_mono = time.monotonic()
    fresh_ttl = (
        DORM_SWR_FRESH_SECONDS
        if value.status in ("ok", "partial")
        else DORM_NEGATIVE_COOLDOWN_SECONDS
    )
    stale_ttl = (
        DORM_SWR_STALE_SECONDS
        if value.status in ("ok", "partial")
        else DORM_NEGATIVE_COOLDOWN_SECONDS
    )
    with _PERSONAL_LOCK:
        if _PERSONAL_CACHE_EPOCH != expected_epoch:
            return
        previous = _DORM_SWR_CACHE.get(key)
        status = value.status
        fetched_at = utc_iso_now() if status in ("ok", "partial") else None
        if not fetched_at and previous and previous.fetched_at and previous.stale_until > now_mono:
            value, fetched_at = previous.value, previous.fetched_at
            stale_ttl = previous.stale_until - now_mono
        _DORM_INFLIGHT.discard(key)
        _DORM_SWR_CACHE[key] = _DormCacheEntry(
            fetched_at=fetched_at,
            status=status,
            fresh_until=now_mono + fresh_ttl,
            stale_until=now_mono + stale_ttl,
            value=value,
        )
        _notify_board_change()


def _spawn_dorm_swr_refresh(
    runner: TongjiCliRunner,
    *,
    key: _DormCacheKey,
    c: str,
    b: str,
    f: str,
    r: str,
    room_label: str,
    expected_epoch: int,
    refresh: bool = False,
) -> None:
    def _worker() -> None:
        try:
            res = _query_dorm_balance_sync(
                runner, c=c, b=b, f=f, r=r, room_label=room_label, refresh=refresh
            )
            _store_dorm_swr(key, res, expected_epoch)
        finally:
            with _PERSONAL_LOCK:
                _DORM_INFLIGHT.discard(key)

    try:
        threading.Thread(
            target=_worker,
            name="tongji-dorm-swr-refresh",
            daemon=True,
        ).start()
    except Exception:
        with _PERSONAL_LOCK:
            _DORM_INFLIGHT.discard(key)
        logger.debug("failed to spawn dorm SWR refresh thread", exc_info=True)


def _fetch_dorm_balance(
    runner: TongjiCliRunner,
    *,
    campus: str | None,
    building: str | None,
    floor: str | None,
    room: str | None,
    use_demo: bool,
    refresh: bool = False,
) -> StudentDormBalance:
    c = (campus or "").strip()
    b = (building or "").strip()
    f = (floor or "").strip()
    r = (room or "").strip()

    if not (c and b and f and r):
        if use_demo:
            return StudentDormBalance(
                status="ok",
                electricity_text="电 48.2 度",
                water_text="水 9.4 吨",
                room_label="嘉定 友园8号楼 422",
                notice="演示寝室水电余量，前往设置可绑定本人寝室",
            )
        return StudentDormBalance(
            status="unconfigured",
            electricity_text="--",
            water_text="--",
            room_label="未绑定寝室",
            notice="前往设置绑定寝室查水电",
        )

    short_campus = re.sub(r"(?:校区|ISIMS)$", "", c, flags=re.IGNORECASE).strip() or c
    room_part = r if r.startswith(b) else f"{b} {r}"
    room_label = f"{short_campus} {room_part}"
    if not runner.is_installed():
        return StudentDormBalance(
            status="unavailable",
            electricity_text="--",
            water_text="--",
            room_label=room_label,
            notice="未检测到 tongji CLI，暂无法查询宿舍水电",
        )

    # Live mode: strictly non-blocking SWR so slow/off-intranet dorm meters never stall HTTP or DB.
    key: _DormCacheKey = (id(runner), c, b, f, r)
    now_mono = time.monotonic()
    should_spawn = False
    cached_value: StudentDormBalance | None = None
    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
        entry = _DORM_SWR_CACHE.get(key)
        if entry is not None:
            if not refresh and now_mono < entry.fresh_until:
                return entry.value
            if now_mono < entry.stale_until:
                cached_value = entry.value
                if key not in _DORM_INFLIGHT and not _should_skip_background_threads():
                    _DORM_INFLIGHT.add(key)
                    should_spawn = True
            else:
                _DORM_SWR_CACHE.pop(key, None)
        if cached_value is None and key not in _DORM_INFLIGHT:
            if not _should_skip_background_threads():
                _DORM_INFLIGHT.add(key)
                should_spawn = True

    if not is_live_cli_runner(runner) and (cached_value is None or refresh):
        value = _query_dorm_balance_sync(
            runner, c=c, b=b, f=f, r=r, room_label=room_label, refresh=refresh
        )
        _store_dorm_swr(key, value, epoch)
        return value
    if should_spawn:
        _spawn_dorm_swr_refresh(
            runner,
            key=key,
            c=c,
            b=b,
            f=f,
            r=r,
            room_label=room_label,
            expected_epoch=epoch,
            refresh=refresh,
        )

    if cached_value is not None:
        return cached_value

    return StudentDormBalance(
        status="syncing",
        electricity_text="--",
        water_text="--",
        room_label=room_label,
        notice="正在后台查询宿舍水电（需校内网或 VPN）...",
    )


def _dedupe_non_empty(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in values:
        cleaned = raw.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered.append(cleaned)
    return ordered


_DORM_CATALOG_CACHE_PATH = (
    (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        if sys.platform == "win32"
        else Path.home() / "Library" / "Application Support"
    )
    / "TongjiHUD"
    / "dorm_locations_cache.json"
)


def _dorm_catalog_key(c: str | None, b: str | None, f: str | None) -> str:
    return "\x1f".join((c or "", b or "", f or ""))


def _read_dorm_catalog_disk(key: str) -> list[str]:
    try:
        if not _DORM_CATALOG_CACHE_PATH.is_file():
            return []
        raw = json.loads(_DORM_CATALOG_CACHE_PATH.read_text(encoding="utf-8"))
        vals = raw.get(key) if isinstance(raw, dict) else None
        if isinstance(vals, list):
            return _dedupe_non_empty([str(v) for v in vals if isinstance(v, str)])
    except Exception:
        logger.debug("dorm catalog disk read failed", exc_info=True)
    return []


def _write_dorm_catalog_disk(key: str, values: list[str]) -> None:
    if not values:
        return
    try:
        data: dict[str, list[str]] = {}
        if _DORM_CATALOG_CACHE_PATH.is_file():
            loaded = json.loads(_DORM_CATALOG_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = {str(k): v for k, v in loaded.items() if isinstance(v, list)}
        data[key] = values
        _DORM_CATALOG_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _DORM_CATALOG_CACHE_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        logger.debug("dorm catalog disk write failed", exc_info=True)


def fetch_dorm_locations(
    *,
    campus: str | None = None,
    building: str | None = None,
    floor: str | None = None,
    runner: TongjiCliRunner | None = None,
) -> DormLocationsResponse:
    """Fetch TTL-cached Tongji dorm campuses/buildings/floors/rooms with disk + offline fallback."""
    cli = runner or get_runner()
    c = (campus or "").strip() or None
    b = (building or "").strip() or None
    f = (floor or "").strip() or None

    if b is not None and c is None:
        return DormLocationsResponse(
            status="partial",
            campuses=list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[],
            floors=[],
            rooms=[],
            notice="请先选择校区再查询楼栋、楼层与房号",
        )
    if f is not None and (c is None or b is None):
        return DormLocationsResponse(
            status="partial",
            campuses=list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[],
            floors=[],
            rooms=[],
            notice="请先选择校区与楼栋再查询房号",
        )

    if not cli.is_installed():
        return DormLocationsResponse(
            status="fallback",
            campuses=list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[b] if b else [],
            floors=[f] if f else [],
            rooms=[],
            notice="未检测到 tongji CLI，已提供同济四大校区供选择",
        )

    cache_key = (id(cli), c, b, f)
    now_mono = time.monotonic()
    with _PERSONAL_LOCK:
        cached = _DORM_LOCATIONS_CACHE.get(cache_key)
        if cached is not None and now_mono < cached[0]:
            return cached[1]

    args = ["dorm", "locations"]
    if c is not None:
        args.extend(["--campus", c])
        if b is not None:
            args.extend(["--building", b])
            if f is not None:
                args.extend(["--floor", f])

    try:
        res = cli.run(args)
    except Exception:
        logger.debug("dorm locations query failed", exc_info=True)
        res = None

    items = _extract_items(res.payload if res else None, "dorm")
    cli_ok = res is not None and res.status in ("ok", "partial")
    clean_notice = _clean_dorm_notice(res.notice if res else None)
    live_disk = is_live_cli_runner(cli)
    disk_key = _dorm_catalog_key(c, b, f)

    def _resolve_level(
        keys: tuple[str, ...],
        fallback_msg: str,
        build_ok: Callable[[list[str], str | None], DormLocationsResponse],
        fallback_campuses: list[str] | None = None,
    ) -> DormLocationsResponse:
        vals = _dedupe_non_empty([_first_non_empty_str(i, keys) for i in items])
        if cli_ok and vals:
            if live_disk:
                _write_dorm_catalog_disk(disk_key, vals)
            return build_ok(vals, None)
        if live_disk:
            disk_vals = _read_dorm_catalog_disk(disk_key)
            if disk_vals:
                return build_ok(disk_vals, "已使用本地缓存宿舍目录（连校园网或 VPN 后可刷新）")
        return DormLocationsResponse(
            status="fallback",
            campuses=fallback_campuses
            if fallback_campuses is not None
            else list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[],
            floors=[],
            rooms=[],
            notice=clean_notice or fallback_msg,
        )

    if c is None:
        result = _resolve_level(
            ("campus", "name"),
            "校内宿舍目录暂不可达（仅限同济校园网或校内 VPN），已提供同济四大校区",
            lambda vals, note: DormLocationsResponse(
                status="ok", campuses=vals, buildings=[], floors=[], rooms=[], notice=note
            ),
        )
    elif b is None:
        result = _resolve_level(
            ("dorm_building", "building", "name"),
            "校内楼栋目录暂不可达（仅限同济校园网或校内 VPN）",
            lambda vals, note: DormLocationsResponse(
                status="ok", campuses=[c], buildings=vals, floors=[], rooms=[], notice=note
            ),
        )
    elif f is None:
        result = _resolve_level(
            ("floor", "name"),
            "校内楼层目录暂不可达（仅限同济校园网或校内 VPN）",
            lambda vals, note: DormLocationsResponse(
                status="ok", campuses=[c], buildings=[b], floors=vals, rooms=[], notice=note
            ),
        )
    else:
        result = _resolve_level(
            ("dorm_room", "room", "name"),
            "校内房号目录暂不可达（仅限同济校园网或校内 VPN）",
            lambda vals, note: DormLocationsResponse(
                status="ok", campuses=[c], buildings=[b], floors=[f], rooms=vals, notice=note
            ),
        )

    ttl = (
        DORM_LOCATIONS_OK_TTL_SECONDS
        if result.status == "ok"
        else DORM_LOCATIONS_FALLBACK_TTL_SECONDS
    )
    with _PERSONAL_LOCK:
        if len(_DORM_LOCATIONS_CACHE) >= _MAX_L1_ENTRIES:
            _DORM_LOCATIONS_CACHE.clear()
        _DORM_LOCATIONS_CACHE[cache_key] = (time.monotonic() + ttl, result)
    return result


def student_board_access(
    runner: TongjiCliRunner,
    user_profile: UserProfile | None,
    sites: dict[str, str],
    *,
    cli_installed: bool,
    demo: bool,
) -> tuple[bool, bool]:
    """Resolve campus access and demo mode for both live and term-wide student views."""
    tongji_connected = sites.get("jw") == "authenticated" or sites.get("canvas") == "authenticated"
    has_active_iam_session = (
        user_profile is not None
        and user_profile.display_name not in DEMO_DISPLAY_NAMES
        and cli_installed
        and not (sites.get("jw") == "login_required" and sites.get("canvas") == "login_required")
    )
    effective_connected = tongji_connected or (
        has_active_iam_session and is_live_cli_runner(runner)
    )

    use_demo = demo or (
        user_profile is not None
        and user_profile.display_name in DEMO_DISPLAY_NAMES
        and not tongji_connected
    )
    return effective_connected, use_demo


def build_student_board(
    request: Request,
    db: Session,
    settings: Settings,
    *,
    week: TimetableWeekMode = "this",
    demo: bool = False,
    refresh: BoardRefresh | None = None,
    dorm_campus: str | None = None,
    dorm_building: str | None = None,
    dorm_floor: str | None = None,
    dorm_room: str | None = None,
    now: dt.datetime | None = None,
) -> StudentBoardResponse:
    """Build the unified Tongji Student Edge HUD board without blocking on cold Chrome."""
    runner = get_runner()
    cli_installed = runner.is_installed()
    user_profile = resolve_optional_user(request, db, settings)
    # Release pooled DB connection immediately before any CLI/HTTP work so pool never exhausts.
    release_read_session_if_clean(db)
    sites, _checked_at, _fresh = read_cached_site_statuses(cli_installed)

    now_shanghai = (
        now.astimezone(SHANGHAI_TZ)
        if now is not None and now.tzinfo is not None
        else (now.replace(tzinfo=SHANGHAI_TZ) if now is not None else dt.datetime.now(SHANGHAI_TZ))
    )

    dorm_tuple = (
        (dorm_campus or "").strip(),
        (dorm_building or "").strip(),
        (dorm_floor or "").strip(),
        (dorm_room or "").strip(),
    )
    user_key = (
        f"{user_profile.user_id}:{user_profile.display_name}"
        if user_profile is not None
        else "anon"
    )
    with _PERSONAL_LOCK:
        personal_ver = _PERSONAL_CACHE_VERSION

    l1_key: _BoardL1Key = (
        id(runner),
        cli_installed,
        user_key,
        tuple(sorted(sites.items())),
        week,
        demo,
        dorm_tuple,
        now_shanghai.strftime("%Y-%m-%d %H:%M"),
        personal_ver,
    )

    now_mono = time.monotonic()
    with _BOARD_L1_LOCK:
        cached = _BOARD_L1_CACHE.get(l1_key) if refresh is None else None
        if cached is not None:
            if now_mono < cached.expires_at:
                return cached.value
            _BOARD_L1_CACHE.pop(l1_key, None)

    effective_connected, use_demo = student_board_access(
        runner, user_profile, sites, cli_installed=cli_installed, demo=demo
    )
    today_weekday = now_shanghai.isoweekday()

    sources: dict[str, BoardSource] = {}
    if cli_installed:
        hot_result, sources["yourtj"] = _read_board_source(runner, _HOT, refresh)
        yourtj_hot = _parse_yourtj_hot(hot_result)
    else:
        yourtj_hot = StudentYourtjHot(status="unavailable", official_url=YOURTJ_HOT_URL, items=[])
    dorm_balance = _fetch_dorm_balance(
        runner,
        campus=dorm_tuple[0] or None,
        building=dorm_tuple[1] or None,
        floor=dorm_tuple[2] or None,
        room=dorm_tuple[3] or None,
        use_demo=use_demo,
        refresh=refresh in ("all", "dorm"),
    )
    if all(dorm_tuple):
        dorm_key = (id(runner), *dorm_tuple)
        with _PERSONAL_LOCK:
            cached_dorm = _DORM_SWR_CACHE.get(dorm_key)
            sources["dorm"] = BoardSource(
                status=cached_dorm.status if cached_dorm else dorm_balance.status,
                fetched_at=cached_dorm.fetched_at if cached_dorm else None,
                refreshing=dorm_key in _DORM_INFLIGHT,
            )

    is_demo_data = False
    if use_demo:
        is_demo_data = True
        semester_label, week_number = _derive_semester_meta(now_shanghai.date(), week)
        demo_courses = _build_demo_courses(now_shanghai, "this")
        banner, flagged_courses = compute_current_or_next_class(
            demo_courses,
            now_shanghai,
            authenticated_or_demo=True,
        )
        # Ensure State 1 & State 2 always show an alive `in_progress` or `upcoming` banner in
        # demo mode even after 21:45 or on weekends.
        if banner.state == "done_today" and flagged_courses:
            next_course = min(
                flagged_courses,
                key=lambda c: (
                    (c.weekday - today_weekday) % 7 or 7,
                    c.start_section,
                ),
            )
            next_idx = flagged_courses.index(next_course)
            flagged_courses[next_idx] = next_course.model_copy(update={"is_next": True})
            wd_label = WEEKDAY_LABELS[next_course.weekday]
            banner = StudentClassBanner(
                state="upcoming",
                course_name=next_course.course_name,
                status_label=f"{wd_label}即将开课 · 演示",
                time_range=next_course.time_range,
                room=next_course.room,
                section_label=_section_label(next_course.start_section, next_course.end_section),
                campus=next_course.campus,
                progress_percent=0,
            )
        week_timetable = StudentWeekTimetable(
            semester_label=semester_label,
            week_number=week_number,
            week_mode=week,
            today_weekday=today_weekday,
            courses=flagged_courses if week == "this" else _build_demo_courses(now_shanghai, week),
        )
        canvas_todos = _build_demo_canvas_todos(now_shanghai)
        card_balance = StudentCardBalance(
            status="ok",
            balance_text="¥ 86.50",
            subtitle="演示校园一卡通 · 可正常消费",
            official_url=CARD_PORTAL_URL,
        )
    elif effective_connected:
        if is_live_cli_runner(runner):
            spawn_personal_cache_warmup(runner, week=week, refresh=refresh)
        commands = _board_commands(week)
        tt_res, sources["jw"] = _read_board_source(runner, commands["jw"], refresh)
        cv_res, sources["canvas"] = _read_board_source(runner, commands["canvas"], refresh)
        card_res, sources["card"] = _read_board_source(runner, commands["card"], refresh)
        timetable_payload = tt_res.payload if tt_res else None
        raw_courses, observed_week = _parse_jw_timetable_courses(timetable_payload)
        days = _extract_items(timetable_payload, "jw")

        # Browsing next week changes only the grid, never today's class or countdown.
        current_courses, current_result = raw_courses, tt_res
        if week == "next":
            if is_live_cli_runner(runner):
                spawn_personal_cache_warmup(runner, week="this")
            current_result, sources["current"] = _read_board_source(
                runner, _board_commands("this")["jw"]
            )
            current_courses, _ = _parse_jw_timetable_courses(
                current_result.payload if current_result else None
            )
        banner, flagged_courses = compute_current_or_next_class(
            current_courses,
            now_shanghai,
            authenticated_or_demo=True,
            syncing=current_result is None,
            unavailable=current_result is not None and current_result.status != "ok",
        )
        if week == "next":
            flagged_courses = raw_courses
        week_timetable = StudentWeekTimetable(
            semester_label=_first_non_empty_str(days[0], ("semester",)) if days else "",
            week_number=observed_week,
            week_mode=week,
            today_weekday=today_weekday,
            courses=flagged_courses,
        )
        canvas_todos = _parse_canvas_todos(cv_res, now_shanghai, syncing=cv_res is None)
        card_balance = _parse_card_balance(card_res, syncing=card_res is None)
    else:
        banner, flagged_courses = compute_current_or_next_class(
            [],
            now_shanghai,
            authenticated_or_demo=False,
        )
        week_timetable = StudentWeekTimetable(
            semester_label="",
            week_number=None,
            week_mode=week,
            today_weekday=today_weekday,
            courses=flagged_courses,
        )
        canvas_todos = StudentCanvasTodos(
            status="login_required",
            total_pending=0,
            overdue_count=0,
            official_url=CANVAS_PORTAL_URL,
            items=[],
        )
        card_balance = StudentCardBalance(
            status="login_required",
            balance_text="--",
            subtitle="登录后同步余额",
            official_url=CARD_PORTAL_URL,
        )

    latest_sites, _latest_checked, _latest_fresh = read_cached_site_statuses(cli_installed)
    latest_tongji_connected, _ = student_board_access(
        runner, user_profile, latest_sites, cli_installed=cli_installed, demo=demo
    )
    latest_authenticated = (user_profile is not None) or latest_tongji_connected
    latest_user_name = (
        user_profile.display_name
        if user_profile is not None
        else ("同济统一认证用户" if latest_tongji_connected else None)
    )

    result = StudentBoardResponse(
        generated_at=utc_iso_now(),
        sources=sources,
        is_demo_data=is_demo_data,
        auth_state=StudentAuthState(
            authenticated=latest_authenticated,
            tongji_connected=latest_tongji_connected,
            user_name=latest_user_name,
            sites=latest_sites,
        ),
        current_or_next_class=banner,
        week_timetable=week_timetable,
        canvas_todos=canvas_todos,
        card_balance=card_balance,
        dorm_balance=dorm_balance,
        yourtj_hot=yourtj_hot,
    )

    # A newly published board must not be overwritten by an older read.
    with _PERSONAL_LOCK:
        if personal_ver != _PERSONAL_CACHE_VERSION:
            return result
    store_mono = time.monotonic()
    with _BOARD_L1_LOCK:
        if len(_BOARD_L1_CACHE) >= _MAX_L1_ENTRIES:
            expired = [k for k, v in _BOARD_L1_CACHE.items() if store_mono >= v.expires_at]
            for k in expired:
                _BOARD_L1_CACHE.pop(k, None)
            if len(_BOARD_L1_CACHE) >= _MAX_L1_ENTRIES:
                _BOARD_L1_CACHE.clear()
        _BOARD_L1_CACHE[l1_key] = _L1BoardEntry(
            expires_at=store_mono + STUDENT_BOARD_L1_TTL_SECONDS,
            value=result,
        )
    return result
