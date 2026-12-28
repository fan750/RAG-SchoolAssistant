"""DES-12 read-only campus service distillation and aggregation logic (ADR-004).

Strictly stateless with respect to PostgreSQL: personal tongji-cli outputs are never persisted
to any database table or knowledge chunk.
"""

from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.core.errors import AppError
from app.modules.campus_adapter.parsing import (
    extract_block as _extract_block,
)
from app.modules.campus_adapter.parsing import (
    extract_items as _extract_items,
)
from app.modules.campus_adapter.parsing import (
    record_observed_sites as _record_observed_sites,
)
from app.modules.campus_adapter.runner import (
    CliRunResult,
    SwrMemoCache,
    TongjiCliRunner,
    get_runner,
    read_cached_site_statuses,
    record_site_statuses,
    register_cache_reset_hook,
    should_use_response_swr,
)
from app.modules.campus_adapter.schemas import (
    OFFICIAL_PORTAL_URLS,
    YOURTJ_COMMUNITY_NOTICE,
    CalendarDayItem,
    CampusServiceEnvelope,
    CampusServiceStatus,
    DayTypeCode,
    utc_iso_now,
)

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
OVERVIEW_SUBCALL_TIMEOUT_SECONDS: float = 4.0
OVERVIEW_SWR_FRESH_SECONDS: float = 60.0
OVERVIEW_SWR_STALE_SECONDS: float = 600.0
MAX_CALENDAR_SPAN_DAYS: int = 92
CLINIC_BODY_PREVIEW_CHARS: int = 360

_OVERVIEW_SWR_CACHE = SwrMemoCache(
    fresh_ttl_seconds=OVERVIEW_SWR_FRESH_SECONDS,
    stale_ttl_seconds=OVERVIEW_SWR_STALE_SECONDS,
)
_JW_TOOLBOX_SWR_CACHE = SwrMemoCache(
    fresh_ttl_seconds=120.0,
    stale_ttl_seconds=1200.0,
)
_LIBRARY_SEATS_SWR_CACHE = SwrMemoCache(
    fresh_ttl_seconds=180.0,
    stale_ttl_seconds=900.0,
)
_VALID_PUBLIC_NOTICE_SOURCES: frozenset[str] = frozenset(
    {"all", "jiading", "sports", "graduate", "undergraduate", "library"}
)


def clear_overview_cache() -> None:
    """Clear the in-memory SWR response caches for campus overview and toolbox queries."""
    _OVERVIEW_SWR_CACHE.clear()
    _JW_TOOLBOX_SWR_CACHE.clear()
    _LIBRARY_SEATS_SWR_CACHE.clear()


register_cache_reset_hook(clear_overview_cache)

SHUTTLE_HINT_PAYLOAD: dict[str, Any] = {
    "routes": [
        "四平路校区 ↔ 嘉定校区定班车（以同济校车实时公告与时刻表为准）",
        "嘉定校区 ↔ 地铁 11 号线上海汽车城站 / 14 号线封浜站短驳车",
    ],
    "tip": "可在 AI 助手中直接提问“嘉定到四平下一班校车”或“14号线封浜短驳车”实时查询",
    "official_url": OFFICIAL_PORTAL_URLS["bus"],
}


def _shanghai_today_iso() -> str:
    return dt.datetime.now(SHANGHAI_TZ).date().isoformat()


def _require_non_empty_keyword(keyword: str) -> str:
    cleaned = keyword.strip()
    if not cleaned:
        raise AppError(422, "EMPTY_KEYWORD", "检索关键词不能为空")
    return cleaned


def _require_identifier(raw_id: str, label: str) -> str:
    cleaned = raw_id.strip()
    if not cleaned or cleaned.startswith("-"):
        raise AppError(422, "INVALID_IDENTIFIER", f"{label}编号格式无效")
    return cleaned


def _normalize_day_type(raw_label: str | None, day: dt.date) -> tuple[DayTypeCode, str]:
    label = (raw_label or "").strip()
    if "节假" in label or "假期" in label or "放假" in label:
        return "holiday", label or "节假日"
    if "调休" in label or "补班" in label:
        return "adjusted_workday", label or "调休工作日"
    if "周末" in label or "双休" in label or "休息" in label:
        return "weekend", label or "周末"
    if "工作日" in label:
        return "workday", label or "工作日"
    if day.weekday() >= 5:
        return "weekend", label or "周末"
    return "workday", label or "工作日"


