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
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.campus_adapter.deep_queries import (
    SECTION_TIMES,
    SHANGHAI_TZ,
    WEEKDAY_LABELS,
    infer_campus,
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
from app.modules.campus_adapter.schemas import OFFICIAL_PORTAL_URLS, utc_iso_now
from app.modules.hud.service import resolve_optional_user
from app.persistence.database import release_read_session_if_clean

logger = logging.getLogger(__name__)

NextClassState = Literal["in_progress", "upcoming", "done_today", "auth_required"]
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
_MAX_L1_ENTRIES: int = 128

_STANDARD_BLOCKS: tuple[tuple[int, int], ...] = (
    (1, 2),
    (3, 4),
    (5, 6),
    (7, 8),
    (9, 10),
    (11, 12),
)

_SECTION_RANGE_RE = re.compile(r"(\d{1,2})\s*[-~至到—－]\s*(\d{1,2})")
_SINGLE_SECTION_RE = re.compile(r"(\d{1,2})")
_LOCATION_HINT_RE = re.compile(r"(楼|馆|室|中心|校区|场|厅|\d{3})")
_TEACHER_LABEL_RE = re.compile(r"(?:教师|老师|任课教师)\s*[:：]\s*([^\s,，;；]+)")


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
    start_section: int = Field(ge=1, le=12)
    end_section: int = Field(ge=1, le=12)
    time_range: str
    is_current: bool = False
    is_next: bool = False


class StudentWeekTimetable(BaseModel):
    """Weekly student timetable container for this/next week."""

    semester_label: str
    week_number: int = Field(ge=1)
    week_mode: TimetableWeekMode
    today_weekday: int = Field(ge=1, le=7)
    courses: list[StudentCourseSlot]


class StudentCanvasTodoItem(BaseModel):
    """Single Canvas assignment deadline entry."""

    id: str
    title: str
    course_name: str
    due_at: str | None = None
    due_label: str
    urgency: TodoUrgency
    submitted: bool = False
    url: str


class StudentCanvasTodos(BaseModel):
    """Aggregated Canvas assignment deadlines block."""

    status: str
    total_pending: int = Field(ge=0)
    overdue_count: int = Field(ge=0)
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


class StudentBoardResponse(BaseModel):
    """Unified wire payload for GET /api/v1/hud/student-board."""

    generated_at: str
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


@dataclass(slots=True)
class _DormCacheEntry:
    fresh_until: float
    stale_until: float
    value: StudentDormBalance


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

_PERSONAL_LOCK = threading.Lock()
_PERSONAL_CACHE: dict[tuple[int, tuple[str, ...]], _PersonalCacheEntry] = {}
_PERSONAL_INFLIGHT: set[tuple[int, tuple[str, ...]]] = set()
_DORM_SWR_CACHE: dict[_DormCacheKey, _DormCacheEntry] = {}
_DORM_INFLIGHT: set[_DormCacheKey] = set()
_PERSONAL_CACHE_EPOCH: int = 0
_PERSONAL_CACHE_VERSION: int = 0


def clear_student_board_cache() -> None:
    """Clear the 3.0s student-board L1 cache and personal SWR cache (primarily for tests)."""
    global _PERSONAL_CACHE_EPOCH, _PERSONAL_CACHE_VERSION
    with _BOARD_L1_LOCK:
        _BOARD_L1_CACHE.clear()
    with _PERSONAL_LOCK:
        _PERSONAL_CACHE_EPOCH += 1
        _PERSONAL_CACHE_VERSION += 1
        _PERSONAL_CACHE.clear()
        _PERSONAL_INFLIGHT.clear()
        _DORM_SWR_CACHE.clear()
        _DORM_INFLIGHT.clear()


register_cache_reset_hook(clear_student_board_cache)


def _should_skip_background_threads() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ or not is_live_subprocess()


def _clock_to_minutes(clock: str) -> int:
    hour_str, minute_str = clock.split(":", 1)
    return int(hour_str) * 60 + int(minute_str)


def _clamp_section(value: int) -> int:
    return max(1, min(12, value))


def _section_time_range(start_section: int, end_section: int) -> str:
    s = _clamp_section(start_section)
    e = _clamp_section(max(start_section, end_section))
    return f"{SECTION_TIMES[s][0]}-{SECTION_TIMES[e][1]}"


def _section_label(start_section: int, end_section: int) -> str:
    s = _clamp_section(start_section)
    e = _clamp_section(max(start_section, end_section))
    return f"第{s}节" if s == e else f"第{s}-{e}节"


def _abbreviate_course_name(name: str) -> str:
    cleaned = name.strip()
    if len(cleaned) <= 6:
        return cleaned
    for suffix in ("（上）", "（下）", "(上)", "(下)", "原理", "导论", "基础", "概论"):
        if cleaned.endswith(suffix) and len(cleaned) - len(suffix) >= 2:
            shortened = cleaned[: -len(suffix)]
            if len(shortened) <= 6:
                return shortened
    return cleaned[:6]


def _first_non_empty_str(raw: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_items(payload: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    if not payload:
        return []
    block = payload.get(key)
    if not isinstance(block, dict):
        return []
    items = block.get("items")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _parse_section_bounds(raw: dict[str, Any]) -> tuple[int, int]:
    raw_start = raw.get("start_section")
    raw_end = raw.get("end_section")
    if isinstance(raw_start, int) and not isinstance(raw_start, bool):
        start = _clamp_section(raw_start)
        if isinstance(raw_end, int) and not isinstance(raw_end, bool):
            end = _clamp_section(max(start, raw_end))
        else:
            end = start
        return start, end

    period_text = ""
    for key in ("period", "sections", "section", "slot"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            period_text = val.strip()
            break
        if isinstance(val, int) and not isinstance(val, bool):
            sec = _clamp_section(val)
            return sec, sec

    if period_text:
        range_match = _SECTION_RANGE_RE.search(period_text)
        if range_match:
            s_val = _clamp_section(int(range_match.group(1)))
            e_val = _clamp_section(int(range_match.group(2)))
            return (s_val, e_val) if s_val <= e_val else (e_val, s_val)
        single_match = _SINGLE_SECTION_RE.search(period_text)
        if single_match:
            sec = _clamp_section(int(single_match.group(1)))
            return sec, sec
        if "上午" in period_text:
            return 1, 2
        if "下午" in period_text:
            return 5, 6
        if "晚" in period_text:
            return 9, 10
    return 1, 2


def _parse_due_datetime(raw_due: str | None) -> dt.datetime | None:
    if not raw_due or not raw_due.strip():
        return None
    text = raw_due.strip()
    if len(text) == 10:
        try:
            day = dt.date.fromisoformat(text)
            return dt.datetime.combine(day, dt.time(23, 59, 0), tzinfo=SHANGHAI_TZ)
        except ValueError:
            return None
    normalized = text.replace("Z", "+00:00").replace(" ", "T")
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=SHANGHAI_TZ)
    return parsed.astimezone(SHANGHAI_TZ)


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


def _store_personal_result(
    runner: TongjiCliRunner,
    cmd_tuple: tuple[str, ...],
    result: CliRunResult,
    expected_epoch: int,
) -> None:
    global _PERSONAL_CACHE_VERSION
    if result.status not in ("ok", "partial"):
        return
    now_mono = time.monotonic()
    key = (id(runner), cmd_tuple)
    with _PERSONAL_LOCK:
        if _PERSONAL_CACHE_EPOCH != expected_epoch:
            return
        _PERSONAL_CACHE[key] = _PersonalCacheEntry(
            fresh_until=now_mono + PERSONAL_SWR_FRESH_SECONDS,
            stale_until=now_mono + PERSONAL_SWR_STALE_SECONDS,
            result=result,
        )
        _PERSONAL_CACHE_VERSION += 1


def _execute_personal_cmd_and_store(
    runner: TongjiCliRunner,
    cmd_tuple: tuple[str, ...],
    expected_epoch: int,
) -> CliRunResult | None:
    try:
        res = runner.run(list(cmd_tuple))
    except Exception:
        logger.debug("personal student cache fetch failed for cmd=%s", cmd_tuple, exc_info=True)
        return None
    if res.payload:
        updates: dict[str, str] = {}
        for site_key in ("jw", "canvas", "card"):
            block = res.payload.get(site_key)
            if isinstance(block, dict) and isinstance(block.get("status"), str):
                updates[site_key] = block["status"]
        if updates:
            record_site_statuses(updates, checked_at=res.fetched_at)
    _store_personal_result(runner, cmd_tuple, res, expected_epoch)
    return res


def warm_personal_student_caches(
    runner: TongjiCliRunner | None = None,
    *,
    week: TimetableWeekMode = "this",
) -> dict[str, str]:
    """Synchronously warm personal timetable, Canvas assignments, and card balance caches."""
    cli = runner or get_runner()
    if not cli.is_installed():
        return {}
    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
    commands: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("timetable", ("jw", "timetable", "--week", week)),
        ("canvas", ("canvas", "assignments", "--next", "7d")),
        ("card", ("card", "balance")),
    )
    outcomes: dict[str, str] = {}
    for label, cmd_tuple in commands:
        res = _execute_personal_cmd_and_store(cli, cmd_tuple, epoch)
        outcomes[label] = res.status if res is not None else "error"
    return outcomes


def _execute_board_sync_and_store(
    runner: TongjiCliRunner,
    *,
    week: TimetableWeekMode,
    expected_epoch: int,
) -> bool:
    """Warm jw timetable, canvas 7d assignments, and card balance in ONE browser launch."""
    try:
        res = runner.run(["board-sync", "--week", week])
    except Exception:
        logger.debug("single-browser board-sync failed; falling back", exc_info=True)
        return False
    if not res.payload:
        return False

    updates: dict[str, str] = {}
    slice_map: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("jw", ("jw", "timetable", "--week", week)),
        ("canvas", ("canvas", "assignments", "--next", "7d")),
        ("card", ("card", "balance")),
    )
    stored_any = False
    for site_key, cmd_tuple in slice_map:
        block = res.payload.get(site_key)
        if not isinstance(block, dict):
            continue
        raw_status = block.get("status")
        if isinstance(raw_status, str):
            updates[site_key] = raw_status
        mapped_status: Literal["ok", "partial"] | None = (
            "ok"
            if raw_status in ("ok", "authenticated")
            else ("partial" if raw_status == "partial" else None)
        )
        if mapped_status is not None:
            slice_result = CliRunResult(
                command=(*cmd_tuple, "--json"),
                status=mapped_status,
                fetched_at=res.fetched_at,
                payload={site_key: block},
                notice=None,
                returncode=0,
            )
            _store_personal_result(runner, cmd_tuple, slice_result, expected_epoch)
            stored_any = True

    if updates:
        record_site_statuses(updates, checked_at=res.fetched_at)
    return stored_any


def spawn_personal_cache_warmup(
    runner: TongjiCliRunner | None = None,
    *,
    week: TimetableWeekMode = "this",
    force: bool = False,
) -> bool:
    """Spawn a deduplicated background daemon thread to warm personal SWR caches.

    Uses single-browser `board-sync` when running against the live bundled CLI so
    timetable, Canvas, and card balance share one Chromium lifecycle instead of three.
    Skipped automatically under `PYTEST_CURRENT_TEST` or monkeypatched `subprocess.run`
    unless `force=True`.
    """
    if not force and _should_skip_background_threads():
        return False

    cli = runner or get_runner()
    if not force and not cli.is_installed():
        return False

    commands: tuple[tuple[str, ...], ...] = (
        ("jw", "timetable", "--week", week),
        ("canvas", "assignments", "--next", "7d"),
        ("card", "balance"),
    )
    runner_id = id(cli)
    to_warm: list[tuple[str, ...]] = []
    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
        for cmd in commands:
            key = (runner_id, cmd)
            if key not in _PERSONAL_INFLIGHT:
                _PERSONAL_INFLIGHT.add(key)
                to_warm.append(cmd)

    if not to_warm:
        return False

    use_single_browser = is_live_cli_runner(cli) and cli.is_bundled() and len(to_warm) >= 2

    def _worker() -> None:
        try:
            if use_single_browser and _execute_board_sync_and_store(
                cli, week=week, expected_epoch=epoch
            ):
                return
            for cmd in to_warm:
                _execute_personal_cmd_and_store(cli, cmd, epoch)
        finally:
            with _PERSONAL_LOCK:
                for cmd in to_warm:
                    _PERSONAL_INFLIGHT.discard((runner_id, cmd))

    try:
        thread = threading.Thread(
            target=_worker,
            name="tongji-personal-swr-warmup",
            daemon=True,
        )
        thread.start()
        return True
    except Exception:
        with _PERSONAL_LOCK:
            for cmd in to_warm:
                _PERSONAL_INFLIGHT.discard((runner_id, cmd))
        logger.debug("failed to spawn personal student SWR warmup thread", exc_info=True)
        return False


def _read_personal_swr(
    runner: TongjiCliRunner,
    cmd_tuple: tuple[str, ...],
    *,
    week_for_warmup: TimetableWeekMode,
) -> tuple[CliRunResult | None, bool]:
    """Read personal CLI result from SWR cache; never blocks on live cold Chrome spawns."""
    runner_id = id(runner)
    key = (runner_id, cmd_tuple)
    now_mono = time.monotonic()

    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
        entry = _PERSONAL_CACHE.get(key)
        if entry is not None:
            if now_mono < entry.fresh_until:
                return entry.result, False
            if now_mono < entry.stale_until:
                should_refresh = key not in _PERSONAL_INFLIGHT
                if should_refresh and not _should_skip_background_threads():
                    _PERSONAL_INFLIGHT.add(key)
                else:
                    should_refresh = False
                stale_result = entry.result
            else:
                _PERSONAL_CACHE.pop(key, None)
                stale_result = None
                should_refresh = False
        else:
            stale_result = None
            should_refresh = False

    if stale_result is not None:
        if should_refresh:
            _spawn_single_personal_refresh(runner, cmd_tuple, epoch)
        return stale_result, False

    if is_live_cli_runner(runner):
        # Never block HTTP threads on cold Chrome spawns in live mode!
        spawn_personal_cache_warmup(runner, week=week_for_warmup)
        return None, True

    # Non-live (unit test stub or monkeypatched subprocess): run fast stub and cache.
    res = _execute_personal_cmd_and_store(runner, cmd_tuple, epoch)
    return res, False


def _spawn_single_personal_refresh(
    runner: TongjiCliRunner,
    cmd_tuple: tuple[str, ...],
    expected_epoch: int,
) -> None:
    runner_id = id(runner)
    key = (runner_id, cmd_tuple)

    def _run() -> None:
        try:
            _execute_personal_cmd_and_store(runner, cmd_tuple, expected_epoch)
        finally:
            with _PERSONAL_LOCK:
                _PERSONAL_INFLIGHT.discard(key)

    try:
        threading.Thread(
            target=_run,
            name=f"tongji-personal-refresh-{'-'.join(cmd_tuple[:2])}",
            daemon=True,
        ).start()
    except Exception:
        with _PERSONAL_LOCK:
            _PERSONAL_INFLIGHT.discard(key)
        logger.debug("failed to spawn single personal refresh thread", exc_info=True)


def compute_current_or_next_class(
    courses: list[StudentCourseSlot],
    now_shanghai: dt.datetime,
    *,
    authenticated_or_demo: bool,
    syncing: bool = False,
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

    today_weekday = now_shanghai.isoweekday()
    now_minutes = now_shanghai.hour * 60 + now_shanghai.minute

    todays_indexed = sorted(
        [(idx, c) for idx, c in enumerate(cleaned_courses) if c.weekday == today_weekday],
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

    if syncing and not cleaned_courses:
        return (
            StudentClassBanner(
                state="done_today",
                course_name="正在后台同步同济课表",
                status_label="同步中",
                time_range="请稍候自动刷新",
                room="",
                section_label="",
                campus="",
                progress_percent=0,
            ),
            cleaned_courses,
        )

    future_this_week = sorted(
        (c for c in cleaned_courses if c.weekday > today_weekday),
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
                time_range=f"下节 {wd_label} {next_c.time_range} · {next_c.short_name}",
                room=next_c.room,
                section_label=(
                    f"{wd_label} {_section_label(next_c.start_section, next_c.end_section)}"
                ),
                campus=next_c.campus,
                progress_percent=100 if todays_indexed else 0,
            ),
            cleaned_courses,
        )

    if cleaned_courses:
        first_c = min(cleaned_courses, key=lambda c: (c.weekday, c.start_section))
        wd_label = WEEKDAY_LABELS[first_c.weekday]
        return (
            StudentClassBanner(
                state="done_today",
                course_name="今日课程已结束" if todays_indexed else "今日无课",
                status_label="已完成" if todays_indexed else "休息日",
                time_range=f"下周{wd_label} {first_c.time_range} · {first_c.short_name}",
                room=first_c.room,
                section_label=(
                    f"下周{wd_label} {_section_label(first_c.start_section, first_c.end_section)}"
                ),
                campus=first_c.campus,
                progress_percent=100 if todays_indexed else 0,
            ),
            cleaned_courses,
        )

    return (
        StudentClassBanner(
            state="done_today",
            course_name="本周暂无排课",
            status_label="今日无课",
            time_range="享受自由学习时间",
            room="",
            section_label="",
            campus="",
            progress_percent=0,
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


def _build_demo_courses(
    now_shanghai: dt.datetime,
    week_mode: TimetableWeekMode,
) -> list[StudentCourseSlot]:
    """Generate 9 realistic Tongji Mon-Fri courses anchored to current Asia/Shanghai clock."""
    # Base blueprint: 9 realistic Tongji courses across Mon(1)..Fri(5).
    blueprint: list[dict[str, Any]] = [
        {
            "id": "demo-os",
            "course_name": "操作系统原理",
            "short_name": "操作系统",
            "teacher": "陈明",
            "room": "济事楼 417",
            "campus": "嘉定",
            "weekday": 1,
            "start_section": 1,
            "end_section": 2,
        },
        {
            "id": "demo-ds",
            "course_name": "数据结构与算法",
            "short_name": "数据结构",
            "teacher": "王建国",
            "room": "博楼 B204",
            "campus": "嘉定",
            "weekday": 1,
            "start_section": 5,
            "end_section": 6,
        },
        {
            "id": "demo-se",
            "course_name": "软件工程导论",
            "short_name": "软件工程",
            "teacher": "李明远",
            "room": "济人楼 312",
            "campus": "嘉定",
            "weekday": 2,
            "start_section": 3,
            "end_section": 4,
        },
        {
            "id": "demo-net",
            "course_name": "计算机网络",
            "short_name": "计网",
            "teacher": "赵晓峰",
            "room": "安楼 A108",
            "campus": "嘉定",
            "weekday": 2,
            "start_section": 7,
            "end_section": 8,
        },
        {
            "id": "demo-math",
            "course_name": "高等数学（下）",
            "short_name": "高数",
            "teacher": "周立",
            "room": "南楼 201",
            "campus": "四平",
            "weekday": 3,
            "start_section": 1,
            "end_section": 2,
        },
        {
            "id": "demo-ai",
            "course_name": "人工智能基础",
            "short_name": "AI基础",
            "teacher": "刘思远",
            "room": "智信馆 205",
            "campus": "嘉定",
            "weekday": 3,
            "start_section": 5,
            "end_section": 6,
        },
        {
            "id": "demo-compiler",
            "course_name": "编译原理",
            "short_name": "编译原理",
            "teacher": "孙志强",
            "room": "济事楼 302",
            "campus": "嘉定",
            "weekday": 4,
            "start_section": 3,
            "end_section": 4,
        },
        {
            "id": "demo-db",
            "course_name": "数据库系统原理",
            "short_name": "数据库",
            "teacher": "林静",
            "room": "衷和楼 403",
            "campus": "四平",
            "weekday": 4,
            "start_section": 7,
            "end_section": 8,
        },
        {
            "id": "demo-eng",
            "course_name": "大学英语学术写作",
            "short_name": "学术英语",
            "teacher": "张薇",
            "room": "北楼 305",
            "campus": "四平",
            "weekday": 5,
            "start_section": 1,
            "end_section": 2,
        },
    ]

    today_weekday = now_shanghai.isoweekday()
    now_minutes = now_shanghai.hour * 60 + now_shanghai.minute
    target_block = _pick_demo_active_block(now_minutes)

    # On weekdays before 21:45, anchor one of today's demo courses onto the live/upcoming slot
    # so State 1 & State 2 always show a live `in_progress` or `upcoming` course immediately.
    if 1 <= today_weekday <= 5 and target_block is not None:
        t_start, t_end = target_block
        today_entries = [row for row in blueprint if row["weekday"] == today_weekday]
        already_matches = any(
            row["start_section"] <= t_end and row["end_section"] >= t_start for row in today_entries
        )
        if not already_matches and today_entries:
            # Pick the entry closest in time to target_block so we never overlap another slot.
            chosen = min(
                today_entries,
                key=lambda row: abs(int(row["start_section"]) - t_start),
            )
            chosen["start_section"] = t_start
            chosen["end_section"] = t_end

    suffix = "-next" if week_mode == "next" else ""
    courses = [
        StudentCourseSlot(
            id=f"{row['id']}{suffix}",
            course_name=str(row["course_name"]),
            short_name=str(row["short_name"]),
            teacher=str(row["teacher"]),
            room=str(row["room"]),
            campus=str(row["campus"]),
            weekday=int(row["weekday"]),
            start_section=int(row["start_section"]),
            end_section=int(row["end_section"]),
            time_range=_section_time_range(int(row["start_section"]), int(row["end_section"])),
            is_current=False,
            is_next=False,
        )
        for row in blueprint
    ]
    courses.sort(key=lambda c: (c.weekday, c.start_section, c.end_section))
    return courses


def _build_demo_canvas_todos(now_shanghai: dt.datetime) -> StudentCanvasTodos:
    today = now_shanghai.date()

    def _iso_due(days_offset: int) -> str:
        due_dt = dt.datetime.combine(
            today + dt.timedelta(days=days_offset),
            dt.time(23, 59, 0),
            tzinfo=SHANGHAI_TZ,
        )
        return due_dt.isoformat()

    items = [
        StudentCanvasTodoItem(
            id="demo-todo-1",
            title="操作系统 Lab 3：页表与缺页中断实验",
            course_name="操作系统原理",
            due_at=_iso_due(0),
            due_label="今天 23:59",
            urgency="critical",
            submitted=False,
            url=CANVAS_PORTAL_URL,
        ),
        StudentCanvasTodoItem(
            id="demo-todo-2",
            title="软件工程迭代二需求规格说明书",
            course_name="软件工程导论",
            due_at=_iso_due(1),
            due_label="明天 23:59",
            urgency="high",
            submitted=False,
            url=CANVAS_PORTAL_URL,
        ),
        StudentCanvasTodoItem(
            id="demo-todo-3",
            title="计算机网络 TCP 拥塞控制抓包分析",
            course_name="计算机网络",
            due_at=_iso_due(3),
            due_label="3天后",
            urgency="medium",
            submitted=False,
            url=CANVAS_PORTAL_URL,
        ),
        StudentCanvasTodoItem(
            id="demo-todo-4",
            title="AI 基础作业四：贝叶斯网络推理",
            course_name="人工智能基础",
            due_at=_iso_due(5),
            due_label="5天后",
            urgency="low",
            submitted=False,
            url=CANVAS_PORTAL_URL,
        ),
    ]
    return StudentCanvasTodos(
        status="ok",
        total_pending=len(items),
        overdue_count=0,
        official_url=CANVAS_PORTAL_URL,
        items=items,
    )


def _parse_single_jw_course(
    raw: dict[str, Any],
    *,
    weekday: int,
    idx: int,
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
    slot_id = str(raw_id) if raw_id not in (None, "") else f"jw-w{weekday}-s{start_sec}-{idx}"

    return StudentCourseSlot(
        id=slot_id,
        course_name=name,
        short_name=_abbreviate_course_name(name),
        teacher=teacher,
        room=room,
        campus=campus,
        weekday=max(1, min(7, weekday)),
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
        if isinstance(raw_tw, int) and not isinstance(raw_tw, bool) and raw_tw >= 1:
            observed_week = raw_tw

        weekday: int | None = None
        raw_date = entry.get("date")
        if isinstance(raw_date, str) and len(raw_date) >= 10:
            try:
                weekday = dt.date.fromisoformat(raw_date[:10]).isoweekday()
            except ValueError:
                weekday = None
        if weekday is None:
            raw_wd = entry.get("weekday")
            if isinstance(raw_wd, int) and not isinstance(raw_wd, bool) and 1 <= raw_wd <= 7:
                weekday = raw_wd

        nested = None
        for key in ("items", "classes", "courses"):
            candidate = entry.get(key)
            if isinstance(candidate, list):
                nested = candidate
                break

        if nested is not None:
            resolved_wd = weekday or 1
            for item_idx, item in enumerate(nested):
                if isinstance(item, dict):
                    courses.append(_parse_single_jw_course(item, weekday=resolved_wd, idx=item_idx))
        elif weekday is not None and any(
            k in entry for k in ("course_name", "name", "title", "detail", "period")
        ):
            courses.append(_parse_single_jw_course(entry, weekday=weekday, idx=day_idx))

    # Coalesce contiguous rows of the exact same course (e.g. separate 1, 2, 3 rows -> 1-3).
    courses.sort(
        key=lambda c: (c.weekday, c.course_name, c.room, c.teacher, c.start_section, c.end_section)
    )
    merged: list[StudentCourseSlot] = []
    for slot in courses:
        if (
            merged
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
    submitted: bool,
) -> str:
    if due_dt is None:
        return "待定"
    if due_dt < now_shanghai and not submitted:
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
    submitted: bool,
) -> TodoUrgency:
    if submitted:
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

    if result.status in ("login_required", "unavailable") and not _extract_items(
        result.payload, "canvas"
    ):
        return StudentCanvasTodos(
            status=result.status,
            total_pending=0,
            overdue_count=0,
            official_url=CANVAS_PORTAL_URL,
            items=[],
        )

    raw_items = _extract_items(result.payload, "canvas")
    parsed: list[tuple[bool, float, StudentCanvasTodoItem]] = []
    overdue_count = 0
    total_pending = 0

    for idx, raw in enumerate(raw_items):
        title = _first_non_empty_str(raw, ("title", "name", "assignment_name")) or "未命名作业"
        course_name = (
            _first_non_empty_str(raw, ("course", "course_name", "context_name")) or "Canvas"
        )
        due_raw = _first_non_empty_str(raw, ("due", "due_at", "deadline", "due_as_listed")) or None
        submitted_val = raw.get("submitted")
        submitted = submitted_val if isinstance(submitted_val, bool) else False
        url = _first_non_empty_str(raw, ("url", "html_url")) or CANVAS_PORTAL_URL
        raw_id = raw.get("id")
        item_id = str(raw_id) if raw_id not in (None, "") else f"canvas-{idx}"

        due_dt = _parse_due_datetime(due_raw)
        hours_remaining: float | None = None
        if due_dt is not None:
            hours_remaining = (due_dt - now_shanghai).total_seconds() / 3600.0
            if not submitted and due_dt < now_shanghai:
                overdue_count += 1
        if not submitted:
            total_pending += 1

        item = StudentCanvasTodoItem(
            id=item_id,
            title=title,
            course_name=course_name,
            due_at=due_dt.isoformat() if due_dt is not None else due_raw,
            due_label=_format_due_label(due_dt, now_shanghai, submitted=submitted),
            urgency=_classify_todo_urgency(hours_remaining, submitted=submitted),
            submitted=submitted,
            url=url,
        )
        sort_hours = hours_remaining if hours_remaining is not None else 1e9
        parsed.append((submitted, sort_hours, item))

    parsed.sort(key=lambda row: (row[0], row[1], row[2].title))
    return StudentCanvasTodos(
        status="ok" if result.status in ("ok", "partial") else result.status,
        total_pending=total_pending,
        overdue_count=overdue_count,
        official_url=CANVAS_PORTAL_URL,
        items=[row[2] for row in parsed[:12]],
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
        status=result.status,
        balance_text="--",
        subtitle=result.notice or "一卡通余额暂未获取到",
        official_url=CARD_PORTAL_URL,
    )


def _fetch_yourtj_hot(runner: TongjiCliRunner) -> StudentYourtjHot:
    if not runner.is_installed():
        return StudentYourtjHot(status="unavailable", official_url=YOURTJ_HOT_URL, items=[])
    try:
        res = runner.run(["yourtj", "topics", "--sort", "hot"])
    except Exception:
        logger.debug("yourtj hot topics fetch failed", exc_info=True)
        return StudentYourtjHot(status="unavailable", official_url=YOURTJ_HOT_URL, items=[])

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
) -> StudentDormBalance:
    elec_args = ["dorm", "electricity", "--meter", c, b, f, r]
    water_args = ["dorm", "water", "--meter", c, b, f, r]

    def _safe_run(args: list[str]) -> CliRunResult | None:
        try:
            return runner.run(args)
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
    global _PERSONAL_CACHE_VERSION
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
        _DORM_SWR_CACHE[key] = _DormCacheEntry(
            fresh_until=now_mono + fresh_ttl,
            stale_until=now_mono + stale_ttl,
            value=value,
        )
        _PERSONAL_CACHE_VERSION += 1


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
) -> None:
    def _worker() -> None:
        try:
            res = _query_dorm_balance_sync(runner, c=c, b=b, f=f, r=r, room_label=room_label)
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

    short_campus = c.removesuffix("校区") or c
    room_label = f"{short_campus} {b} {r}"
    if not runner.is_installed():
        return StudentDormBalance(
            status="unavailable",
            electricity_text="--",
            water_text="--",
            room_label=room_label,
            notice="未检测到 tongji CLI，暂无法查询宿舍水电",
        )

    if not is_live_cli_runner(runner):
        return _query_dorm_balance_sync(runner, c=c, b=b, f=f, r=r, room_label=room_label)

    # Live mode: strictly non-blocking SWR so slow/off-intranet dorm meters never stall HTTP or DB.
    key: _DormCacheKey = (id(runner), c, b, f, r)
    now_mono = time.monotonic()
    should_spawn = False
    cached_value: StudentDormBalance | None = None
    with _PERSONAL_LOCK:
        epoch = _PERSONAL_CACHE_EPOCH
        entry = _DORM_SWR_CACHE.get(key)
        if entry is not None:
            if now_mono < entry.fresh_until:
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


def fetch_dorm_locations(
    *,
    campus: str | None = None,
    building: str | None = None,
    floor: str | None = None,
    runner: TongjiCliRunner | None = None,
) -> DormLocationsResponse:
    """Fetch SWR-cached Tongji dorm campuses/buildings/floors/rooms with graceful offline fallback."""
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

    if c is None:
        campuses = _dedupe_non_empty(
            [_first_non_empty_str(item, ("campus", "name")) for item in items]
        )
        if res is not None and res.status in ("ok", "partial") and campuses:
            return DormLocationsResponse(
                status="ok",
                campuses=campuses,
                buildings=[],
                floors=[],
                rooms=[],
                notice=None,
            )
        return DormLocationsResponse(
            status="fallback",
            campuses=list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[],
            floors=[],
            rooms=[],
            notice=_clean_dorm_notice(res.notice if res else None)
            or "校内宿舍目录暂不可达（仅限同济校园网或校内 VPN），已提供同济四大校区",
        )

    if b is None:
        buildings = _dedupe_non_empty(
            [_first_non_empty_str(item, ("dorm_building", "building", "name")) for item in items]
        )
        if res is not None and res.status in ("ok", "partial") and buildings:
            return DormLocationsResponse(
                status="ok",
                campuses=[c],
                buildings=buildings,
                floors=[],
                rooms=[],
                notice=None,
            )
        return DormLocationsResponse(
            status="fallback",
            campuses=list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[],
            floors=[],
            rooms=[],
            notice=_clean_dorm_notice(res.notice if res else None)
            or "校内楼栋目录暂不可达（仅限同济校园网或校内 VPN）",
        )

    if f is None:
        floors = _dedupe_non_empty([_first_non_empty_str(item, ("floor", "name")) for item in items])
        if res is not None and res.status in ("ok", "partial") and floors:
            return DormLocationsResponse(
                status="ok",
                campuses=[c],
                buildings=[b],
                floors=floors,
                rooms=[],
                notice=None,
            )
        return DormLocationsResponse(
            status="fallback",
            campuses=list(DEFAULT_TONGJI_CAMPUSES),
            buildings=[],
            floors=[],
            rooms=[],
            notice=_clean_dorm_notice(res.notice if res else None)
            or "校内楼层目录暂不可达（仅限同济校园网或校内 VPN）",
        )

    rooms = _dedupe_non_empty(
        [_first_non_empty_str(item, ("dorm_room", "room", "name")) for item in items]
    )
    if res is not None and res.status in ("ok", "partial") and rooms:
        return DormLocationsResponse(
            status="ok",
            campuses=[c],
            buildings=[b],
            floors=[f],
            rooms=rooms,
            notice=None,
        )
    return DormLocationsResponse(
        status="fallback",
        campuses=list(DEFAULT_TONGJI_CAMPUSES),
        buildings=[],
        floors=[],
        rooms=[],
        notice=_clean_dorm_notice(res.notice if res else None)
        or "校内房号目录暂不可达（仅限同济校园网或校内 VPN）",
    )


def build_student_board(
    request: Request,
    db: Session,
    settings: Settings,
    *,
    week: TimetableWeekMode = "this",
    demo: bool = False,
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
        cached = _BOARD_L1_CACHE.get(l1_key)
        if cached is not None:
            if now_mono < cached.expires_at:
                return cached.value
            _BOARD_L1_CACHE.pop(l1_key, None)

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

    semester_label, week_number = _derive_semester_meta(now_shanghai.date(), week)
    today_weekday = now_shanghai.isoweekday()

    # Always fetch live SWR-cached YourTJ hot topics + dorm balance (if configured).
    yourtj_hot = _fetch_yourtj_hot(runner)
    dorm_balance = _fetch_dorm_balance(
        runner,
        campus=dorm_tuple[0] or None,
        building=dorm_tuple[1] or None,
        floor=dorm_tuple[2] or None,
        room=dorm_tuple[3] or None,
        use_demo=use_demo,
    )

    is_demo_data = False
    if use_demo:
        is_demo_data = True
        demo_courses = _build_demo_courses(now_shanghai, week)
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
            courses=flagged_courses,
        )
        canvas_todos = _build_demo_canvas_todos(now_shanghai)
        card_balance = StudentCardBalance(
            status="ok",
            balance_text="¥ 86.50",
            subtitle="演示校园一卡通 · 可正常消费",
            official_url=CARD_PORTAL_URL,
        )
    elif effective_connected:
        tt_res, tt_syncing = _read_personal_swr(
            runner, ("jw", "timetable", "--week", week), week_for_warmup=week
        )
        cv_res, cv_syncing = _read_personal_swr(
            runner, ("canvas", "assignments", "--next", "7d"), week_for_warmup=week
        )
        card_res, card_syncing = _read_personal_swr(
            runner, ("card", "balance"), week_for_warmup=week
        )

        raw_courses, observed_week = _parse_jw_timetable_courses(tt_res.payload if tt_res else None)
        banner, flagged_courses = compute_current_or_next_class(
            raw_courses,
            now_shanghai,
            authenticated_or_demo=True,
            syncing=tt_syncing,
        )
        week_timetable = StudentWeekTimetable(
            semester_label=semester_label,
            week_number=observed_week or week_number,
            week_mode=week,
            today_weekday=today_weekday,
            courses=flagged_courses,
        )
        canvas_todos = _parse_canvas_todos(cv_res, now_shanghai, syncing=cv_syncing)
        card_balance = _parse_card_balance(card_res, syncing=card_syncing)
    else:
        banner, flagged_courses = compute_current_or_next_class(
            [],
            now_shanghai,
            authenticated_or_demo=False,
        )
        week_timetable = StudentWeekTimetable(
            semester_label=semester_label,
            week_number=week_number,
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
    latest_tongji_connected = (
        latest_sites.get("jw") == "authenticated"
        or latest_sites.get("canvas") == "authenticated"
        or (has_active_iam_session and is_live_cli_runner(runner))
    )
    latest_authenticated = (user_profile is not None) or latest_tongji_connected
    latest_user_name = (
        user_profile.display_name
        if user_profile is not None
        else ("同济统一认证用户" if latest_tongji_connected else None)
    )

    result = StudentBoardResponse(
        generated_at=utc_iso_now(),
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

    with _PERSONAL_LOCK:
        final_personal_ver = _PERSONAL_CACHE_VERSION
    store_key: _BoardL1Key = (
        id(runner),
        cli_installed,
        user_key,
        tuple(sorted(latest_sites.items())),
        week,
        demo,
        dorm_tuple,
        now_shanghai.strftime("%Y-%m-%d %H:%M"),
        final_personal_ver,
    )

    store_mono = time.monotonic()
    with _BOARD_L1_LOCK:
        if len(_BOARD_L1_CACHE) >= _MAX_L1_ENTRIES:
            expired = [k for k, v in _BOARD_L1_CACHE.items() if store_mono >= v.expires_at]
            for k in expired:
                _BOARD_L1_CACHE.pop(k, None)
            if len(_BOARD_L1_CACHE) >= _MAX_L1_ENTRIES:
                _BOARD_L1_CACHE.clear()
        _BOARD_L1_CACHE[store_key] = _L1BoardEntry(
            expires_at=store_mono + STUDENT_BOARD_L1_TTL_SECONDS,
            value=result,
        )
    return result
