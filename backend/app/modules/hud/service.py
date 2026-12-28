"""DES-13 Tongji HUD snapshot and statistics aggregation service.

Design invariants:
- Never raises HTTP 401 when unauthenticated (optional cookie session resolution).
- Never blocks on browser-backed tongji-cli invocations: only reads cached site
  statuses and fast browserless `calendar week` with tight timeout and local fallback.
- Strictly enforces BR-09: entries with non-empty `pending_fields` never leak either
  old published values (A) or unreviewed pending values (B) in alerts, rings, or pulse.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.auth.router import UserProfile
from app.modules.campus_adapter.runner import (
    CORE_SITE_KEYS,
    TongjiCliRunner,
    get_runner,
    read_cached_site_statuses,
)
from app.modules.campus_adapter.schemas import OFFICIAL_PORTAL_URLS, utc_iso_now
from app.modules.hud.schemas import (
    HOST_LABEL,
    HudAlertItem,
    HudAlertSeverity,
    HudDailyBar,
    HudEvalComparison,
    HudEvalMode,
    HudEvalModeMetric,
    HudEvalSource,
    HudHeatmapCell,
    HudHeatmapSummary,
    HudHourActivity,
    HudKpiCard,
    HudLevel,
    HudPulseCategory,
    HudPulseItem,
    HudRecentSession,
    HudSemesterWeek,
    HudSnapshotResponse,
    HudSourceShareItem,
    HudStatisticsResponse,
    HudStatsRange,
    HudTongjiIamSummary,
    HudTongjiSites,
    HudVitalRing,
)
from app.modules.ops.service import DEFAULT_DATASET_VERSION, compare_eval_runs
from app.persistence.db_version import EngineWriteTracker, resolve_session_engine
from app.persistence.models import (
    AppSession,
    CampusEvent,
    EntryVersion,
    EvalCase,
    EvalRun,
    EventSubscription,
    KnowledgeEntry,
    QaAnswer,
    QaConversation,
    QaTurn,
    SubscriptionNotification,
    User,
    UserRole,
    utcnow,
)

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
CALENDAR_SUBCALL_TIMEOUT_SECONDS: float = 1.2
CALENDAR_SUCCESS_CACHE_TTL_SECONDS: float = 300.0
CALENDAR_FALLBACK_CACHE_TTL_SECONDS: float = 60.0
HUD_L1_CACHE_TTL_SECONDS: float = 3.0
HUD_SESSION_CACHE_TTL_SECONDS: float = 2.0
_MAX_HUD_L1_CACHE_ENTRIES: int = 128
_MAX_HUD_SESSION_CACHE_ENTRIES: int = 256
SEMESTER_TOTAL_WEEKS: int = 18

_WEEKDAY_ZH: dict[int, str] = {
    1: "一",
    2: "二",
    3: "三",
    4: "四",
    5: "五",
    6: "六",
    7: "日",
}

_FIELD_LABELS_ZH: dict[str, str] = {
    "location": "地点",
    "time": "时间",
    "registration": "报名方式",
    "speaker": "主讲人",
    "fee": "费用",
    "deadline": "截止时间",
}

_SITE_STATE_ZH: dict[str, str] = {
    "authenticated": "已认证",
    "ok": "已就绪",
    "partial": "部分可用",
    "login_required": "需重新认证",
    "unverified": "待核验",
    "unavailable": "暂不可达",
}

_SCENE_LABELS_ZH: dict[str, str] = {
    "lecture": "学术讲座",
    "competition": "学科竞赛",
    "venue": "校园场馆",
    "daily": "校园生活",
    "guide": "办事指南",
    "notice": "校内公告",
}


@dataclass(slots=True)
class _CalendarCacheEntry:
    runner_id: int
    today_iso: str
    expires_at: float
    semester_week: HudSemesterWeek
    week_start: dt.date | None


_HudDbVersionToken = tuple[int, int] | tuple[str, int]
# Keyed by (id(db.get_bind()), sqlite_data_version_or_scoped_gen, user_sig_or_anon,
#           site_status_checked_at, range_param, app_authenticated)
_HudL1CacheKey = tuple[int, _HudDbVersionToken, str, str, str, bool]
_HudSessionCacheKey = tuple[int, uuid.UUID]


@dataclass(slots=True)
class _HudL1CacheEntry:
    expires_at: float
    value: HudSnapshotResponse | HudStatisticsResponse


@dataclass(slots=True)
class _HudSessionCacheEntry:
    cache_expires_at: float
    last_write_gen: int
    verified_conn_ids: set[int]
    auth_stamp: tuple[Any, ...] | None
    session_expires_at_utc: dt.datetime | None
    profile: UserProfile | None


@dataclass(slots=True)
class _HudSnapshotStampState:
    last_write_gen: int
    verified_conn_ids: set[int]
    stamp: tuple[Any, ...]
    snapshot_gen: int


_HUD_SNAPSHOT_STAMP_SQL = """
SELECT
    (SELECT count(*) FROM knowledge_entries),
    (
        SELECT count(*) FROM knowledge_entries
        WHERE publish_status = 'published' AND visibility = 'public'
    ),
    coalesce((SELECT max(id) FROM knowledge_entries), ''),
    coalesce((SELECT max(current_version_id) FROM knowledge_entries), ''),
    coalesce((SELECT max(valid_until) FROM knowledge_entries), ''),
    coalesce(
        (
            SELECT group_concat(
                publish_status || ':' || visibility || ':' || coalesce(pending_fields, ''),
                '|'
            )
            FROM knowledge_entries
        ),
        ''
    ),
    (SELECT count(*) FROM entry_versions),
    (
        SELECT count(*) FROM entry_versions
        WHERE review_status = 'approved' AND index_status = 'indexed'
    ),
    coalesce((SELECT max(id) FROM entry_versions), ''),
    coalesce((SELECT max(source_published_at) FROM entry_versions), ''),
    coalesce(
        (SELECT sum(length(title) + length(coalesce(structured_fields, ''))) FROM entry_versions),
        0
    ),
    (SELECT count(*) FROM campus_events),
    coalesce((SELECT max(id) FROM campus_events), ''),
    coalesce((SELECT max(valid_until) FROM campus_events), ''),
    coalesce((SELECT sum(length(title) + length(location_text)) FROM campus_events), 0),
    (SELECT count(*) FROM event_subscriptions),
    (SELECT count(*) FROM event_subscriptions WHERE status = 'active'),
    coalesce((SELECT max(created_at) FROM event_subscriptions), ''),
    (SELECT count(*) FROM subscription_notifications),
    coalesce((SELECT max(id) FROM subscription_notifications), ''),
    coalesce((SELECT max(sent_at) FROM subscription_notifications), ''),
    (SELECT count(*) FROM qa_conversations),
    (SELECT count(*) FROM qa_conversations WHERE deleted_at IS NULL),
    coalesce((SELECT max(created_at) FROM qa_conversations), ''),
    coalesce((SELECT max(deleted_at) FROM qa_conversations), ''),
    (SELECT count(*) FROM qa_turns),
    coalesce((SELECT max(id) FROM qa_turns), ''),
    coalesce((SELECT max(received_at) FROM qa_turns), ''),
    coalesce((SELECT max(completed_at) FROM qa_turns), ''),
    (SELECT count(*) FROM qa_answers),
    coalesce((SELECT max(id) FROM qa_answers), ''),
    coalesce((SELECT sum(length(result_type)) FROM qa_answers), 0)
"""

_HUD_SESSION_AUTH_STAMP_SQL = """
SELECT
    s.user_id,
    coalesce(s.revoked_at, ''),
    coalesce(s.expires_at, ''),
    coalesce(u.display_name, ''),
    coalesce(u.status, ''),
    coalesce(
        (
            SELECT group_concat(role_code, ',')
            FROM (
                SELECT role_code
                FROM user_roles
                WHERE user_id = s.user_id
                ORDER BY role_code
            )
        ),
        ''
    )