def _compute_week_number(
    day: dt.date,
    base_week: int | None,
    base_week_start: dt.date | None,
) -> int | None:
    if base_week is None or base_week_start is None:
        return None
    computed = base_week + ((day - base_week_start).days // 7)
    return computed if computed >= 1 else None


def get_public_calendar(
    from_date: dt.date,
    end_date: dt.date,
    *,
    runner: TongjiCliRunner | None = None,
) -> list[CalendarDayItem]:
    """Fetch official school calendar range + semester week, with safe offline fallback."""
    if end_date < from_date or (end_date - from_date).days > MAX_CALENDAR_SPAN_DAYS:
        raise AppError(
            422,
            "INVALID_DATE_RANGE",
            f"结束日期不能早于开始日期，且单次查询跨度不超过 {MAX_CALENDAR_SPAN_DAYS} 天",
        )

    cli = runner or get_runner()
    range_res = cli.run(["calendar", "range", from_date.isoformat(), end_date.isoformat()])
    week_res = cli.run(["calendar", "week", from_date.isoformat()])

    semester: str | None = None
    base_week: int | None = None
    base_week_start: dt.date | None = None
    week_items = _extract_items(week_res.payload, "calendar")
    if week_items:
        first_week = week_items[0]
        raw_sem = first_week.get("semester")
        if isinstance(raw_sem, str) and raw_sem.strip():
            semester = raw_sem.strip()
        raw_week = first_week.get("week")
        if isinstance(raw_week, int):
            base_week = raw_week
        raw_start = first_week.get("week_start")
        if isinstance(raw_start, str):
            try:
                base_week_start = dt.date.fromisoformat(raw_start)
            except ValueError:
                base_week_start = None

    range_items = _extract_items(range_res.payload, "calendar")
    if range_res.status in ("ok", "partial") and range_items:
        results: list[CalendarDayItem] = []
        for item in range_items:
            raw_date = item.get("date")
            if not isinstance(raw_date, str):
                continue
            try:
                day = dt.date.fromisoformat(raw_date)
            except ValueError:
                continue
            day_type, label = _normalize_day_type(
                item.get("day_type") if isinstance(item.get("day_type"), str) else None,
                day,
            )
            computed_week = _compute_week_number(day, base_week, base_week_start)
            raw_source = item.get("source")
            source = (
                raw_source
                if isinstance(raw_source, str) and raw_source
                else "https://api.tongji.edu.cn/v1/rt/onetongji/calendar"
            )
            results.append(
                CalendarDayItem(
                    date=day.isoformat(),
                    day_type=day_type,
                    label=label,
                    semester=semester,
                    week=computed_week,
                    term_week=computed_week,
                    source=source,
                )
            )
        if results:
            return results

    # Offline / unavailable fallback: derive weekday vs weekend locally.
    fallback_items: list[CalendarDayItem] = []
    span = (end_date - from_date).days
    for offset in range(span + 1):
        day = from_date + dt.timedelta(days=offset)
        is_weekend = day.weekday() >= 5
        day_type_fb: DayTypeCode = "weekend" if is_weekend else "workday"
        label_fb = "周末（离线推算）" if is_weekend else "工作日（离线推算）"
        computed_week = _compute_week_number(day, base_week, base_week_start)
        fallback_items.append(
            CalendarDayItem(
                date=day.isoformat(),
                day_type=day_type_fb,
                label=label_fb,
                semester=semester,
                week=computed_week,
                term_week=computed_week,
                source="fallback:local-calendar",
            )
        )
    return fallback_items


def _compact_clinic_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compacted: list[dict[str, Any]] = []
    for item in items[:3]:
        row = dict(item)
        body = row.get("body")
        if isinstance(body, str) and len(body) > CLINIC_BODY_PREVIEW_CHARS:
            cleaned_lines = [line.strip() for line in body.splitlines() if line.strip()]
            joined = " ".join(cleaned_lines)
            row["body"] = (
                joined[:CLINIC_BODY_PREVIEW_CHARS] + "…"
                if len(joined) > CLINIC_BODY_PREVIEW_CHARS
                else joined
            )
        compacted.append(row)
    return compacted


def _compute_campus_overview(
    cli: TongjiCliRunner,
    *,
    subcall_timeout: float,
) -> CampusServiceEnvelope:
    sub_commands: dict[str, list[str]] = {
        "calendar_week": ["calendar", "week"],
        "library_hours_siping": ["library", "hours", "四平"],
        "library_hours_jiading": ["library", "hours", "嘉定"],
        "clinic_guide": ["clinic", "guide"],
    }

    results: dict[str, CliRunResult] = {}
    with ThreadPoolExecutor(max_workers=len(sub_commands)) as pool:
        futures = {
            name: pool.submit(cli.run, args, timeout=subcall_timeout)
            for name, args in sub_commands.items()
        }
        for name, future in futures.items():
            results[name] = future.result()

    calendar_items = _extract_items(results["calendar_week"].payload, "calendar")
    siping_items = _extract_items(results["library_hours_siping"].payload, "library")
    jiading_items = _extract_items(results["library_hours_jiading"].payload, "library")
    clinic_items = _compact_clinic_items(_extract_items(results["clinic_guide"].payload, "clinic"))

    succeeded = [name for name, res in results.items() if res.status in ("ok", "partial")]
    failed_labels = {
        "calendar_week": "校历周次",
        "library_hours_siping": "四平图书馆开放时间",
        "library_hours_jiading": "嘉定图书馆开放时间",
        "clinic_guide": "校医院就医指南",
    }
    missing = [failed_labels[name] for name in sub_commands if name not in succeeded]

    status: CampusServiceStatus
    notice: str | None = None
    if len(succeeded) == len(sub_commands):
        status = "ok"
    elif succeeded:
        status = "partial"
        notice = f"部分实时公开源响应较慢或暂不可用（{'、'.join(missing)}），已展示其余已核实信息。"
    else:
        status = "unavailable"
        notice = "校方公开接口当前暂不可用，请稍后重试或直接访问同济官方门户。"

    return CampusServiceEnvelope(
        status=status,
        fetched_at=utc_iso_now(),
        official_portal_url=OFFICIAL_PORTAL_URLS["overview"],
        data={
            "calendar_week": calendar_items[0] if calendar_items else None,
            "library_hours_siping": siping_items if siping_items else None,
            "library_hours_jiading": jiading_items if jiading_items else None,
            "clinic_guide": clinic_items[0] if clinic_items else None,
            "shuttle_hint": SHUTTLE_HINT_PAYLOAD,
        },
        notice=notice,
    )


def get_campus_overview(
    *,
    runner: TongjiCliRunner | None = None,
    subcall_timeout: float = OVERVIEW_SUBCALL_TIMEOUT_SECONDS,
) -> CampusServiceEnvelope:
    """Fast parallel browserless overview of calendar, library hours, clinic, and shuttle hint."""
    cli = runner or get_runner()
    cache_key = (id(cli), float(subcall_timeout))
    return _OVERVIEW_SWR_CACHE.get_or_compute(
        cache_key,
        lambda: _compute_campus_overview(cli, subcall_timeout=subcall_timeout),
        active=should_use_response_swr(cli),
    )


def get_campus_connections(*, runner: TongjiCliRunner | None = None) -> CampusServiceEnvelope:
    """Check current authenticated user's jw & canvas connection states via tongji status."""
    cli = runner or get_runner()
    res = cli.run(["status"])
    _record_observed_sites(res.payload, res.fetched_at)

    sites: dict[str, str] = {}
    if res.payload:
        for site_name, entry in res.payload.items():
            if isinstance(entry, dict) and isinstance(entry.get("status"), str):
                sites[site_name] = entry["status"]

    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["jw"],
        data={"sites": sites, "raw": res.payload},
    )


def get_today_schedule(*, runner: TongjiCliRunner | None = None) -> CampusServiceEnvelope:
    """Distill `tongji today --json` into courses_today, assignments_due_today, raw_sources."""
    cli = runner or get_runner()
    res = cli.run(["today"])
    _record_observed_sites(res.payload, res.fetched_at)

    jw_block = _extract_block(res.payload, "jw")
    canvas_block = _extract_block(res.payload, "canvas")
    courses_today = _extract_items(res.payload, "jw")
    assignments_due_today = _extract_items(res.payload, "canvas")

    raw_sources: dict[str, Any] = {
        "jw": {
            "status": jw_block.get("status", res.status),
            "detail": jw_block.get("detail"),
            "count": len(courses_today),
        },
        "canvas": {
            "status": canvas_block.get("status", res.status),
            "detail": canvas_block.get("detail"),
            "count": len(assignments_due_today),
        },
    }

    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["jw"],
        data={
            "date": _shanghai_today_iso(),
            "courses_today": courses_today,
            "assignments_due_today": assignments_due_today,
            "raw_sources": raw_sources,
        },
    )


def get_timetable(
    week: Literal["this", "next"] = "this",
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Fetch personal weekly timetable for this or next week via `tongji jw timetable`."""
    cli = runner or get_runner()
    res = cli.run(["jw", "timetable", "--week", week])
    _record_observed_sites(res.payload, res.fetched_at)

    jw_block = _extract_block(res.payload, "jw")
    days = _extract_items(res.payload, "jw")

    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["jw"],
        data={
            "week": week,
            "days": days,
            "items": days,
            "source": jw_block.get("source"),
        },
    )


def get_academics(*, runner: TongjiCliRunner | None = None) -> CampusServiceEnvelope:
    """Fetch and distill `tongji jw grades --json` and `tongji jw credits --json`."""
    cli = runner or get_runner()
    grades_res = cli.run(["jw", "grades"])
    _record_observed_sites(grades_res.payload, grades_res.fetched_at)

    if grades_res.status in ("login_required", "unavailable"):
        return grades_res.to_envelope(
            OFFICIAL_PORTAL_URLS["jw"],
            data={
                "grades": [],
                "credits": [],
                "sources": {
                    "grades": grades_res.status,
                    "credits": grades_res.status,
                },
            },
        )

    credits_res = cli.run(["jw", "credits"])
    _record_observed_sites(credits_res.payload, credits_res.fetched_at)

    grades_items = _extract_items(grades_res.payload, "jw")
    credits_items = _extract_items(credits_res.payload, "jw")

    status: CampusServiceStatus
    notice: str | None = None
    if grades_res.status == "ok" and credits_res.status == "ok":
        status = "ok"
    elif grades_res.status in ("ok", "partial") or credits_res.status in ("ok", "partial"):
        status = "partial"
        notice = credits_res.notice or grades_res.notice or "部分学业数据暂未核实。"
    elif credits_res.status == "login_required":
        status = "login_required"
        notice = credits_res.notice
    else:
        status = grades_res.status
        notice = grades_res.notice or credits_res.notice

    return CampusServiceEnvelope(
        status=status,
        fetched_at=credits_res.fetched_at,
        official_portal_url=OFFICIAL_PORTAL_URLS["jw"],
        data={
            "grades": grades_items,
            "credits": credits_items,
            "sources": {
                "grades": grades_res.status,
                "credits": credits_res.status,
            },
        },
        notice=notice,
    )


def get_assignments(
    scope: Literal["upcoming", "overdue"] = "upcoming",
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Fetch upcoming 7-day or overdue Canvas assignments."""
    cli = runner or get_runner()
    args = (
        ["canvas", "assignments", "--next", "7d"]
        if scope == "upcoming"
        else ["canvas", "assignments", "--overdue"]
    )
    res = cli.run(args)
    _record_observed_sites(res.payload, res.fetched_at)

    canvas_block = _extract_block(res.payload, "canvas")
    items = _extract_items(res.payload, "canvas")

    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["canvas"],
        data={
            "scope": scope,
            "items": items,
            "detail": canvas_block.get("detail"),
        },
    )