FROM app_sessions s
LEFT JOIN users u ON u.id = s.user_id
WHERE s.id = ?
"""


_CALENDAR_CACHE_LOCK = threading.Lock()
_CALENDAR_CACHE: _CalendarCacheEntry | None = None

_HUD_L1_CACHE_LOCK = threading.RLock()
_HUD_L1_CACHE: dict[_HudL1CacheKey, _HudL1CacheEntry] = {}
_HUD_SESSION_CACHE: dict[_HudSessionCacheKey, _HudSessionCacheEntry] = {}
_HUD_SNAPSHOT_STAMP_STATE: dict[int, _HudSnapshotStampState] = {}
_HUD_ENGINE_TRACKER = EngineWriteTracker("hud")


def reset_hud_caches() -> None:
    """Clear HUD in-memory calendar, session, stamp, and L1 response micro-caches."""
    global _CALENDAR_CACHE
    with _CALENDAR_CACHE_LOCK:
        _CALENDAR_CACHE = None
    with _HUD_L1_CACHE_LOCK:
        _HUD_L1_CACHE.clear()
        _HUD_SESSION_CACHE.clear()
        _HUD_SNAPSHOT_STAMP_STATE.clear()


def _evict_hud_engine_state(bind_id: int) -> None:
    with _HUD_L1_CACHE_LOCK:
        _HUD_SNAPSHOT_STAMP_STATE.pop(bind_id, None)
        for key in [k for k in _HUD_L1_CACHE if k[0] == bind_id]:
            _HUD_L1_CACHE.pop(key, None)
        for s_key in [sk for sk in _HUD_SESSION_CACHE if sk[0] == bind_id]:
            _HUD_SESSION_CACHE.pop(s_key, None)


def _read_hud_raw_db_state(db: Session) -> tuple[int, int, int, Any | None] | None:
    """Return `(bind_id, sqlite_dv, write_gen, raw_sqlite_conn)` or `None` if session is dirty."""
    if db.new or db.dirty or db.deleted:
        return None
    engine = resolve_session_engine(db)
    bind_id = _HUD_ENGINE_TRACKER.ensure_watched(engine, on_evict=_evict_hud_engine_state)
    if engine.dialect.name != "sqlite":
        return bind_id, 0, _HUD_ENGINE_TRACKER.write_gen(bind_id), None

    state = _HUD_ENGINE_TRACKER.read_sqlite_state(db, on_evict=_evict_hud_engine_state)
    if state is None or state.has_uncommitted:
        return None
    return state.bind_id, state.data_version, state.write_gen, state.raw_conn


def _query_hud_snapshot_stamp(raw_conn: Any) -> tuple[Any, ...]:
    """Read a <0.05ms SQLite stamp covering only tables read by `build_hud_snapshot`."""
    cur = raw_conn.execute(_HUD_SNAPSHOT_STAMP_SQL)
    try:
        row = cur.fetchone()
    finally:
        cur.close()
    return tuple(row) if row is not None else ()


def _query_sqlite_session_auth_stamp(raw_conn: Any, session_uuid: uuid.UUID) -> tuple[Any, ...]:
    """Read an O(1) PK-indexed SQLite stamp for one AppSession + User + UserRole."""
    cur = raw_conn.execute(_HUD_SESSION_AUTH_STAMP_SQL, (session_uuid.hex,))
    try:
        row = cur.fetchone()
    finally:
        cur.close()
    return tuple(row) if row is not None else ("missing",)


def _read_hud_db_version(
    db: Session,
    *,
    scope: Literal["full", "snapshot"] = "full",
) -> tuple[int, _HudDbVersionToken] | None:
    """Return `(bind_id, db_version_token)` or `None` when session has dirty/uncommitted writes.

    When `scope="snapshot"` on SQLite, changes to `PRAGMA data_version` or engine write
    generation are checked against a <0.05ms snapshot-relevant table stamp so unrelated
    bulk writes (e.g. `eval_runs` / `eval_run_results`) do not thrash the snapshot L1 cache.
    """
    raw_state = _read_hud_raw_db_state(db)
    if raw_state is None:
        return None
    bind_id, dv, write_gen, raw_conn = raw_state

    if raw_conn is None:
        return bind_id, ("pg", write_gen)

    if scope != "snapshot":
        return bind_id, (dv, write_gen)

    conn_id = id(raw_conn)
    with _HUD_L1_CACHE_LOCK:
        state = _HUD_SNAPSHOT_STAMP_STATE.get(bind_id)
        if (
            state is not None
            and state.last_write_gen == write_gen
            and conn_id in state.verified_conn_ids
        ):
            return bind_id, ("snap", state.snapshot_gen)

    new_stamp = _query_hud_snapshot_stamp(raw_conn)
    with _HUD_L1_CACHE_LOCK:
        current_write_gen = _HUD_ENGINE_TRACKER.write_gen(bind_id)
        if write_gen < current_write_gen:
            return None
        state = _HUD_SNAPSHOT_STAMP_STATE.get(bind_id)
        if state is None:
            _HUD_SNAPSHOT_STAMP_STATE[bind_id] = _HudSnapshotStampState(
                last_write_gen=write_gen,
                verified_conn_ids={conn_id},
                stamp=new_stamp,
                snapshot_gen=1,
            )
            return bind_id, ("snap", 1)

        if new_stamp == state.stamp:
            if write_gen > state.last_write_gen:
                state.last_write_gen = write_gen
                state.verified_conn_ids = {conn_id}
            else:
                state.verified_conn_ids.add(conn_id)
            return bind_id, ("snap", state.snapshot_gen)

        state.snapshot_gen += 1
        state.stamp = new_stamp
        state.last_write_gen = write_gen
        state.verified_conn_ids = {conn_id}
        return bind_id, ("snap", state.snapshot_gen)


def _site_status_cache_token(cli: TongjiCliRunner, today: dt.date) -> str:
    cli_installed = cli.is_installed()
    cached_sites, checked_at, is_fresh = read_cached_site_statuses(cli_installed)
    checked_token = checked_at if is_fresh else "unprobed"
    sites_sig = ",".join(f"{k}={v}" for k, v in sorted(cached_sites.items()))
    return f"{id(cli)}|{int(cli_installed)}|{checked_token}|{sites_sig}|{today.isoformat()}"


def _read_hud_l1_cache(key: _HudL1CacheKey) -> HudSnapshotResponse | HudStatisticsResponse | None:
    now_mono = time.monotonic()
    with _HUD_L1_CACHE_LOCK:
        entry = _HUD_L1_CACHE.get(key)
        if entry is None:
            return None
        if now_mono >= entry.expires_at:
            _HUD_L1_CACHE.pop(key, None)
            return None
        return entry.value


def _write_hud_l1_cache(
    key: _HudL1CacheKey,
    value: HudSnapshotResponse | HudStatisticsResponse,
    *,
    earliest_expiry_at: dt.datetime | None,
    now_utc: dt.datetime,
) -> None:
    ttl = HUD_L1_CACHE_TTL_SECONDS
    if earliest_expiry_at is not None:
        remaining = (_as_utc(earliest_expiry_at) - now_utc).total_seconds()
        if remaining <= 0.0:
            return
        ttl = min(ttl, remaining)
    now_mono = time.monotonic()
    expires_at = now_mono + ttl
    with _HUD_L1_CACHE_LOCK:
        if len(_HUD_L1_CACHE) >= _MAX_HUD_L1_CACHE_ENTRIES:
            expired_keys = [k for k, v in _HUD_L1_CACHE.items() if now_mono >= v.expires_at]
            for k in expired_keys:
                _HUD_L1_CACHE.pop(k, None)
            if len(_HUD_L1_CACHE) >= _MAX_HUD_L1_CACHE_ENTRIES:
                _HUD_L1_CACHE.clear()
        _HUD_L1_CACHE[key] = _HudL1CacheEntry(expires_at=expires_at, value=value)


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def _iso_utc(value: dt.datetime) -> str:
    return _as_utc(value).isoformat().replace("+00:00", "Z")


def _shanghai_today() -> dt.date:
    return dt.datetime.now(SHANGHAI_TZ).date()


def _site_state_label(raw_state: str) -> str:
    return _SITE_STATE_ZH.get(raw_state, "待核验")


def _is_site_ready(raw_state: str) -> bool:
    return raw_state in ("authenticated", "ok")


def _clone_user_profile(profile: UserProfile) -> UserProfile:
    return UserProfile(
        user_id=profile.user_id,
        display_name=profile.display_name,
        roles=list(profile.roles),
    )


def resolve_optional_user(
    request: Request,
    db: Session,
    settings: Settings,
) -> UserProfile | None:
    """Resolve signed-in UserProfile from campus_session cookie without raising 401."""
    raw_session_id = request.cookies.get(settings.session_cookie_name)
    if not raw_session_id:
        return None
    try:
        session_uuid = uuid.UUID(raw_session_id)
    except ValueError:
        return None

    raw_state = _read_hud_raw_db_state(db)
    verified_auth_stamp: tuple[Any, ...] | None = None
    if raw_state is not None:
        bind_id, _dv, write_gen, raw_conn = raw_state
        conn_id = id(raw_conn) if raw_conn is not None else 0
        cache_key: _HudSessionCacheKey = (bind_id, session_uuid)
        now_mono = time.monotonic()

        with _HUD_L1_CACHE_LOCK:
            cached_entry = _HUD_SESSION_CACHE.get(cache_key)
            if cached_entry is not None and now_mono >= cached_entry.cache_expires_at:
                _HUD_SESSION_CACHE.pop(cache_key, None)
                cached_entry = None
            elif (
                cached_entry is not None
                and cached_entry.last_write_gen == write_gen
                and (raw_conn is None or conn_id in cached_entry.verified_conn_ids)
            ):
                if cached_entry.profile is None:
                    return None
                if (
                    cached_entry.session_expires_at_utc is not None
                    and cached_entry.session_expires_at_utc > utcnow()
                ):
                    return _clone_user_profile(cached_entry.profile)
                _HUD_SESSION_CACHE.pop(cache_key, None)
                return None

        if (
            cached_entry is not None
            and raw_conn is not None
            and cached_entry.auth_stamp is not None
        ):
            verified_auth_stamp = _query_sqlite_session_auth_stamp(raw_conn, session_uuid)
            if verified_auth_stamp == cached_entry.auth_stamp:
                with _HUD_L1_CACHE_LOCK:
                    current_write_gen = _HUD_ENGINE_TRACKER.write_gen(bind_id)
                    if write_gen >= current_write_gen:
                        if write_gen > cached_entry.last_write_gen:
                            cached_entry.last_write_gen = write_gen
                            cached_entry.verified_conn_ids = {conn_id}
                        else:
                            cached_entry.verified_conn_ids.add(conn_id)
                if cached_entry.profile is None:
                    return None
                if (
                    cached_entry.session_expires_at_utc is not None
                    and cached_entry.session_expires_at_utc > utcnow()
                ):
                    return _clone_user_profile(cached_entry.profile)
                with _HUD_L1_CACHE_LOCK:
                    _HUD_SESSION_CACHE.pop(cache_key, None)
                return None

    now_utc = utcnow()
    session_expires_at_utc: dt.datetime | None = None
    resolved_profile: UserProfile | None = None

    refresh_from_db = raw_state is not None
    app_session = db.get(AppSession, session_uuid, populate_existing=refresh_from_db)
    if (
        app_session is not None
        and app_session.revoked_at is None
        and _as_utc(app_session.expires_at) > now_utc
    ):
        session_expires_at_utc = _as_utc(app_session.expires_at)
        user = db.get(User, app_session.user_id, populate_existing=refresh_from_db)
        if user is not None and user.status == "active":
            role_rows = db.scalars(
                select(UserRole.role_code).where(UserRole.user_id == user.id)
            ).all()
            resolved_profile = UserProfile(
                user_id=user.id,
                display_name=user.display_name,
                roles=sorted(role_rows),
            )

    if raw_state is not None:
        bind_id, _dv, write_gen, raw_conn = raw_state
        conn_id = id(raw_conn) if raw_conn is not None else 0
        if raw_conn is not None and verified_auth_stamp is None:
            verified_auth_stamp = _query_sqlite_session_auth_stamp(raw_conn, session_uuid)
        store_mono = time.monotonic()
        with _HUD_L1_CACHE_LOCK:
            if write_gen >= _HUD_ENGINE_TRACKER.write_gen(bind_id):
                if len(_HUD_SESSION_CACHE) >= _MAX_HUD_SESSION_CACHE_ENTRIES:
                    expired_session_keys = [
                        k for k, v in _HUD_SESSION_CACHE.items() if store_mono >= v.cache_expires_at
                    ]
                    for k in expired_session_keys:
                        _HUD_SESSION_CACHE.pop(k, None)
                    if len(_HUD_SESSION_CACHE) >= _MAX_HUD_SESSION_CACHE_ENTRIES:
                        _HUD_SESSION_CACHE.clear()
                _HUD_SESSION_CACHE[(bind_id, session_uuid)] = _HudSessionCacheEntry(
                    cache_expires_at=store_mono + HUD_SESSION_CACHE_TTL_SECONDS,
                    last_write_gen=write_gen,
                    verified_conn_ids={conn_id} if raw_conn is not None else set(),
                    auth_stamp=verified_auth_stamp,
                    session_expires_at_utc=session_expires_at_utc,
                    profile=_clone_user_profile(resolved_profile)
                    if resolved_profile is not None
                    else None,
                )

    return resolved_profile


def _first_monday_on_or_after(year: int, month: int, day: int) -> dt.date:
    anchor = dt.date(year, month, day)
    offset = (7 - anchor.weekday()) % 7
    return anchor + dt.timedelta(days=offset)


def _derive_fallback_semester_week(today: dt.date) -> tuple[HudSemesterWeek, dt.date]:
    """Deterministically estimate Tongji semester label and week when offline."""
    if today.month >= 9:
        semester = f"{today.year}-{today.year + 1}学年第一学期"
        term_start = _first_monday_on_or_after(today.year, 9, 1)
    elif today.month == 1 or (today.month == 2 and today.day < 20):
        semester = f"{today.year - 1}-{today.year}学年第一学期"
        term_start = _first_monday_on_or_after(today.year - 1, 9, 1)
    else:
        semester = f"{today.year - 1}-{today.year}学年第二学期"
        term_start = _first_monday_on_or_after(today.year, 2, 23)

    delta_days = (today - term_start).days
    raw_week = (delta_days // 7) + 1
    clamped_week = max(1, min(SEMESTER_TOTAL_WEEKS, raw_week))
    week_start = term_start + dt.timedelta(weeks=clamped_week - 1)
    return (
        HudSemesterWeek(
            semester=semester,
            week=clamped_week,
            label=f"第 {clamped_week} 周",
            date=today.isoformat(),
        ),
        week_start,
    )


def _parse_calendar_week_payload(
    payload: dict[str, Any] | None,
    today: dt.date,
) -> tuple[HudSemesterWeek, dt.date | None] | None:
    if not payload:
        return None

    candidate: dict[str, Any] | None = None
    cal_block = payload.get("calendar")
    if isinstance(cal_block, dict):
        items = cal_block.get("items")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            candidate = items[0]
    if candidate is None and isinstance(payload.get("week"), dict):
        candidate = payload["week"]
    if candidate is None and ("semester" in payload or "week" in payload):
        candidate = payload

    if candidate is None:
        return None

    raw_semester = candidate.get("semester")
    raw_week = candidate.get("week")
    raw_week_start = candidate.get("week_start")

    semester_text = (
        raw_semester.strip() if isinstance(raw_semester, str) and raw_semester.strip() else None
    )
    week_int: int | None = None
    if isinstance(raw_week, int) and not isinstance(raw_week, bool) and raw_week >= 1:
        week_int = raw_week

    week_start: dt.date | None = None
    if isinstance(raw_week_start, str):
        try:
            week_start = dt.date.fromisoformat(raw_week_start)
        except ValueError:
            week_start = None

    if semester_text is None and week_int is None:
        return None

    fallback_sw, fallback_start = _derive_fallback_semester_week(today)
    resolved_semester = semester_text or fallback_sw.semester
    resolved_label = f"第 {week_int} 周" if week_int is not None else "非教学周 / 假期"
    return (
        HudSemesterWeek(
            semester=resolved_semester,
            week=week_int,
            label=resolved_label,
            date=today.isoformat(),
        ),
        week_start or fallback_start,
    )


def _resolve_semester_week(
    runner: TongjiCliRunner,
    today: dt.date,
) -> tuple[HudSemesterWeek, dt.date | None]:
    """Fetch fast browserless `calendar week` with tight timeout and local TTL fallback."""
    global _CALENDAR_CACHE
    today_iso = today.isoformat()
    runner_id = id(runner)
    now_mono = time.monotonic()

    with _CALENDAR_CACHE_LOCK:
        if (
            _CALENDAR_CACHE is not None
            and _CALENDAR_CACHE.runner_id == runner_id
            and _CALENDAR_CACHE.today_iso == today_iso
            and now_mono < _CALENDAR_CACHE.expires_at
        ):
            return _CALENDAR_CACHE.semester_week, _CALENDAR_CACHE.week_start

    parsed: tuple[HudSemesterWeek, dt.date | None] | None = None
    if runner.is_installed():
        try:
            result = runner.run(
                ["calendar", "week"],
                timeout=CALENDAR_SUBCALL_TIMEOUT_SECONDS,
                cache_ttl_seconds=CALENDAR_SUCCESS_CACHE_TTL_SECONDS,
                use_cache=True,
            )
            if result.status in ("ok", "partial"):
                parsed = _parse_calendar_week_payload(result.payload, today)
        except Exception:
            parsed = None

    if parsed is not None:
        semester_week, week_start = parsed
        ttl = CALENDAR_SUCCESS_CACHE_TTL_SECONDS
    else:
        semester_week, week_start = _derive_fallback_semester_week(today)
        ttl = CALENDAR_FALLBACK_CACHE_TTL_SECONDS

    with _CALENDAR_CACHE_LOCK:
        _CALENDAR_CACHE = _CalendarCacheEntry(
            runner_id=runner_id,
            today_iso=today_iso,
            expires_at=time.monotonic() + ttl,
            semester_week=semester_week,
            week_start=week_start,
        )

    return semester_week, week_start


def _build_tongji_iam_summary(runner: TongjiCliRunner) -> HudTongjiIamSummary:
    cli_installed = runner.is_installed()
    cached_sites, checked_at, _fresh = read_cached_site_statuses(cli_installed)
    default_state = "unverified" if cli_installed else "unavailable"
    sites = HudTongjiSites(
        jw=cached_sites.get("jw", default_state),
        canvas=cached_sites.get("canvas", default_state),
        space=cached_sites.get("space", default_state),
        card=cached_sites.get("card", default_state),
    )

    site_values = [sites.jw, sites.canvas, sites.space, sites.card]
    ready_count = sum(1 for st in site_values if _is_site_ready(st))
    if not cli_installed:
        status_label = "未检测到 tongji-cli（公开只读模式）"
    elif ready_count == len(CORE_SITE_KEYS):
        status_label = "同济统一认证全站点就绪"
    elif ready_count > 0:
        status_label = f"已连接 {ready_count}/{len(CORE_SITE_KEYS)} 个校方站点"
    elif any(st == "login_required" for st in site_values):
        status_label = "会话已过期，需重新统一认证"
    else:
        status_label = "待完成同济统一身份认证"

    return HudTongjiIamSummary(
        cli_installed=cli_installed,
        sites=sites,
        checked_at=checked_at,
        status_label=status_label,
    )


def _load_active_public_entries(
    db: Session,
    now: dt.datetime,
) -> list[tuple[KnowledgeEntry, EntryVersion]]:
    rows = db.execute(
        select(KnowledgeEntry, EntryVersion)
        .join(EntryVersion, EntryVersion.id == KnowledgeEntry.current_version_id)
        .where(
            KnowledgeEntry.publish_status == "published",
            KnowledgeEntry.visibility == "public",
            KnowledgeEntry.current_version_id.is_not(None),
            EntryVersion.review_status == "approved",
            EntryVersion.index_status == "indexed",
        )
        .order_by(KnowledgeEntry.id.asc())
    ).all()
    active: list[tuple[KnowledgeEntry, EntryVersion]] = []
    for entry, version in rows:
        if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
            continue
        active.append((entry, version))
    return active


def _pending_field_list(entry: KnowledgeEntry) -> list[str]:
    return [str(field).strip() for field in (entry.pending_fields or []) if str(field).strip()]


def _format_pending_labels_zh(pending_fields: list[str]) -> str:
    labels = [_FIELD_LABELS_ZH.get(field, field) for field in pending_fields]
    return "、".join(dict.fromkeys(labels)) if labels else "部分字段"


def _safe_non_pending_fields(
    version: EntryVersion,
    pending_fields: list[str],
) -> dict[str, str]:
    """Return ONLY whitelisted non-pending structured fields (strict BR-09 guard)."""
    blocked = set(pending_fields)
    raw = version.structured_fields or {}
    safe: dict[str, str] = {}
    for key in ("time", "location", "registration", "speaker"):
        if key in blocked:
            continue
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            safe[key] = val.strip()
    return safe


def _build_pending_summary(version: EntryVersion, pending_fields: list[str]) -> str:
    """Build a BR-09-safe summary that never leaks old (A) or pending (B) values."""
    pending_zh = _format_pending_labels_zh(pending_fields)
    safe = _safe_non_pending_fields(version, pending_fields)
    parts: list[str] = []
    if "time" in safe:
        parts.append(f"已确认时间：{safe['time']}")
    if "location" in safe:
        parts.append(f"已确认地点：{safe['location']}")
    parts.append(f"待核实字段（{pending_zh}）处于变更复核中，已按 BR-09 隐藏旧值与待审新值")
    return "；".join(parts)


def _map_scene_to_pulse_category(scene: str) -> HudPulseCategory:
    if scene in ("lecture", "notice"):
        return "notice"
    if scene == "competition":
        return "homework"
    return "life"


def _build_vital_rings(
    *,
    app_authenticated: bool,
    tongji_iam: HudTongjiIamSummary,
    semester_week: HudSemesterWeek,
    published_count: int,
    pending_count: int,
    active_events_count: int,
    subscribed_events_count: int,
    session_count: int,
) -> list[HudVitalRing]:
    sites = tongji_iam.sites
    verified_count = max(0, published_count - pending_count)
    verified_ratio = (
        round((verified_count / published_count) * 100.0, 1) if published_count > 0 else 100.0
    )

    # Ring 3: library_space (public DB + space readiness)
    space_level: HudLevel = "warning" if sites.space == "unavailable" else "ok"
    if published_count > 0:
        library_ring = HudVitalRing(
            id="library_space",
            label="图书馆与知识库",
            short_label="空间",
            level=space_level,
            percent=verified_ratio,
            figure=f"{published_count} 篇",
            detail=f"公开知识库已索引 {published_count} 条（已核实 {verified_count} 条）",
            subdetail=f"空间站点：{_site_state_label(sites.space)} · 图书馆 08:00-22:30",
            official_url=OFFICIAL_PORTAL_URLS["space"],
        )
    else:
        library_ring = HudVitalRing(
            id="library_space",
            label="图书馆与知识库",
            short_label="空间",
            level=space_level,
            percent=100.0,
            figure="08:00",
            detail="图书馆常规开放 08:00-22:30（四平 / 嘉定）",
            subdetail=f"空间站点：{_site_state_label(sites.space)} · 知识库待同步",
            official_url=OFFICIAL_PORTAL_URLS["space"],
        )

    # Ring 5: shuttle_notices (public DB BR-09 pending count -> warning!)
    if pending_count > 0:
        shuttle_ring = HudVitalRing(
            id="shuttle_notices",
            label="班车与校内公告",
            short_label="公告",
            level="warning",
            percent=max(20.0, round(100.0 - pending_count * 15.0, 1)),
            figure=f"{pending_count} 待核实",
            detail=f"{pending_count} 条公告存在 BR-09 待审变更，已隐去变动字段",
            subdetail=(
                f"进行中活动 {active_events_count} 场 · 已订阅 {subscribed_events_count} 场"
                if app_authenticated
                else f"进行中活动 {active_events_count} 场 · 四平↔嘉定定班车就绪"
            ),
            official_url=OFFICIAL_PORTAL_URLS["bus"],
        )
    else:
        if app_authenticated and subscribed_events_count > 0:
            shuttle_figure = f"{subscribed_events_count} 订阅"
        elif active_events_count > 0:
            shuttle_figure = f"{active_events_count} 活动"
        else:
            shuttle_figure = "班车正常"
        shuttle_ring = HudVitalRing(
            id="shuttle_notices",
            label="班车与校内公告",
            short_label="公告",
            level="ok",
            percent=100.0,
            figure=shuttle_figure,
            detail="校内公开公告全部已核实 · 四平↔嘉定班车正常可查",
            subdetail=(
                f"已订阅 {subscribed_events_count} 场活动 · 进行中 {active_events_count} 场"
                if app_authenticated
                else f"进行中活动 {active_events_count} 场 · 地铁短驳实时可查"
            ),
            official_url=OFFICIAL_PORTAL_URLS["bus"],
        )

    if not app_authenticated:
        # Strict unauthenticated rule: personal rings MUST be idle with clear non-fabricated figures
        jw_ring = HudVitalRing(
            id="jw_schedule",
            label="1系统教务课表",
            short_label="教务",
            level="idle",
            percent=None,
            figure="待登录",
            detail="登录后可查看本周课表、成绩与学分进度",
            subdetail=f"{semester_week.semester} · {semester_week.label}",
            official_url=OFFICIAL_PORTAL_URLS["jw"],
        )
        canvas_ring = HudVitalRing(
            id="canvas_homework",
            label="Canvas 作业与截止",
            short_label="作业",
            level="idle",
            percent=None,
            figure="未认证",
            detail="完成同济统一身份认证后同步近 7 日作业截止",
            subdetail="只读模式 · 个人学业数据不落库",
            official_url=OFFICIAL_PORTAL_URLS["canvas"],
        )
        card_ring = HudVitalRing(
            id="campus_card",
            label="校园一卡通",
            short_label="一卡通",
            level="idle",
            percent=None,
            figure="待登录",
            detail="未认证时不读取个人一卡通余额",
            subdetail="遵循 ADR-004 隐私隔离原则",
            official_url=OFFICIAL_PORTAL_URLS["card"],
        )
        return [jw_ring, canvas_ring, library_ring, card_ring, shuttle_ring]

    # Authenticated: live DB counts + cached site readiness (never fabricating personal values)
    week_figure = f"第{semester_week.week}周" if semester_week.week is not None else "已登录"
    if _is_site_ready(sites.jw):
        jw_level: HudLevel = "ok"
        jw_percent: float | None = 92.0
        jw_detail = f"教务站点已就绪 · 已订阅 {subscribed_events_count} 场校内活动"
    elif sites.jw == "login_required":
        jw_level = "warning"
        jw_percent = 35.0
        jw_detail = f"教务站点需重新认证 · 已订阅 {subscribed_events_count} 场活动"
    else:
        jw_level = "ok"
        jw_percent = 70.0
        jw_detail = (
            f"教务缓存：{_site_state_label(sites.jw)} · 已订阅 {subscribed_events_count} 场活动"
        )
    jw_ring = HudVitalRing(
        id="jw_schedule",
        label="1系统教务课表",
        short_label="教务",
        level=jw_level,
        percent=jw_percent,
        figure=week_figure,
        detail=jw_detail,
        subdetail=f"{semester_week.semester} · {semester_week.label}",
        official_url=OFFICIAL_PORTAL_URLS["jw"],
    )

    if _is_site_ready(sites.canvas):
        canvas_level: HudLevel = "ok"
        canvas_percent: float | None = 88.0
        canvas_figure = f"{session_count} 会话" if session_count > 0 else "已连接"
        canvas_detail = f"Canvas 站点已连接 · 个人问答会话 {session_count} 个"
    elif sites.canvas == "login_required":
        canvas_level = "warning"
        canvas_percent = 30.0
        canvas_figure = f"{session_count} 会话" if session_count > 0 else "需重登"
        canvas_detail = f"Canvas 会话需续签 · 个人问答会话 {session_count} 个"
    else:
        canvas_level = "ok" if session_count > 0 else "idle"
        canvas_percent = 65.0 if session_count > 0 else None
        canvas_figure = f"{session_count} 会话" if session_count > 0 else "待校验"
        canvas_detail = (
            f"个人问答会话 {session_count} 个 · Canvas 缓存：{_site_state_label(sites.canvas)}"
        )
    canvas_ring = HudVitalRing(
        id="canvas_homework",
        label="Canvas 作业与截止",
        short_label="作业",
        level=canvas_level,
        percent=canvas_percent,
        figure=canvas_figure,
        detail=canvas_detail,
        subdetail="支持按需只读同步 7 日作业与逾期提醒",
        official_url=OFFICIAL_PORTAL_URLS["canvas"],
    )

    if _is_site_ready(sites.card):
        card_ring = HudVitalRing(
            id="campus_card",
            label="校园一卡通",
            short_label="一卡通",
            level="ok",
            percent=90.0,
            figure="已就绪",
            detail="一卡通站点缓存就绪，可按需实时查询余额",
            subdetail="遵循 ADR-004：个人余额仅实时展示不落库",
            official_url=OFFICIAL_PORTAL_URLS["card"],
        )
    elif sites.card == "login_required":
        card_ring = HudVitalRing(
            id="campus_card",
            label="校园一卡通",
            short_label="一卡通",
            level="warning",
            percent=25.0,
            figure="需重登",
            detail="一卡通会话需在同济统一认证窗口重新校验",
            subdetail="遵循 ADR-004：个人余额不落库",
            official_url=OFFICIAL_PORTAL_URLS["card"],
        )
    else:
        card_ring = HudVitalRing(
            id="campus_card",
            label="校园一卡通",
            short_label="一卡通",
            level="idle",
            percent=None,
            figure="按需查",
            detail=f"一卡通缓存：{_site_state_label(sites.card)}（按需实时只读）",
            subdetail="前往工作台点击即可核验实时余额",
            official_url=OFFICIAL_PORTAL_URLS["card"],
        )

    return [jw_ring, canvas_ring, library_ring, card_ring, shuttle_ring]


def _build_recent_sessions(db: Session, user_id: uuid.UUID) -> list[HudRecentSession]:
    conversations = list(
        db.scalars(
            select(QaConversation)
            .where(
                QaConversation.owner_user_id == user_id,
                QaConversation.deleted_at.is_(None),
            )
            .order_by(QaConversation.created_at.desc())
        ).all()
    )
    if not conversations:
        return []

    conv_ids = [conv.id for conv in conversations]
    turns = list(
        db.scalars(
            select(QaTurn)
            .where(QaTurn.conversation_id.in_(conv_ids))
            .order_by(QaTurn.turn_index.asc(), QaTurn.received_at.asc())
        ).all()
    )
    turn_ids = [turn.id for turn in turns]
    answers_by_turn: dict[uuid.UUID, str] = {}
    if turn_ids:
        for ans in db.scalars(select(QaAnswer).where(QaAnswer.turn_id.in_(turn_ids))).all():
            answers_by_turn[ans.turn_id] = ans.result_type

    turns_by_conv: dict[uuid.UUID, list[QaTurn]] = defaultdict(list)
    for turn in turns:
        turns_by_conv[turn.conversation_id].append(turn)

    sortable: list[tuple[dt.datetime, HudRecentSession]] = []
    for conv in conversations:
        conv_turns = turns_by_conv.get(conv.id, [])
        if conv_turns:
            first_q = conv_turns[0].sanitized_question.strip()
            title = f"{first_q[:36]}…" if len(first_q) > 36 else first_q
            last_turn = conv_turns[-1]
            updated_dt = _as_utc(last_turn.completed_at or last_turn.received_at)
            last_result_type = answers_by_turn.get(last_turn.id)
        else:
            scene_zh = _SCENE_LABELS_ZH.get(conv.scene_filter or "", "全场景")
            title = f"新会话 · {scene_zh}"
            updated_dt = _as_utc(conv.created_at)
            last_result_type = None

        safe_scene = conv.scene_filter if conv.scene_filter in _SCENE_LABELS_ZH else None
        sortable.append(
            (
                updated_dt,
                HudRecentSession(
                    conversation_id=str(conv.id),
                    title=title,
                    scene_filter=safe_scene,
                    turn_count=len(conv_turns),
                    last_result_type=last_result_type,
                    updated_at=_iso_utc(updated_dt),
                ),
            )
        )

    sortable.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in sortable[:8]]


def _build_subscription_alerts(
    db: Session,
    user_id: uuid.UUID,
) -> list[HudAlertItem]:
    rows = db.execute(
        select(SubscriptionNotification, EventSubscription, CampusEvent, KnowledgeEntry)
        .join(
            EventSubscription,
            EventSubscription.id == SubscriptionNotification.subscription_id,
        )
        .join(CampusEvent, CampusEvent.id == EventSubscription.event_id)
        .join(KnowledgeEntry, KnowledgeEntry.id == CampusEvent.knowledge_entry_id)
        .where(
            EventSubscription.user_id == user_id,
            EventSubscription.status == "active",
        )
        .order_by(
            SubscriptionNotification.sent_at.desc(),
            SubscriptionNotification.id.desc(),
        )
        .limit(5)
    ).all()

    alerts: list[HudAlertItem] = []
    for notif, sub, event, entry in rows:
        pending = _pending_field_list(entry)
        reason_text = {
            "updated": "您订阅的校内活动信息已更新",
            "changed": "您订阅的校内活动安排有变更",
            "cancelled": "您订阅的校内活动状态有变动",
            "reminder": "您订阅的校内活动即将开始",
        }.get(notif.trigger_reason, f"订阅活动状态提醒（{notif.trigger_reason}）")

        if pending:
            summary = f"{reason_text}；{_format_pending_labels_zh(pending)}待核实，请查看官方原文。"
            alert_preview = (
                f"待复核字段：{'、'.join(_FIELD_LABELS_ZH.get(f, f) for f in pending)}"
                " · 旧值与待审新值已按 BR-09 隔离"
            )
        else:
            summary = f"{reason_text}，地点：{event.location_text}。"
            alert_preview = f"校内活动订阅提醒 · {reason_text}"

        severity: HudAlertSeverity = (
            "warning" if notif.trigger_reason in ("updated", "changed", "cancelled") else "info"
        )
        alerts.append(
            HudAlertItem(
                id=f"event-notif-{notif.id}",
                kind="event_update",
                severity=severity,
                badge="活动订阅提醒",
                title=f"订阅动态：{event.title}",
                summary=summary,
                command_preview=alert_preview,
                primary_action_label="查看活动",
                primary_action_route="/portal",
                secondary_action_label="打开活动源",
                official_url=event.registration_url or entry.source_url,
                created_at=_iso_utc(notif.sent_at or sub.created_at),
            )
        )
    return alerts


def _build_pulse_items(
    *,
    active_entries: list[tuple[KnowledgeEntry, EntryVersion]],
    active_events: list[tuple[CampusEvent, KnowledgeEntry]],
    semester_week: HudSemesterWeek,
) -> list[HudPulseItem]:
    items: list[HudPulseItem] = []
    covered_entry_ids: set[uuid.UUID] = set()

    # 1. Pending-change entries first so BR-09 alerts are immediately visible and safely masked
    pending_rows = [(e, v) for e, v in active_entries if _pending_field_list(e)]
    normal_rows = [(e, v) for e, v in active_entries if not _pending_field_list(e)]

    for entry, version in pending_rows:
        pending = _pending_field_list(entry)
        covered_entry_ids.add(entry.id)
        safe = _safe_non_pending_fields(version, pending)
        subtitle_parts: list[str] = []
        if "time" in safe:
            subtitle_parts.append(f"时间：{safe['time']}")
        subtitle_parts.append(f"公告有更新，{_format_pending_labels_zh(pending)}待核实")
        items.append(
            HudPulseItem(
                id=f"entry-{entry.id}",
                category=_map_scene_to_pulse_category(entry.scene),
                title=version.title,
                subtitle=" · ".join(subtitle_parts),
                status_badge="待核实",
                level="warning",
                ask_prompt=f"核实《{version.title}》的已确认安排与待审变更",
                official_url=entry.source_url,
            )
        )

    # 2. Live non-pending campus events
    for event, entry in active_events:
        if entry.id in covered_entry_ids:
            continue
        pending = _pending_field_list(entry)
        covered_entry_ids.add(entry.id)
        if pending:
            subtitle = f"公告有更新，{_format_pending_labels_zh(pending)}待核实"
            badge = "待核实"
            level: HudLevel = "warning"
        else:
            start_local = _as_utc(event.starts_at).astimezone(SHANGHAI_TZ)
            subtitle = f"{start_local.strftime('%m-%d %H:%M')} · {event.location_text}"
            badge = "进行中"
            level = "ok"
        event_cat: HudPulseCategory = (
            "homework"
            if event.event_type == "competition"
            else ("notice" if event.event_type in ("lecture", "notice") else "life")
        )
        items.append(
            HudPulseItem(
                id=f"event-{event.id}",
                category=event_cat,
                title=event.title,
                subtitle=subtitle,
                status_badge=badge,
                level=level,
                ask_prompt=f"帮我查询《{event.title}》的最新已确认安排",
                official_url=event.registration_url or entry.source_url,
            )
        )

    # 3. Remaining verified public knowledge entries
    for entry, version in normal_rows:
        if entry.id in covered_entry_ids:
            continue
        if len(items) >= 7:
            break
        safe = _safe_non_pending_fields(version, [])
        parts = [val for key in ("time", "location") if (val := safe.get(key))]
        if not parts and version.publisher_unit:
            parts.append(version.publisher_unit)
        subtitle = " · ".join(parts) if parts else _SCENE_LABELS_ZH.get(entry.scene, "同济校内公告")
        items.append(
            HudPulseItem(
                id=f"entry-{entry.id}",
                category=_map_scene_to_pulse_category(entry.scene),
                title=version.title,
                subtitle=subtitle,
                status_badge="已核实",
                level="ok",
                ask_prompt=f"请问《{version.title}》的具体规定与时间地点是什么？",
                official_url=entry.source_url,
            )
        )

    # 4. Quick Tongji campus pulse cards (capped cleanly at 10 total)
    quick_cards: list[HudPulseItem] = [
        HudPulseItem(
            id="quick-tongji-calendar",
            category="schedule",
            title=f"{semester_week.semester} · {semester_week.label}",
            subtitle="支持 1系统本周/下周课表、校历调休与考试周核对",
            status_badge="校历",
            level="ok",
            ask_prompt="帮我查看本周同济校历与教务课表安排",
            official_url=OFFICIAL_PORTAL_URLS["jw"],
        ),
        HudPulseItem(
            id="quick-tongji-shuttle",
            category="life",
            title="四平路 ↔ 嘉定校区班车与地铁短驳",
            subtitle="实时查询定班车时刻与 11/14 号线接驳信息",
            status_badge="实时",
            level="ok",
            ask_prompt="四平路到嘉定校区下一班校车几点发车？",
            official_url=OFFICIAL_PORTAL_URLS["bus"],
        ),
        HudPulseItem(
            id="quick-yourtj-community",
            category="community",
            title="YourTJ 选课评价与校园 Wiki",
            subtitle="学生社区参考源（f.yourtj.de），非同济官方教务结论",
            status_badge="社区",
            level="idle",
            ask_prompt="帮我在 YourTJ 查一下人工智能导论的选课评价",
            official_url=OFFICIAL_PORTAL_URLS["yourtj_courses"],
        ),
    ]
    for card in quick_cards:
        if len(items) >= 10:
            break
        items.append(card)

    return items[:10]


def build_hud_snapshot(
    request: Request,
    db: Session,
    settings: Settings,
    *,
    runner: TongjiCliRunner | None = None,
) -> HudSnapshotResponse:
    """Build the full DES-13 live HUD snapshot without blocking or raising 401."""
    today = _shanghai_today()
    cli = runner or get_runner()

    user_profile = resolve_optional_user(request, db, settings)
    app_authenticated = user_profile is not None
    user_key = (
        f"{user_profile.user_id}:{user_profile.display_name}:{','.join(user_profile.roles)}"
        if user_profile is not None
        else "anon"
    )

    cache_key: _HudL1CacheKey | None = None
    db_ver = _read_hud_db_version(db, scope="snapshot")
    if db_ver is not None:
        bind_id, sqlite_data_version = db_ver
        site_status_checked_at = _site_status_cache_token(cli, today)
        cache_key = (
            bind_id,
            sqlite_data_version,
            user_key,
            site_status_checked_at,
            "snapshot",
            app_authenticated,
        )
        cached = _read_hud_l1_cache(cache_key)
        if isinstance(cached, HudSnapshotResponse):
            return cached

    now = utcnow()
    generated_at = utc_iso_now()
    tongji_iam = _build_tongji_iam_summary(cli)
    semester_week, _week_start = _resolve_semester_week(cli, today)

    active_entries = _load_active_public_entries(db, now)
    published_count = len(active_entries)
    pending_entries = [(e, v) for e, v in active_entries if _pending_field_list(e)]
    pending_count = len(pending_entries)

    raw_events = db.execute(
        select(CampusEvent, KnowledgeEntry)
        .join(KnowledgeEntry, KnowledgeEntry.id == CampusEvent.knowledge_entry_id)
        .where(
            KnowledgeEntry.publish_status == "published",
            KnowledgeEntry.visibility == "public",
        )
        .order_by(CampusEvent.starts_at.asc())
    ).all()
    active_events: list[tuple[CampusEvent, KnowledgeEntry]] = [
        (ev, entry) for ev, entry in raw_events if _as_utc(ev.valid_until) >= now
    ]
    active_events_count = len(active_events)

    recent_sessions: list[HudRecentSession] = []
    subscribed_events_count = 0
    subscription_alerts: list[HudAlertItem] = []

    if user_profile is not None:
        recent_sessions = _build_recent_sessions(db, user_profile.user_id)
        sub_count = db.scalar(
            select(func.count(EventSubscription.id)).where(
                EventSubscription.user_id == user_profile.user_id,
                EventSubscription.status == "active",
            )
        )
        subscribed_events_count = int(sub_count or 0)
        subscription_alerts = _build_subscription_alerts(db, user_profile.user_id)

    vital_rings = _build_vital_rings(
        app_authenticated=app_authenticated,
        tongji_iam=tongji_iam,
        semester_week=semester_week,
        published_count=published_count,
        pending_count=pending_count,
        active_events_count=active_events_count,
        subscribed_events_count=subscribed_events_count,
        session_count=len(recent_sessions),
    )

    active_alerts: list[HudAlertItem] = []
    for entry, version in pending_entries:
        pending = _pending_field_list(entry)
        active_alerts.append(
            HudAlertItem(
                id=f"pending-change-{entry.id}",
                kind="pending_change",
                severity="warning",
                badge="BR-09 核实",
                title=version.title,
                summary=_build_pending_summary(version, pending),
                command_preview=(
                    f"待复核字段：{'、'.join(_FIELD_LABELS_ZH.get(f, f) for f in pending)}"
                    " · 旧值与待审新值已按 BR-09 隔离"
                ),
                primary_action_label="核对原文",
                primary_action_route="/portal",
                secondary_action_label="查看官方源",
                official_url=entry.source_url,
                created_at=_iso_utc(version.source_published_at or now),
            )
        )

    if not app_authenticated:
        active_alerts.append(
            HudAlertItem(
                id="tongji-auth-required",
                kind="auth_required",
                severity="info",
                badge="同济统一认证",
                title="连接同济统一身份认证以解锁个人课表与 Canvas",
                summary=(
                    "当前处于公开只读访客模式。完成本机 tongji-cli 认证后，"
                    "可按需读取个人课表、Canvas 作业与一卡通状态（个人数据不落库）。"
                ),
                command_preview=(
                    "同济统一身份认证（1.tongji.edu.cn · Canvas · 一卡通）· 本机只读会话同步"
                ),
                primary_action_label="立即认证",
                primary_action_route="/workbench",
                secondary_action_label="访问官方认证",
                official_url=OFFICIAL_PORTAL_URLS["iam"],
                created_at=generated_at,
            )
        )
    else:
        active_alerts.extend(subscription_alerts)

    pulse_items = _build_pulse_items(
        active_entries=active_entries,
        active_events=active_events,
        semester_week=semester_week,
    )

    response = HudSnapshotResponse(
        generated_at=generated_at,
        host_label=HOST_LABEL,
        app_authenticated=app_authenticated,
        user=user_profile,
        tongji_iam=tongji_iam,
        semester_week=semester_week,
        vital_rings=vital_rings,
        active_alerts=active_alerts[:10],
        recent_sessions=recent_sessions,
        pulse_items=pulse_items,
    )
    if cache_key is not None:
        expiries = [
            _as_utc(entry.valid_until)
            for entry, _ in active_entries
            if entry.valid_until is not None
        ]
        expiries.extend(_as_utc(ev.valid_until) for ev, _ in active_events)
        earliest_expiry = min(expiries) if expiries else None
        _write_hud_l1_cache(
            cache_key,
            response,
            earliest_expiry_at=earliest_expiry,
            now_utc=now,
        )
    return response


# ---------------------------------------------------------------------------
# GET /api/v1/hud/statistics
# ---------------------------------------------------------------------------


def _count_to_heatmap_level(count: int) -> int:
    if count <= 0:
        return 0
    if count <= 2:
        return 1
    if count <= 4:
        return 2
    if count <= 6:
        return 3
    return 4


def _build_eval_comparison(db: Session) -> HudEvalComparison:
    dataset_version = DEFAULT_DATASET_VERSION
    comparison = compare_eval_runs(db, dataset_version=dataset_version)
    raw_modes = comparison.get("modes") or {}

    if not any(raw_modes.get(m) is not None for m in ("keyword", "vector", "hybrid")):
        latest_dataset = db.scalar(
            select(EvalRun.dataset_version).order_by(EvalRun.executed_at.desc()).limit(1)
        )
        if isinstance(latest_dataset, str) and latest_dataset:
            dataset_version = latest_dataset
            comparison = compare_eval_runs(db, dataset_version=dataset_version)
            raw_modes = comparison.get("modes") or {}

    live_found = any(raw_modes.get(m) is not None for m in ("keyword", "vector", "hybrid"))
    source: HudEvalSource = "live_eval_runs" if live_found else "unavailable"

    case_count_db = int(
        db.scalar(
            select(func.count(EvalCase.id)).where(EvalCase.dataset_version == dataset_version)
        )
        or 0
    )

    modes: list[HudEvalModeMetric] = []
    max_run_cases = 0
    for mode_key in ("keyword", "vector", "hybrid"):
        typed_mode: HudEvalMode = mode_key
        live_row = raw_modes.get(mode_key)
        if isinstance(live_row, dict):
            max_run_cases = max(max_run_cases, int(live_row.get("total_cases") or 0))
            modes.append(
                HudEvalModeMetric(
                    mode=typed_mode,
                    hit_rate=round(float(live_row.get("hit_rate", 0.0)), 4),
                    citation_accuracy=round(float(live_row.get("citation_accuracy", 0.0)), 4),
                    refusal_accuracy=round(float(live_row.get("refusal_accuracy", 0.0)), 4),
                    p95_latency_ms=round(float(live_row.get("p95_latency_ms", 0.0)), 2),
                )
            )

    total_cases = max_run_cases or case_count_db
    return HudEvalComparison(
        dataset_version=dataset_version,
        total_cases=total_cases,
        source=source,
        modes=modes,
    )


@dataclass(slots=True)
class _Activity:
    rag_qa: int = 0
    notices: int = 0
    events: int = 0


def _read_activity(
    db: Session,
    *,
    first_day: dt.date,
    last_day: dt.date,
    profile: UserProfile | None,
    active_entries: list[tuple[KnowledgeEntry, EntryVersion]],
) -> dict[dt.date, dict[int, _Activity]]:
    records: dict[dt.date, dict[int, _Activity]] = defaultdict(lambda: defaultdict(_Activity))

    def at(timestamp: dt.datetime) -> _Activity:
        local = _as_utc(timestamp).astimezone(SHANGHAI_TZ)
        return records[local.date()][local.hour]

    if profile is not None:
        start = dt.datetime.combine(first_day, dt.time.min, SHANGHAI_TZ).astimezone(dt.UTC)
        stop = dt.datetime.combine(
            last_day + dt.timedelta(days=1), dt.time.min, SHANGHAI_TZ
        ).astimezone(dt.UTC)
        for received in db.scalars(
            select(QaTurn.received_at)
            .join(QaConversation)
            .where(
                QaConversation.owner_user_id == profile.user_id,
                QaConversation.deleted_at.is_(None),
                QaTurn.verification_status == "completed",
                QaTurn.received_at >= start,
                QaTurn.received_at < stop,
            )
        ):
            at(received).rag_qa += 1

    # A published event has a knowledge entry too. Count it once, on its confirmed date.
    event_dates = dict(
        db.execute(select(CampusEvent.knowledge_entry_id, CampusEvent.starts_at)).tuples().all()
    )
    for entry, version in active_entries:
        if entry.id in event_dates:
            if "time" not in _pending_field_list(entry):
                at(event_dates[entry.id]).events += 1
        elif version.source_published_at is not None:
            at(version.source_published_at).notices += 1
    return records


def _build_semester_heatmap(
    first_day: dt.date,
    today: dt.date,
    records: dict[dt.date, dict[int, _Activity]],
) -> tuple[list[HudHeatmapCell], HudHeatmapSummary]:
    cells: list[HudHeatmapCell] = []
    weekly_totals = [0] * SEMESTER_TOTAL_WEEKS
    for offset in range(SEMESTER_TOTAL_WEEKS * 7):
        day = first_day + dt.timedelta(days=offset)
        week_idx = offset // 7
        hours = [
            HudHourActivity(hour=h, rag_qa=v.rag_qa, events=v.events, notices=v.notices)
            for h, v in sorted(records.get(day, {}).items())
        ]
        qa = sum(v.rag_qa for v in hours)
        events = sum(v.events for v in hours)
        notices = sum(v.notices for v in hours)
        count = qa + events + notices
        weekly_totals[week_idx] += count
        cells.append(
            HudHeatmapCell(
                week=week_idx + 1,
                weekday=day.isoweekday(),
                date=day.isoformat(),
                count=count,
                level=_count_to_heatmap_level(count),
                rag_qa=qa,
                events=events,
                notices=notices,
                hours=hours,
                summary=f"共 {count} 条记录" if count else "当日暂无记录",
            )
        )

    peak = max(weekly_totals)
    streak = 0
    for idx in range(min(len(cells) - 1, (today - first_day).days), -1, -1):
        if not cells[idx].count:
            break
        streak += 1
    return cells, HudHeatmapSummary(
        active_days=sum(cell.count > 0 for cell in cells),
        total_days=len(cells),
        daily_avg=round(sum(weekly_totals) / len(cells), 2),
        peak_label=f"第 {weekly_totals.index(peak) + 1} 周（{peak} 条）" if peak else "暂无记录",
        streak_days=streak,
    )


def _build_daily_bars(
    stats_range: HudStatsRange,
    today: dt.date,
    semester_start: dt.date,
    records: dict[dt.date, dict[int, _Activity]],
) -> list[HudDailyBar]:
    bars: list[HudDailyBar] = []
    if stats_range == "today":
        by_hour = records.get(today, {})
        for hour in range(24):
            bucket = by_hour.get(hour) or _Activity()
            bars.append(
                HudDailyBar(
                    label=f"{hour:02d}:00",
                    rag_qa=bucket.rag_qa,
                    notices=bucket.notices,
                    events=bucket.events,
                )
            )
        return bars

    last_seven = stats_range == "7d"
    start = today - dt.timedelta(days=6) if last_seven else semester_start
    span = 1 if last_seven else 7
    for idx in range(7 if last_seven else SEMESTER_TOTAL_WEEKS):
        first = start + dt.timedelta(days=idx * span)
        buckets = [
            bucket
            for offset in range(span)
            for bucket in records.get(first + dt.timedelta(days=offset), {}).values()
        ]
        bars.append(
            HudDailyBar(
                label=first.strftime("%m-%d") if last_seven else f"第{idx + 1}周",
                rag_qa=sum(v.rag_qa for v in buckets),
                notices=sum(v.notices for v in buckets),
                events=sum(v.events for v in buckets),
            )
        )
    return bars


def _build_source_share(
    entries: list[tuple[KnowledgeEntry, EntryVersion]],
) -> list[HudSourceShareItem]:
    counts = Counter(entry.scene for entry, _ in entries)
    palette = {
        "notice": "#0a84ff",
        "lecture": "#3ddc84",
        "guide": "#e29858",
        "competition": "#b699eb",
        "venue": "#e38ab5",
        "daily": "#4cb7be",
    }
    return [
        HudSourceShareItem(
            id=scene,
            label=_SCENE_LABELS_ZH.get(scene, scene),
            count=count,
            share_percent=round(100 * count / len(entries), 2),
            color=palette.get(scene, "#88929b"),
            detail=f"{_SCENE_LABELS_ZH.get(scene, scene)} · {count} 条",
        )
        for scene, count in counts.most_common()
    ]


def _statistics_kpis(
    bars: list[HudDailyBar], entries: list[tuple[KnowledgeEntry, EntryVersion]], signed_in: bool
) -> list[HudKpiCard]:
    qa = [bar.rag_qa for bar in bars]
    notices = [bar.notices for bar in bars]
    events = [bar.events for bar in bars]
    pending = sum(1 for entry, _ in entries if _pending_field_list(entry))
    return [
        HudKpiCard(
            id="qa_turns",
            label="我的问答",
            value=f"{sum(qa)} 轮" if signed_in else "待登录",
            subtext="已完成的问答" if signed_in else "登录后查看",
            accent="ok",
            sparkline=[float(n) for n in qa] if signed_in else [],
        ),
        HudKpiCard(
            id="notices",
            label="公开信息发布",
            value=f"{sum(notices)} 条",
            subtext="按原文发布时间",
            accent="turn",
            sparkline=[float(n) for n in notices],
        ),
        HudKpiCard(
            id="events",
            label="校园活动",
            value=f"{sum(events)} 场",
            subtext="按已确认的开始时间",
            accent="peach",
            sparkline=[float(n) for n in events],
        ),
        HudKpiCard(
            id="public_entries",
            label="当前公开条目",
            value=f"{len(entries)} 条",
            subtext="全部在期内容",
            accent="turn",
            sparkline=[],
        ),
        HudKpiCard(
            id="pending_changes",
            label="变更待核实",
            value=f"{pending} 条",
            subtext="在期内容中的待核实变更",
            accent="warning" if pending else "ok",
            sparkline=[],
        ),
    ]


def build_hud_statistics(
    db: Session,
    *,
    stats_range: HudStatsRange = "semester",
    runner: TongjiCliRunner | None = None,
    profile: UserProfile | None = None,
) -> HudStatisticsResponse:
    today = _shanghai_today()
    cli = runner or get_runner()
    can_evaluate = profile is not None and bool(
        {"kb_admin", "sys_admin"}.intersection(profile.roles)
    )
    cache_key: _HudL1CacheKey | None = None
    db_ver = _read_hud_db_version(db)
    if db_ver is not None:
        cache_key = (
            *db_ver,
            str(profile.user_id) if profile else "anon",
            _site_status_cache_token(cli, today),
            stats_range,
            can_evaluate,
        )
        cached = _read_hud_l1_cache(cache_key)
        if isinstance(cached, HudStatisticsResponse):
            return cached

    now = utcnow()
    semester_week, week_start = _resolve_semester_week(cli, today)
    current_week = max(1, min(SEMESTER_TOTAL_WEEKS, semester_week.week or 1))
    this_monday = week_start or today - dt.timedelta(days=today.weekday())
    semester_start = this_monday - dt.timedelta(weeks=current_week - 1)
    semester_end = semester_start + dt.timedelta(weeks=SEMESTER_TOTAL_WEEKS) - dt.timedelta(days=1)
    entries = _load_active_public_entries(db, now)
    records = _read_activity(
        db,
        first_day=min(semester_start, today - dt.timedelta(days=6)),
        last_day=max(semester_end, today),
        profile=profile,
        active_entries=entries,
    )
    cells, summary = _build_semester_heatmap(semester_start, today, records)
    bars = _build_daily_bars(stats_range, today, semester_start, records)
    response = HudStatisticsResponse(
        range=stats_range,
        generated_at=utc_iso_now(),
        semester_label=semester_week.semester,
        current_week=current_week,
        kpis=_statistics_kpis(bars, entries, profile is not None),
        heatmap_cells=cells,
        heatmap_summary=summary,
        daily_bars=bars,
        eval_comparison=_build_eval_comparison(db) if can_evaluate else None,
        source_share=_build_source_share(entries),
    )
    if cache_key is not None:
        expiry = min(
            (_as_utc(e.valid_until) for e, _ in entries if e.valid_until is not None),
            default=None,
        )
        _write_hud_l1_cache(cache_key, response, earliest_expiry_at=expiry, now_utc=now)
    return response