def _compute_library_seats(
    cli: TongjiCliRunner,
    *,
    today_iso: str,
    seats_only: bool,
) -> CampusServiceEnvelope:
    seats_res = cli.run(
        ["library", "seats", "availability", "--date", today_iso], use_cache=not seats_only
    )
    seats_block = _extract_block(seats_res.payload, "library")
    if isinstance(seats_block.get("status"), str):
        record_site_statuses({"space": seats_block["status"]}, checked_at=seats_res.fetched_at)

    seats_items = _extract_items(seats_res.payload, "library")

    if seats_only:
        notice = seats_res.notice
        if seats_res.status == "login_required":
            notice = "需要完成同济空间预约认证后才能查看图书馆实时余座。"
        return CampusServiceEnvelope(
            status=seats_res.status,
            fetched_at=seats_res.fetched_at,
            official_portal_url=OFFICIAL_PORTAL_URLS["space"],
            data={
                "date": today_iso,
                "seats": seats_items,
                "loans": [],
                "sources": {"seats": seats_res.status, "loans": "skipped"},
            },
            notice=notice,
        )

    if seats_res.status == "unavailable" and seats_res.payload is None:
        return seats_res.to_envelope(
            OFFICIAL_PORTAL_URLS["space"],
            data={
                "date": today_iso,
                "seats": [],
                "loans": [],
                "sources": {"seats": seats_res.status, "loans": seats_res.status},
            },
        )

    loans_res = cli.run(["library", "loans"])
    loans_block = _extract_block(loans_res.payload, "library")
    if isinstance(loans_block.get("status"), str):
        record_site_statuses({"library": loans_block["status"]}, checked_at=loans_res.fetched_at)

    loans_items = _extract_items(loans_res.payload, "library")

    status: CampusServiceStatus
    notice = None
    if seats_res.status == "ok" and loans_res.status == "ok":
        status = "ok"
    elif seats_res.status in ("ok", "partial") or loans_res.status in ("ok", "partial"):
        status = "partial"
        missing_parts: list[str] = []
        if seats_res.status != "ok":
            missing_parts.append("座位余量")
        if loans_res.status != "ok":
            missing_parts.append("个人借阅")
        notice = f"部分图书馆信息暂缺或需登录（{'、'.join(missing_parts)}），其余已核实条目如下。"
    elif seats_res.status == "login_required" or loans_res.status == "login_required":
        status = "login_required"
        notice = "需要完成同济统一身份认证（空间预约/图书馆）后才能查看座位余量与个人借阅。"
    elif seats_res.status == "unavailable" and loans_res.status == "unavailable":
        status = "unavailable"
        notice = seats_res.notice or loans_res.notice
    else:
        status = "unverified"
        notice = seats_res.notice or loans_res.notice

    return CampusServiceEnvelope(
        status=status,
        fetched_at=loans_res.fetched_at,
        official_portal_url=OFFICIAL_PORTAL_URLS["space"],
        data={
            "date": today_iso,
            "seats": seats_items,
            "loans": loans_items,
            "sources": {
                "seats": seats_res.status,
                "loans": loans_res.status,
            },
        },
        notice=notice,
    )


def get_library_seats_and_loans(
    *,
    runner: TongjiCliRunner | None = None,
    seats_only: bool = False,
    cached_only: bool = False,
) -> CampusServiceEnvelope:
    """Fetch today's library seat availability and optionally current personal book loans."""
    cli = runner or get_runner()
    today_iso = _shanghai_today_iso()
    cache_key = ("library_seats", id(cli), today_iso, seats_only)

    if cached_only:
        cached = _LIBRARY_SEATS_SWR_CACHE.peek(cache_key)
        if cached is not None:
            return cached
        sites, checked_at, _fresh = read_cached_site_statuses(cli.is_installed())
        space_state = sites.get("space", "unverified")
        mapped_status: CampusServiceStatus = (
            "login_required" if space_state in ("login_required", "not_logged_in") else "unverified"
        )
        return CampusServiceEnvelope(
            status=mapped_status,
            fetched_at=checked_at,
            official_portal_url=OFFICIAL_PORTAL_URLS["space"],
            data={
                "date": today_iso,
                "seats": [],
                "loans": [],
                "sources": {"seats": space_state, "loans": "skipped"},
            },
            notice=(
                "空间预约尚未登录，点击连接后即可查看实时余座。"
                if mapped_status == "login_required"
                else "点击刷新查询图书馆实时余座。"
            ),
        )

    return _LIBRARY_SEATS_SWR_CACHE.get_or_compute(
        cache_key,
        lambda: _compute_library_seats(cli, today_iso=today_iso, seats_only=seats_only),
        active=should_use_response_swr(cli),
        # Home uses cached_only above. A seats-only request here explicitly refreshes the count.
        force=seats_only,
        should_cache=lambda env: env.status in ("ok", "partial"),
    )


def search_library_books(
    keyword: str,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Public browserless search against Tongji Library catalog."""
    cleaned = _require_non_empty_keyword(keyword)
    cli = runner or get_runner()
    res = cli.run(["library", "search", cleaned])
    items = _extract_items(res.payload, "library")
    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["library"],
        data={"keyword": cleaned, "items": items},
    )


def get_card_balance(*, runner: TongjiCliRunner | None = None) -> CampusServiceEnvelope:
    """Fetch personal campus card balance via `tongji card balance --json`."""
    cli = runner or get_runner()
    res = cli.run(["card", "balance"])
    _record_observed_sites(res.payload, res.fetched_at)
    items = _extract_items(res.payload, "card")
    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["card"],
        data={"items": items, "balance": items[0] if items else None},
    )


def _notice_source(source: str) -> str:
    normalized = source.strip().lower() or "all"
    if normalized not in _VALID_PUBLIC_NOTICE_SOURCES:
        raise AppError(422, "INVALID_NOTICE_SOURCE", f"不支持的通知来源: {source}")
    return normalized


def _notice_page(
    result: CliRunResult, source: str, page: int, keyword: str | None = None
) -> CampusServiceEnvelope:
    block = _extract_block(result.payload, "notices")
    data = {
        "source": source,
        "page": page,
        "has_next": block.get("has_next"),
        "items": _extract_items(result.payload, "notices"),
    }
    if keyword is not None:
        data["keyword"] = keyword
    return result.to_envelope(OFFICIAL_PORTAL_URLS["notices"], data=data)


def search_campus_notices(
    keyword: str,
    *,
    page: int = 1,
    source: str = "all",
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    cleaned = _require_non_empty_keyword(keyword)
    normalized = _notice_source(source)
    cmd = ["notices", "search", cleaned, "--pages", "1"]
    if page != 1:
        cmd.extend(["--page", str(page)])
    if normalized != "all":
        cmd.extend(["--source", normalized])
    return _notice_page((runner or get_runner()).run(cmd), normalized, page, cleaned)


def _is_cacheable_envelope(env: CampusServiceEnvelope) -> bool:
    return env.status in ("ok", "partial")


def list_latest_campus_notices(
    source: str = "all",
    *,
    page: int = 1,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    normalized = _notice_source(source)
    cli = runner or get_runner()

    def _compute() -> CampusServiceEnvelope:
        res = cli.run(["notices", "list", "--source", normalized, "--page", str(page)])
        return _notice_page(res, normalized, page)

    return _JW_TOOLBOX_SWR_CACHE.get_or_compute(
        ("public_notices_latest", id(cli), normalized, page),
        _compute,
        active=should_use_response_swr(cli),
        should_cache=_is_cacheable_envelope,
    )


def get_jw_notices(
    search: str | None = None,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Fetch personal 1系统教务工作台 notices via `tongji jw notices list --json`."""
    cleaned = (search or "").strip()
    cli = runner or get_runner()

    def _compute() -> CampusServiceEnvelope:
        cmd = ["jw", "notices", "list"]
        if cleaned:
            cmd.extend(["--search", cleaned])
        res = cli.run(cmd)
        _record_observed_sites(res.payload, res.fetched_at)
        items = _extract_items(res.payload, "jw")
        return res.to_envelope(
            OFFICIAL_PORTAL_URLS["jw"],
            data={"search": cleaned or None, "items": items},
        )

    return _JW_TOOLBOX_SWR_CACHE.get_or_compute(
        ("jw_notices_list", id(cli), cleaned.casefold()),
        _compute,
        active=should_use_response_swr(cli),
        should_cache=_is_cacheable_envelope,
    )


def get_jw_notice_detail(
    notice_id: str,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Fetch one personal 1系统教务 notice body and attachments via `tongji jw notices show`."""
    cleaned_id = _require_identifier(notice_id, "教务公告")
    cli = runner or get_runner()

    def _compute() -> CampusServiceEnvelope:
        res = cli.run(["jw", "notices", "show", cleaned_id])
        _record_observed_sites(res.payload, res.fetched_at)
        items = _extract_items(res.payload, "jw")
        return res.to_envelope(
            OFFICIAL_PORTAL_URLS["jw"],
            data={"id": cleaned_id, "item": items[0] if items else None},
        )

    return _JW_TOOLBOX_SWR_CACHE.get_or_compute(
        ("jw_notice_detail", id(cli), cleaned_id),
        _compute,
        active=should_use_response_swr(cli),
        should_cache=_is_cacheable_envelope,
    )


def get_jw_schemes(
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Fetch personal 培养方案 directory via `tongji jw schemes list --json`."""
    cli = runner or get_runner()

    def _compute() -> CampusServiceEnvelope:
        res = cli.run(["jw", "schemes", "list"])
        _record_observed_sites(res.payload, res.fetched_at)
        items = _extract_items(res.payload, "jw")
        return res.to_envelope(
            OFFICIAL_PORTAL_URLS["jw"],
            data={"items": items},
        )

    return _JW_TOOLBOX_SWR_CACHE.get_or_compute(
        ("jw_schemes_list", id(cli)),
        _compute,
        active=should_use_response_swr(cli),
        should_cache=_is_cacheable_envelope,
    )


def get_jw_scheme_detail(
    scheme_id: str,
    chapter: str | None = None,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Fetch chapters, credit requirements, and tables for one personal 培养方案."""
    cleaned_id = _require_identifier(scheme_id, "培养方案")
    cleaned_chapter = (chapter or "").strip()
    cli = runner or get_runner()

    def _compute() -> CampusServiceEnvelope:
        cmd = ["jw", "schemes", "show", cleaned_id]
        if cleaned_chapter:
            cmd.extend(["--chapter", cleaned_chapter])
        res = cli.run(cmd)
        _record_observed_sites(res.payload, res.fetched_at)
        items = _extract_items(res.payload, "jw")
        return res.to_envelope(
            OFFICIAL_PORTAL_URLS["jw"],
            data={
                "id": cleaned_id,
                "chapter": cleaned_chapter or None,
                "item": items[0] if items else None,
            },
        )

    return _JW_TOOLBOX_SWR_CACHE.get_or_compute(
        ("jw_scheme_detail", id(cli), cleaned_id, cleaned_chapter),
        _compute,
        active=should_use_response_swr(cli),
        should_cache=_is_cacheable_envelope,
    )


def get_jw_exams(
    *,
    runner: TongjiCliRunner | None = None,
    force: bool = False,
) -> CampusServiceEnvelope:
    """Fetch personal exam schedule via `tongji jw exams --json`."""
    cli = runner or get_runner()

    def _compute() -> CampusServiceEnvelope:
        res = cli.run(["jw", "exams"], use_cache=not force)
        _record_observed_sites(res.payload, res.fetched_at)
        rows = _extract_block(res.payload, "jw").get("items")
        items = _extract_items(res.payload, "jw")
        envelope = res.to_envelope(OFFICIAL_PORTAL_URLS["jw"], data={"items": items})
        if res.status == "ok" and (not isinstance(rows, list) or len(items) != len(rows)):
            envelope.status = "partial"
        return envelope

    return _JW_TOOLBOX_SWR_CACHE.get_or_compute(
        ("jw_exams", id(cli)),
        _compute,
        active=should_use_response_swr(cli),
        force=force,
        should_cache=_is_cacheable_envelope,
    )


def search_service_guides(
    keyword: str,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Public search across official Tongji one-stop service guides."""
    cleaned = _require_non_empty_keyword(keyword)
    cli = runner or get_runner()
    res = cli.run(["service", "find", cleaned])
    items = _extract_items(res.payload, "service")
    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["service"],
        data={"keyword": cleaned, "items": items},
    )


def search_yourtj_courses(
    keyword: str,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Public browserless search for student-community course ratings on YourTJ."""
    cleaned = _require_non_empty_keyword(keyword)
    cli = runner or get_runner()
    res = cli.run(
        [
            "yourtj",
            "courses",
            "--keyword",
            cleaned,
            "--with-reviews",
            "--sort",
            "rating",
            "--size",
            "10",
        ]
    )
    block = _extract_block(res.payload, "yourtj")
    items = _extract_items(res.payload, "yourtj")
    notice = (
        YOURTJ_COMMUNITY_NOTICE if not res.notice else f"{YOURTJ_COMMUNITY_NOTICE}（{res.notice}）"
    )
    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["yourtj_courses"],
        data={
            "keyword": cleaned,
            "total": block.get("total"),
            "scope": block.get("scope"),
            "items": items,
        },
        notice_override=notice,
    )


def search_yourtj_wiki(
    keyword: str,
    *,
    runner: TongjiCliRunner | None = None,
) -> CampusServiceEnvelope:
    """Public browserless search for student-community campus Wiki pages on YourTJ."""
    cleaned = _require_non_empty_keyword(keyword)
    cli = runner or get_runner()
    res = cli.run(["yourtj", "wiki", "search", cleaned, "--limit", "8"])
    block = _extract_block(res.payload, "yourtj")
    items = _extract_items(res.payload, "yourtj")
    notice = (
        YOURTJ_COMMUNITY_NOTICE if not res.notice else f"{YOURTJ_COMMUNITY_NOTICE}（{res.notice}）"
    )
    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["yourtj_wiki"],
        data={
            "keyword": cleaned,
            "scope": block.get("scope"),
            "items": items,
        },
        notice_override=notice,
    )
