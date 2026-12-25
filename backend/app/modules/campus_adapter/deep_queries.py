"""DES-12 deep read-only Tongji campus query orchestration (Wave 2).

Provides structured, cockpit-ready digests and life-service aggregators built strictly
on top of the whitelisted read-only `TongjiCliRunner` (ADR-004):
- `build_week_digest`: 7-day Mon-Sun timetable + urgency-bucketed deadlines + free blocks
  + cross-campus commute conflict detection.
- `explore_courses`: browserless YourTJ course ratings merged with YourTJ PK sections.
- `fetch_shuttle_info`: browserless metro shuttle schedules + bounded 6s inter-campus bus
  lookup with graceful fallback.
- `fetch_rooms_info`: campus buildings directory and classroom search.
- `fetch_sports_info`: semester sports venue opening hours (with optional venues fallback).
- `route_deep_tongji_tools`: natural-language deep tool router returning `CampusToolTrace`.

Zero personal `tongji-cli` results are ever persisted to PostgreSQL.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.core.errors import AppError
from app.modules.campus_adapter.runner import (
    CliRunResult,
    SwrMemoCache,
    TongjiCliRunner,
    get_runner,
    is_live_cli_runner,
    read_cached_site_statuses,
    record_site_statuses,
    register_cache_reset_hook,
    should_use_response_swr,
)
from app.modules.campus_adapter.schemas import (
    OFFICIAL_PORTAL_URLS,
    YOURTJ_COMMUNITY_NOTICE,
    CampusServiceEnvelope,
    CampusServiceStatus,
    utc_iso_now,
)
from app.modules.campus_adapter.tools import CampusToolTrace

CampusName = Literal["四平", "嘉定", "彰武", "沪西", "未知"]
UrgencyLevel = Literal["critical", "high", "medium", "low"]

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
BUS_NEXT_TIMEOUT_SECONDS: float = 6.0
DEEP_QUERY_SWR_FRESH_SECONDS: float = 60.0
DEEP_QUERY_SWR_STALE_SECONDS: float = 600.0
MAX_DEEP_TOOLS: int = 3
MAX_TRACE_ITEMS: int = 10

_DEEP_QUERY_SWR_CACHE = SwrMemoCache(
    fresh_ttl_seconds=DEEP_QUERY_SWR_FRESH_SECONDS,
    stale_ttl_seconds=DEEP_QUERY_SWR_STALE_SECONDS,
)


def clear_deep_query_caches() -> None:
    """Clear all in-memory SWR response caches in `deep_queries`."""
    _DEEP_QUERY_SWR_CACHE.clear()


register_cache_reset_hook(clear_deep_query_caches)

ROOMS_PORTAL_URL = "http://classroom.tongji.edu.cn:10010/classroom-info-release/"
SPORTS_PORTAL_URL = "https://sports.tongji.edu.cn/"

WEEKDAY_LABELS: dict[int, str] = {
    1: "周一",
    2: "周二",
    3: "周三",
    4: "周四",
    5: "周五",
    6: "周六",
    7: "周日",
}

# Official Tongji University section schedule (sections 1-11 from YourTJ PK, 12 extrapolated).
SECTION_TIMES: dict[int, tuple[str, str]] = {
    1: ("08:00", "08:45"),
    2: ("08:50", "09:35"),
    3: ("10:00", "10:45"),
    4: ("10:50", "11:35"),
    5: ("13:30", "14:15"),
    6: ("14:20", "15:05"),
    7: ("15:30", "16:15"),
    8: ("16:20", "17:05"),
    9: ("18:30", "19:15"),
    10: ("19:20", "20:05"),
    11: ("20:10", "20:55"),
    12: ("21:00", "21:45"),
}

_DAY_PART_RANGES: tuple[tuple[str, int, int], ...] = (
    ("上午", 1, 4),
    ("下午", 5, 8),
    ("晚间", 9, 12),
)

_CAMPUS_KEYWORDS: tuple[tuple[CampusName, tuple[str, ...]], ...] = (
    (
        "嘉定",
        (
            "嘉定",
            "安亭",
            "曹安",
            "济事楼",
            "济人楼",
            "博楼",
            "广楼",
            "复楼",
            "安楼",
            "智信馆",
            "通达馆",
            "开物馆",
            "宁远馆",
            "德才馆",
            "同心楼",
            "同德楼",
            "友园",
            "嘉三路",
            "风洞",
            "新能源汽车",
        ),
    ),
    (
        "彰武",
        (
            "彰武",
            "铁岭",
            "彰武楼",
        ),
    ),
    (
        "沪西",
        (
            "沪西",
            "真南",
            "沪西楼",
            "沪西教学楼",
            "沪西图书馆",
            "沪西体育馆",
            "生乐",
            "落英",
        ),
    ),
    (
        "四平",
        (
            "四平",
            "南楼",
            "北楼",
            "教学南楼",
            "教学北楼",
            "教学西楼",
            "教学东楼",
            "中法中心",
            "衷和楼",
            "瑞安楼",
            "文远楼",
            "明成楼",
            "建筑城规",
            "逸夫楼",
            "一二九",
            "129",
            "大礼堂",
            "综合楼",
            "南校区",
            "土木大楼",
            "经纬楼",
            "运筹楼",
            "致远楼",
            "中德大楼",
            "海洋楼",
            "工程试验馆",
            "化学馆",
            "物理馆",
            "声学馆",
            "和平楼",
            "旭日楼",
            "攀登楼",
        ),
    ),
)

_CAMPUS_CLI_VALUES: frozenset[str] = frozenset({"四平", "沪北", "嘉定", "沪西", "其他"})

_SECTION_RANGE_RE = re.compile(r"(\d{1,2})\s*[-~至到—－]\s*(\d{1,2})")
_SINGLE_SECTION_RE = re.compile(r"(\d{1,2})")
_COURSE_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,16}$")
_LOCATION_HINT_RE = re.compile(r"(楼|馆|室|中心|校区|场|厅|\d{3})")
_TEACHER_LABEL_RE = re.compile(r"(?:教师|老师|任课教师)\s*[:：]\s*([^\s,，;；]+)")
_SHELL_STRIP_RE = re.compile(r"[;|&`\r\n]+|\$\(")
_QUOTED_PHRASE_RE = re.compile(r"[《「“\"]([^》」”\"]{1,40})[》」”\"]")
_PUNCT_RE = re.compile(r"[？?！!。，,、；;：:（）()\[\]【】\s]+")

_DEEP_STOP_PHRASES: tuple[str, ...] = (
    "请问一下",
    "帮我查一下",
    "帮我看看",
    "麻烦查一下",
    "帮忙查一下",
    "请帮我",
    "帮我查",
    "查一下",
    "搜一下",
    "找一下",
    "请问",
    "想问",
    "想知道",
    "同济大学",
    "同济",
    "有没有",
    "有什么",
    "有哪些",
    "怎么样",
    "好不好",
    "推荐一下",
    "选课建议",
    "选课推荐",
    "课程评价",
    "选什么课",
    "选课",
    "排课",
    "评课",
    "评价",
    "给分",
    "口碑",
    "水课",
    "自习室",
    "空闲教室",
    "空教室",
    "教室",
    "教学楼",
    "自习",
    "可以",
    "哪里",
    "哪间",
    "哪个",
    "现在",
    "今天",
    "这门课",
    "课程",
    "老师",
    "yourtj",
    "YourTJ",
    "YOURTJ",
    "PK",
    "pk",
    "的",
    "吗",
    "呢",
    "吧",
    "啊",
)


def _sanitize_search_arg(raw: str) -> str:
    """Strip shell metacharacters and normalize whitespace for CLI search terms."""
    cleaned = _SHELL_STRIP_RE.sub(" ", raw)
    return " ".join(cleaned.split()).strip()


def _extract_block(payload: dict[str, Any] | None, key: str) -> dict[str, Any]:
    if not payload:
        return {}
    block = payload.get(key)
    return block if isinstance(block, dict) else {}


def _extract_items(payload: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    block = _extract_block(payload, key)
    raw_items = block.get("items")
    if not isinstance(raw_items, list):
        return []
    return [item for item in raw_items if isinstance(item, dict)]


def _record_observed_sites(payload: dict[str, Any] | None, checked_at: str) -> None:
    if not payload:
        return
    updates: dict[str, str] = {}
    for site_key in ("jw", "canvas", "space", "card", "library"):
        block = payload.get(site_key)
        if isinstance(block, dict) and isinstance(block.get("status"), str):
            updates[site_key] = block["status"]
    if updates:
        record_site_statuses(updates, checked_at=checked_at)


def infer_campus(
    location: str | None,
    *,
    explicit_campus: str | None = None,
    extra_text: str | None = None,
) -> CampusName:
    """Infer Tongji campus (`四平/嘉定/彰武/沪西/未知`) from explicit campus or building name."""
    candidates = [
        text.strip()
        for text in (explicit_campus, location, extra_text)
        if isinstance(text, str) and text.strip()
    ]
    for text in candidates:
        for campus, keywords in _CAMPUS_KEYWORDS:
            if any(kw in text for kw in keywords):
                return campus
    return "未知"


def _clamp_section(value: int) -> int:
    return max(1, min(12, value))


def _section_time_range(start_section: int, end_section: int) -> str:
    s = _clamp_section(start_section)
    e = _clamp_section(max(start_section, end_section))
    return f"{SECTION_TIMES[s][0]}-{SECTION_TIMES[e][1]}"


def _clock_to_minutes(clock: str) -> int:
    hour_str, minute_str = clock.split(":", 1)
    return int(hour_str) * 60 + int(minute_str)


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

    return 1, 1


def _first_non_empty_str(raw: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _parse_course_item(raw: dict[str, Any]) -> dict[str, Any]:
    detail_raw = raw.get("detail")
    detail_lines = (
        [line.strip() for line in detail_raw.splitlines() if line.strip()]
        if isinstance(detail_raw, str)
        else []
    )

    name = _first_non_empty_str(raw, ("name", "title", "course_name", "course"))
    if not name and detail_lines:
        name = detail_lines[0]
    if not name:
        name = "未命名课程"

    location = _first_non_empty_str(
        raw, ("location", "locations_as_listed", "room", "classroom", "place")
    )
    if not location and len(detail_lines) >= 2:
        for line in detail_lines[1:]:
            if _LOCATION_HINT_RE.search(line):
                location = line
                break

    teacher = _first_non_empty_str(raw, ("teacher", "instructor", "teacher_name", "lecturer"))
    if not teacher and isinstance(raw.get("teachers"), list):
        teacher_names = [str(t).strip() for t in raw["teachers"] if str(t).strip()]
        teacher = "、".join(teacher_names)
    if not teacher and isinstance(detail_raw, str):
        label_match = _TEACHER_LABEL_RE.search(detail_raw)
        if label_match:
            teacher = label_match.group(1).strip()
        elif len(detail_lines) >= 2:
            for line in detail_lines[1:]:
                if line == location:
                    continue
                if any(hint in line for hint in ("老师", "教授", "讲师", "副教授")):
                    teacher = line
                    break

    explicit_campus = _first_non_empty_str(raw, ("campus",))
    campus = infer_campus(
        location,
        explicit_campus=explicit_campus or None,
        extra_text=detail_raw if isinstance(detail_raw, str) else None,
    )

    start_section, end_section = _parse_section_bounds(raw)
    explicit_time_range = _first_non_empty_str(raw, ("time_range", "time"))
    time_range = explicit_time_range or _section_time_range(start_section, end_section)

    return {
        "name": name,
        "location": location,
        "campus": campus,
        "start_section": start_section,
        "end_section": end_section,
        "time_range": time_range,
        "teacher": teacher or None,
    }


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


def _classify_urgency(
    hours_remaining: float | None,
    *,
    submitted: bool | None,
) -> UrgencyLevel:
    if submitted is True:
        return "low"
    if hours_remaining is None:
        return "low"
    if hours_remaining <= 24.0:
        return "critical"
    if hours_remaining <= 72.0:
        return "high"
    if hours_remaining <= 120.0:
        return "medium"
    return "low"


def _parse_deadline_item(
    raw: dict[str, Any],
    *,
    fallback_date: str,
    ref_now: dt.datetime,
) -> dict[str, Any]:
    title = _first_non_empty_str(raw, ("title", "name", "assignment_name")) or "未命名作业"
    course = _first_non_empty_str(raw, ("course", "course_name", "context_name")) or "未知课程"
    due_raw = _first_non_empty_str(raw, ("due_at", "due", "deadline", "due_as_listed"))
    due_at = due_raw or fallback_date
    submitted_raw = raw.get("submitted")
    submitted: bool | None = submitted_raw if isinstance(submitted_raw, bool) else None

    due_dt = _parse_due_datetime(due_at)
    hours_remaining: float | None = None
    if due_dt is not None:
        hours_remaining = round((due_dt - ref_now).total_seconds() / 3600.0, 1)

    urgency = _classify_urgency(hours_remaining, submitted=submitted)
    url = _first_non_empty_str(raw, ("url", "html_url")) or None

    return {
        "title": title,
        "course": course,
        "due_at": due_at,
        "urgency": urgency,
        "hours_remaining": hours_remaining,
        "submitted": submitted,
        "url": url,
    }


def _compute_free_blocks(courses: list[dict[str, Any]]) -> list[str]:
    occupied: set[int] = set()
    for course in courses:
        start = _clamp_section(int(course["start_section"]))
        end = _clamp_section(int(course["end_section"]))
        occupied.update(range(start, end + 1))

    blocks: list[str] = []
    for part_label, part_start, part_end in _DAY_PART_RANGES:
        run_start: int | None = None
        for sec in range(part_start, part_end + 1):
            if sec not in occupied:
                if run_start is None:
                    run_start = sec
            else:
                if run_start is not None:
                    blocks.append(_format_free_block(part_label, run_start, sec - 1))
                    run_start = None
        if run_start is not None:
            blocks.append(_format_free_block(part_label, run_start, part_end))
    return blocks


def _format_free_block(part_label: str, start_sec: int, end_sec: int) -> str:
    sec_label = f"第{start_sec}节" if start_sec == end_sec else f"第{start_sec}-{end_sec}节"
    return f"{part_label} {sec_label} ({_section_time_range(start_sec, end_sec)})"


def _detect_cross_campus_warning(
    courses: list[dict[str, Any]],
    *,
    date_str: str,
    weekday_label: str,
) -> str | None:
    if len(courses) < 2:
        return None

    sorted_courses = sorted(
        (item for item in courses if str(item["campus"]) != "未知"),
        key=lambda item: (int(item["start_section"]), int(item["end_section"])),
    )
    if len(sorted_courses) < 2:
        return None

    warnings: list[str] = []
    for prev, curr in zip(sorted_courses, sorted_courses[1:], strict=False):
        prev_campus = str(prev["campus"])
        curr_campus = str(curr["campus"])
        if prev_campus == curr_campus:
            continue

        prev_end_sec = _clamp_section(int(prev["end_section"]))
        curr_start_sec = _clamp_section(int(curr["start_section"]))
        gap_minutes = _clock_to_minutes(SECTION_TIMES[curr_start_sec][0]) - _clock_to_minutes(
            SECTION_TIMES[prev_end_sec][1]
        )

        prev_slot = f"第{prev['start_section']}-{prev['end_section']}节"
        curr_slot = f"第{curr['start_section']}-{curr['end_section']}节"
        if gap_minutes <= 120:
            gap_text = f"间隔仅 {max(gap_minutes, 0)} 分钟" if gap_minutes >= 0 else "时间存在重叠"
            warnings.append(
                f"{weekday_label}({date_str}) 跨校区紧凑换场预警："
                f"{prev['name']}({prev_campus}·{prev_slot}) → "
                f"{curr['name']}({curr_campus}·{curr_slot})，{gap_text}，请提前规划校车/地铁通勤"
            )
        else:
            warnings.append(
                f"{weekday_label}({date_str}) 跨校区通勤提醒："
                f"{prev['name']}({prev_campus}·{prev_slot}) → "
                f"{curr['name']}({curr_campus}·{curr_slot})，当日涉及跨校区上课"
            )

    return "；".join(warnings) if warnings else None


def _build_empty_week_digest_data() -> dict[str, Any]:
    return {
        "days": [],
        "urgent_deadlines": [],
        "total_courses": 0,
        "total_deadlines": 0,
        "cross_campus_warnings": [],
    }


def build_week_digest(
    runner: TongjiCliRunner | None = None,
    *,
    now: dt.datetime | None = None,
) -> CampusServiceEnvelope:
    """Compute a clean 7-day Mon-Sun timetable, urgency deadlines, and cross-campus digest."""
    cli = runner or get_runner()
    ref_now = (
        now.astimezone(SHANGHAI_TZ)
        if now is not None and now.tzinfo is not None
        else (now.replace(tzinfo=SHANGHAI_TZ) if now is not None else dt.datetime.now(SHANGHAI_TZ))
    )

    res = cli.run(["week"])
    _record_observed_sites(res.payload, res.fetched_at)

    week_items = _extract_items(res.payload, "week")
    if res.status in ("login_required", "unavailable") and not week_items:
        return res.to_envelope(
            OFFICIAL_PORTAL_URLS["jw"],
            data=_build_empty_week_digest_data(),
        )

    parsed_by_weekday: dict[int, tuple[dt.date, dict[str, Any]]] = {}
    earliest_date: dt.date | None = None
    for row in week_items:
        raw_date = row.get("date")
        if not isinstance(raw_date, str):
            continue
        try:
            day_date = dt.date.fromisoformat(raw_date[:10])
        except ValueError:
            continue
        if earliest_date is None or day_date < earliest_date:
            earliest_date = day_date
        wd = day_date.isoweekday()
        if wd not in parsed_by_weekday:
            parsed_by_weekday[wd] = (day_date, row)

    anchor_date = earliest_date or ref_now.date()
    anchor_monday = anchor_date - dt.timedelta(days=anchor_date.weekday())

    days: list[dict[str, Any]] = []
    all_deadlines: list[dict[str, Any]] = []
    cross_campus_warnings: list[str] = []
    total_courses = 0

    for wd in range(1, 8):
        if wd in parsed_by_weekday:
            day_date, row = parsed_by_weekday[wd]
        else:
            day_date = anchor_monday + dt.timedelta(days=wd - 1)
            row = {}

        date_str = day_date.isoformat()
        weekday_label = WEEKDAY_LABELS[wd]

        raw_classes = row.get("classes")
        if not isinstance(raw_classes, list):
            raw_classes = row.get("courses")
        parsed_courses = [
            _parse_course_item(item)
            for item in (raw_classes if isinstance(raw_classes, list) else [])
            if isinstance(item, dict)
        ]
        parsed_courses.sort(
            key=lambda item: (
                int(item["start_section"]),
                int(item["end_section"]),
                str(item["name"]),
            )
        )
        total_courses += len(parsed_courses)

        raw_deadlines: list[Any] = []
        for field_name in ("assignments", "deadlines", "chaoxing_assignments"):
            candidate = row.get(field_name)
            if isinstance(candidate, list):
                raw_deadlines.extend(candidate)
        parsed_deadlines = [
            _parse_deadline_item(item, fallback_date=date_str, ref_now=ref_now)
            for item in raw_deadlines
            if isinstance(item, dict)
        ]
        parsed_deadlines.sort(
            key=lambda item: (
                item["hours_remaining"] is None,
                float(item["hours_remaining"]) if item["hours_remaining"] is not None else 0.0,
                str(item["title"]),
            )
        )
        all_deadlines.extend(parsed_deadlines)

        free_blocks = _compute_free_blocks(parsed_courses)
        warning = _detect_cross_campus_warning(
            parsed_courses,
            date_str=date_str,
            weekday_label=weekday_label,
        )
        if warning is not None:
            cross_campus_warnings.append(warning)

        days.append(
            {
                "date": date_str,
                "weekday": wd,
                "weekday_label": weekday_label,
                "courses": parsed_courses,
                "deadlines": parsed_deadlines,
                "free_blocks": free_blocks,
                "cross_campus_warning": warning,
            }
        )

    urgent_deadlines = [item for item in all_deadlines if item["urgency"] in ("critical", "high")]
    urgent_deadlines.sort(
        key=lambda item: (
            0 if item["urgency"] == "critical" else 1,
            item["hours_remaining"] is None,
            float(item["hours_remaining"]) if item["hours_remaining"] is not None else 0.0,
            str(item["title"]),
        )
    )

    notice = res.notice
    if res.status == "partial" and not notice:
        jw_status = _extract_block(res.payload, "jw").get("status")
        canvas_status = _extract_block(res.payload, "canvas").get("status")
        missing_sources: list[str] = []
        if jw_status and jw_status not in ("ok", "authenticated"):
            missing_sources.append("教务课表")
        if canvas_status and canvas_status not in ("ok", "authenticated"):
            missing_sources.append("Canvas 作业")
        if missing_sources:
            notice = f"部分来源暂缺或需登录（{'、'.join(missing_sources)}），已展示其余已核实日程。"

    return res.to_envelope(
        OFFICIAL_PORTAL_URLS["jw"],
        data={
            "days": days,
            "urgent_deadlines": urgent_deadlines,
            "total_courses": total_courses,
            "total_deadlines": len(all_deadlines),
            "cross_campus_warnings": cross_campus_warnings,
        },
        notice_override=notice,
    )


def _normalize_yourtj_course(
    item: dict[str, Any],
    pk_by_code: dict[str, dict[str, Any]],
    pk_by_title: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    code = _first_non_empty_str(item, ("code", "course_code"))
    title = _first_non_empty_str(item, ("title", "name", "course_name"))
    pk_match = pk_by_code.get(code) if code else None
    if pk_match is None and title:
        pk_match = pk_by_title.get(title)

    pk_campuses: list[str] = []
    if pk_match is not None:
        raw_campus = pk_match.get("campus")
        if isinstance(raw_campus, list):
            pk_campuses = [str(c) for c in raw_campus if str(c).strip()]
        elif isinstance(raw_campus, str) and raw_campus.strip():
            pk_campuses = [raw_campus.strip()]

    return {
        "id": item.get("id"),
        "code": code,
        "title": title,
        "department": _first_non_empty_str(item, ("department", "faculty")),
        "credit": item.get("credit"),
        "teacher": item.get("teacher"),
        "instructors": item.get("instructors") if isinstance(item.get("instructors"), list) else [],
        "rating_avg": item.get("rating_avg"),
        "review_count": item.get("review_count", 0),
        "recent_terms": (
            item.get("recent_terms") if isinstance(item.get("recent_terms"), list) else []
        ),
        "campus": pk_campuses,
        "course_nature": (
            pk_match.get("course_nature", [])
            if pk_match is not None and isinstance(pk_match.get("course_nature"), list)
            else []
        ),
        "url": _first_non_empty_str(item, ("url",)) or OFFICIAL_PORTAL_URLS["yourtj_courses"],
    }


def _normalize_pk_section(item: dict[str, Any]) -> dict[str, Any]:
    raw_campus = item.get("campus")
    campuses: list[str]
    if isinstance(raw_campus, list):
        campuses = [str(c) for c in raw_campus if str(c).strip()]
    elif isinstance(raw_campus, str) and raw_campus.strip():
        campuses = [raw_campus.strip()]
    else:
        campuses = []

    row: dict[str, Any] = {
        "code": _first_non_empty_str(item, ("code", "course_code")),
        "title": _first_non_empty_str(item, ("title", "name", "course_name")),
        "faculty": _first_non_empty_str(item, ("faculty", "department")),
        "credit": item.get("credit"),
        "course_nature": (
            item.get("course_nature") if isinstance(item.get("course_nature"), list) else []
        ),
        "campus": campuses,
        "source": _first_non_empty_str(item, ("source",)) or OFFICIAL_PORTAL_URLS["yourtj"],
    }
    for extra_key in ("classes", "teachers", "arrangements", "term", "calendar_id"):
        if extra_key in item and item[extra_key] is not None:
            row[extra_key] = item[extra_key]
    return row


def _matches_campus_filter(campuses: list[str], campus_filter: str) -> bool:
    if not campuses:
        return True
    return any(campus_filter in entry for entry in campuses)


def _compute_explore_courses(
    cli: TongjiCliRunner,
    *,
    cleaned: str,
    sem_clean: str | None,
    campus_clean: str | None,
    page_size: int,
) -> CampusServiceEnvelope:
    courses_args: list[str] = [
        "yourtj",
        "courses",
        "--keyword",
        cleaned,
        "--sort",
        "rating",
        "--size",
        str(page_size),
    ]
    if sem_clean and not sem_clean.isdigit():
        courses_args.extend(["--term", sem_clean])

    pk_flag = "--code" if _COURSE_CODE_RE.fullmatch(cleaned) else "--name"
    pk_args: list[str] = ["yourtj", "pk", "search", pk_flag, cleaned]
    if sem_clean and sem_clean.isdigit():
        pk_args.extend(["--term", sem_clean])

    with ThreadPoolExecutor(max_workers=2) as pool:
        courses_future = pool.submit(cli.run, courses_args)
        pk_future = pool.submit(cli.run, pk_args)
        courses_res = courses_future.result()
        pk_res = pk_future.result()

    raw_courses = _extract_items(courses_res.payload, "yourtj")
    raw_pk = _extract_items(pk_res.payload, "yourtj")

    pk_sections = [_normalize_pk_section(item) for item in raw_pk]
    pk_by_code = {row["code"]: row for row in pk_sections if row["code"]}
    pk_by_title = {row["title"]: row for row in pk_sections if row["title"]}
    courses = [_normalize_yourtj_course(item, pk_by_code, pk_by_title) for item in raw_courses]

    if campus_clean is not None:
        courses = [c for c in courses if _matches_campus_filter(c["campus"], campus_clean)]
        pk_sections = [p for p in pk_sections if _matches_campus_filter(p["campus"], campus_clean)]

    courses_ok = courses_res.status in ("ok", "partial")
    pk_ok = pk_res.status in ("ok", "partial")

    status: CampusServiceStatus
    notice: str
    if courses_ok and pk_ok:
        status = "ok"
        notice = YOURTJ_COMMUNITY_NOTICE
    elif courses_ok or pk_ok:
        status = "partial"
        missing = "PK 排课目录" if courses_ok else "YourTJ 课程评价"
        notice = f"{YOURTJ_COMMUNITY_NOTICE}（{missing}暂未返回完整结果，已展示另一路社区数据）"
    elif courses_res.status == "unavailable" and pk_res.status == "unavailable":
        status = "unavailable"
        notice = f"{YOURTJ_COMMUNITY_NOTICE}（当前社区检索服务暂不可达，请稍后重试）"
    else:
        status = "unverified"
        notice = YOURTJ_COMMUNITY_NOTICE

    return CampusServiceEnvelope(
        status=status,
        fetched_at=utc_iso_now(),
        official_portal_url=OFFICIAL_PORTAL_URLS["yourtj_courses"],
        data={
            "query": cleaned,
            "semester": sem_clean,
            "community_notice": YOURTJ_COMMUNITY_NOTICE,
            "courses": courses,
            "pk_sections": pk_sections,
        },
        notice=notice,
    )


def explore_courses(
    runner: TongjiCliRunner | None = None,
    query: str = "",
    semester: str | None = None,
    *,
    campus: str | None = None,
    page_size: int = 12,
) -> CampusServiceEnvelope:
    """Query browserless `yourtj courses` + `yourtj pk search` in parallel with SWR memoization."""
    cleaned = _sanitize_search_arg(query)
    if not cleaned:
        raise AppError(422, "EMPTY_QUERY", "检索关键词不能为空")

    sem_clean = _sanitize_search_arg(semester) if semester else None
    if sem_clean == "":
        sem_clean = None

    campus_clean = _sanitize_search_arg(campus) if campus else None
    if campus_clean == "":
        campus_clean = None

    resolved_page_size = max(1, min(50, page_size))
    cli = runner or get_runner()
    cache_key = (
        "explore_courses",
        id(cli),
        cleaned,
        sem_clean,
        campus_clean,
        resolved_page_size,
    )
    return _DEEP_QUERY_SWR_CACHE.get_or_compute(
        cache_key,
        lambda: _compute_explore_courses(
            cli,
            cleaned=cleaned,
            sem_clean=sem_clean,
            campus_clean=campus_clean,
            page_size=resolved_page_size,
        ),
        active=should_use_response_swr(cli),
    )


def _normalize_shuttle_line(item: dict[str, Any]) -> dict[str, Any]:
    departures = item.get("departures")
    dep_list = [str(t) for t in departures] if isinstance(departures, list) else []
    return {
        "line": _first_non_empty_str(item, ("line",)) or "地铁短驳车",
        "from": _first_non_empty_str(item, ("from", "origin")),
        "to": _first_non_empty_str(item, ("to", "destination")),
        "stop": _first_non_empty_str(item, ("stop", "pickup")),
        "departures": dep_list,
        "schedule": _first_non_empty_str(item, ("schedule",)) or None,
        "date": _first_non_empty_str(item, ("date",)) or None,
        "notes": _first_non_empty_str(item, ("notes",)) or None,
        "source": _first_non_empty_str(item, ("source",)) or OFFICIAL_PORTAL_URLS["bus"],
    }


def _normalize_next_bus(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "line": _first_non_empty_str(item, ("line",)) or "学生定班车",
        "from": _first_non_empty_str(item, ("from", "origin")),
        "to": _first_non_empty_str(item, ("to", "destination")),
        "departure": _first_non_empty_str(item, ("departure", "time")),
        "stop": _first_non_empty_str(item, ("stop",)),
        "schedule": _first_non_empty_str(item, ("schedule",)) or None,
        "source": _first_non_empty_str(item, ("source",)) or OFFICIAL_PORTAL_URLS["bus"],
    }


def _run_bounded_bus_next(
    cli: TongjiCliRunner,
    origin: str,
    destination: str,
) -> CliRunResult:
    cmd = ["bus", "next", "--from", origin, "--to", destination]
    try:
        return cli.run(cmd, timeout_override=BUS_NEXT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return CliRunResult(
            command=(*cmd, "--json"),
            status="unavailable",
            fetched_at=utc_iso_now(),
            payload=None,
            notice="校区间定班车实时班次查询超时（6秒限时）。",
            returncode=None,
        )


def _compute_shuttle_info(
    cli: TongjiCliRunner,
    *,
    skip_bus_next: bool,
) -> CampusServiceEnvelope:
    with ThreadPoolExecutor(max_workers=2) as pool:
        line11_future = pool.submit(cli.run, ["bus", "shuttle", "--line", "11"])
        line14_future = pool.submit(cli.run, ["bus", "shuttle", "--line", "14"])
        line11_res = line11_future.result()
        line14_res = line14_future.result()

    shuttle_lines = [
        _normalize_shuttle_line(item)
        for res in (line11_res, line14_res)
        for item in _extract_items(res.payload, "bus")
    ]
    shuttle_ok = any(res.status in ("ok", "partial") for res in (line11_res, line14_res))

    next_buses: list[dict[str, Any]] = []
    next_degraded_reason: str | None = None

    if skip_bus_next:
        next_degraded_reason = (
            "校区间定班车实时班次需完成同济统一身份认证（1系统/一卡通）后查询，"
            "已优先展示 11/14 号线地铁短驳车公开时刻。"
        )
    else:
        first_next = _run_bounded_bus_next(cli, "嘉定", "四平")
        if first_next.status in ("ok", "partial"):
            next_buses.extend(
                _normalize_next_bus(item) for item in _extract_items(first_next.payload, "bus")
            )
            second_next = _run_bounded_bus_next(cli, "四平", "嘉定")
            if second_next.status in ("ok", "partial"):
                next_buses.extend(
                    _normalize_next_bus(item) for item in _extract_items(second_next.payload, "bus")
                )
            else:
                next_degraded_reason = (
                    second_next.notice
                    or "四平→嘉定方向定班车实时班次暂未核实，已展示嘉定→四平及短驳车时刻。"
                )
        else:
            next_degraded_reason = (
                "校区间定班车实时班次查询超时或暂不可用（6秒限时降级），"
                "已优先展示 11/14 号线地铁短驳车时刻。"
                if first_next.status == "unavailable"
                else (
                    first_next.notice
                    or "校区间定班车班次暂未核实，已优先展示 11/14 号线地铁短驳车时刻。"
                )
            )

    degraded_parts: list[str] = []
    if not shuttle_ok:
        degraded_parts.append("地铁短驳车公开时刻暂不可用")
    if next_degraded_reason is not None:
        degraded_parts.append(next_degraded_reason)
    degraded_notice = "；".join(degraded_parts) if degraded_parts else None

    status: CampusServiceStatus
    if shuttle_ok and next_degraded_reason is None:
        status = "ok"
    elif shuttle_ok or next_buses:
        status = "partial"
    else:
        status = "unavailable"

    return CampusServiceEnvelope(
        status=status,
        fetched_at=utc_iso_now(),
        official_portal_url=OFFICIAL_PORTAL_URLS["bus"],
        data={
            "next_buses": next_buses,
            "shuttle_lines": shuttle_lines,
            "degraded_notice": degraded_notice,
        },
        notice=degraded_notice,
    )


def fetch_shuttle_info(runner: TongjiCliRunner | None = None) -> CampusServiceEnvelope:
    """Fetch browserless metro shuttle schedules + bounded 6s inter-campus next buses."""
    cli = runner or get_runner()

    skip_bus_next = False
    if is_live_cli_runner(cli):
        cached_sites, _checked_at, _is_fresh = read_cached_site_statuses(cli.is_installed())
        if (
            cached_sites.get("jw") != "authenticated"
            and cached_sites.get("card") != "authenticated"
        ):
            skip_bus_next = True

    cache_key = ("shuttle", id(cli), skip_bus_next)
    return _DEEP_QUERY_SWR_CACHE.get_or_compute(
        cache_key,
        lambda: _compute_shuttle_info(cli, skip_bus_next=skip_bus_next),
        active=should_use_response_swr(cli),
    )


def _normalize_building_item(item: dict[str, Any]) -> dict[str, Any]:
    building_name = _first_non_empty_str(item, ("building", "name", "title"))
    campus_raw = _first_non_empty_str(item, ("campus", "campusI18n"))
    return {
        "building": building_name,
        "code": _first_non_empty_str(item, ("code", "id")),
        "campus": campus_raw or infer_campus(building_name),
    }


def _normalize_rooms_from_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        nested_rooms = item.get("rooms")
        if isinstance(nested_rooms, list):
            source = _first_non_empty_str(item, ("source",)) or ROOMS_PORTAL_URL
            for room_entry in nested_rooms:
                if isinstance(room_entry, str) and room_entry.strip():
                    room_name = room_entry.strip()
                    if room_name in seen:
                        continue
                    seen.add(room_name)
                    normalized.append(
                        {
                            "room": room_name,
                            "name": room_name,
                            "building": None,
                            "campus": infer_campus(room_name),
                            "floor": None,
                            "type": None,
                            "status": None,
                            "study_time": None,
                            "source": source,
                        }
                    )
                elif isinstance(room_entry, dict):
                    _append_normalized_room_dict(room_entry, normalized, seen)
            continue
        _append_normalized_room_dict(item, normalized, seen)
    return normalized


def _append_normalized_room_dict(
    item: dict[str, Any],
    dest: list[dict[str, Any]],
    seen: set[str],
) -> None:
    room_name = _first_non_empty_str(item, ("room", "name", "title"))
    if not room_name or room_name in seen:
        return
    seen.add(room_name)
    building_name = _first_non_empty_str(item, ("building", "towerName")) or None
    campus_raw = _first_non_empty_str(item, ("campus",))
    dest.append(
        {
            "room": room_name,
            "name": room_name,
            "id": item.get("id"),
            "building": building_name,
            "campus": campus_raw or infer_campus(room_name, extra_text=building_name),
            "floor": item.get("floor"),
            "type": item.get("type"),
            "status": item.get("status"),
            "study_time": item.get("study_time"),
            "source": _first_non_empty_str(item, ("source",)) or ROOMS_PORTAL_URL,
        }
    )


def _compute_rooms_info(
    cli: TongjiCliRunner,
    *,
    cleaned_q: str,
    cleaned_building: str | None,
) -> CampusServiceEnvelope:
    buildings_args: list[str] = ["rooms", "buildings"]
    if cleaned_building in _CAMPUS_CLI_VALUES:
        buildings_args.extend(["--campus", cleaned_building])

    sub_results: list[CliRunResult] = []
    search_res: CliRunResult | None = None

    if cleaned_q:
        with ThreadPoolExecutor(max_workers=2) as pool:
            b_future = pool.submit(cli.run, buildings_args)
            s_future = pool.submit(cli.run, ["rooms", "search", cleaned_q])
            buildings_res = b_future.result()
            search_res = s_future.result()
        sub_results.extend([buildings_res, search_res])
    else:
        buildings_res = cli.run(buildings_args)
        sub_results.append(buildings_res)

    buildings = [
        _normalize_building_item(item) for item in _extract_items(buildings_res.payload, "rooms")
    ]
    rooms: list[dict[str, Any]] = []
    if search_res is not None:
        rooms.extend(_normalize_rooms_from_items(_extract_items(search_res.payload, "rooms")))

    if cleaned_building and cleaned_building not in _CAMPUS_CLI_VALUES:
        matched_code: str | None = None
        for b_item in buildings:
            if cleaned_building in (b_item["code"], b_item["building"]):
                matched_code = str(b_item["code"]) or None
                break
        if matched_code is not None:
            list_res = cli.run(["rooms", "list", "--building", matched_code])
            sub_results.append(list_res)
            listed_rooms = _normalize_rooms_from_items(_extract_items(list_res.payload, "rooms"))
            if cleaned_q:
                q_lower = cleaned_q.lower()
                listed_rooms = [r for r in listed_rooms if q_lower in str(r["room"]).lower()]
            rooms = _merge_unique_rooms(rooms, listed_rooms)
        elif not cleaned_q:
            fallback_search = cli.run(["rooms", "search", cleaned_building])
            sub_results.append(fallback_search)
            rooms = _merge_unique_rooms(
                rooms,
                _normalize_rooms_from_items(_extract_items(fallback_search.payload, "rooms")),
            )

    succeeded = [res for res in sub_results if res.status in ("ok", "partial")]
    status: CampusServiceStatus
    notice: str | None = None
    if len(succeeded) == len(sub_results):
        status = "ok"
    elif succeeded:
        status = "partial"
        failed_notices = [res.notice for res in sub_results if res not in succeeded and res.notice]
        notice = (
            failed_notices[0]
            if failed_notices
            else "部分教室目录源暂不可用（如开放平台楼栋索引未授权），已展示可用教室结果。"
        )
    else:
        first = sub_results[0]
        status = first.status
        notice = first.notice or "教室信息服务当前不可用，请稍后重试或前往校方教室发布系统。"

    return CampusServiceEnvelope(
        status=status,
        fetched_at=utc_iso_now(),
        official_portal_url=ROOMS_PORTAL_URL,
        data={
            "query": cleaned_q,
            "buildings": buildings,
            "rooms": rooms,
        },
        notice=notice,
    )


def fetch_rooms_info(
    runner: TongjiCliRunner | None = None,
    query: str = "",
    building: str | None = None,
) -> CampusServiceEnvelope:
    """Query public campus buildings directory and/or search classrooms."""
    cli = runner or get_runner()
    cleaned_q = _sanitize_search_arg(query)
    cleaned_building = _sanitize_search_arg(building) if building else None
    if cleaned_building == "":
        cleaned_building = None

    cache_key = ("rooms", id(cli), cleaned_q, cleaned_building)
    return _DEEP_QUERY_SWR_CACHE.get_or_compute(
        cache_key,
        lambda: _compute_rooms_info(cli, cleaned_q=cleaned_q, cleaned_building=cleaned_building),
        active=should_use_response_swr(cli),
    )


def _merge_unique_rooms(
    existing: list[dict[str, Any]],
    additions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    seen = {str(item["room"]) for item in existing}
    merged = list(existing)
    for item in additions:
        name = str(item["room"])
        if name not in seen:
            seen.add(name)
            merged.append(item)
    return merged


def _normalize_sports_venue(item: dict[str, Any]) -> dict[str, Any]:
    title = _first_non_empty_str(item, ("title", "name", "venue")) or "体育场馆"
    campus = _first_non_empty_str(item, ("campus",))
    return {
        "title": title,
        "name": title,
        "campus": campus or "未知校区",
        "campus_short": infer_campus(campus, extra_text=title),
        "type": _first_non_empty_str(item, ("type", "category")) or "体育场馆",
        "hours": _first_non_empty_str(item, ("hours", "open_time", "schedule")),
        "address": _first_non_empty_str(item, ("address",)) or None,
        "url": _first_non_empty_str(item, ("url",)) or SPORTS_PORTAL_URL,
    }


def _compute_sports_info(
    cli: TongjiCliRunner,
    *,
    include_venues: bool,
) -> CampusServiceEnvelope:
    venues_res: CliRunResult | None = None
    if include_venues:
        with ThreadPoolExecutor(max_workers=2) as pool:
            hours_future = pool.submit(cli.run, ["sports", "hours"])
            venues_future = pool.submit(cli.run, ["sports", "venues"])
            hours_res = hours_future.result()
            venues_res = venues_future.result()
    else:
        hours_res = cli.run(["sports", "hours"])

    hours_block = _extract_block(hours_res.payload, "sports")
    hours_items = _extract_items(hours_res.payload, "sports")

    venues_items: list[dict[str, Any]] = []
    if venues_res is not None:
        venues_items = _extract_items(venues_res.payload, "sports")
    elif hours_res.status not in ("ok", "partial") or not hours_items:
        venues_res = cli.run(["sports", "venues"])
        venues_items = _extract_items(venues_res.payload, "sports")

    semester_label = _first_non_empty_str(hours_block, ("semester_label", "semester"))
    if not semester_label and hours_items:
        semester_label = _first_non_empty_str(
            hours_items[0], ("source", "semester_label", "semester")
        )
    if not semester_label:
        semester_label = "当前学期体育场馆开放方案"

    venues = [_normalize_sports_venue(item) for item in hours_items]
    by_title = {str(v["title"]): v for v in venues}
    for raw_venue in venues_items:
        norm = _normalize_sports_venue(raw_venue)
        existing = by_title.get(str(norm["title"]))
        if existing is not None:
            if not existing["address"] and norm["address"]:
                existing["address"] = norm["address"]
            if not existing["hours"] and norm["hours"]:
                existing["hours"] = norm["hours"]
        else:
            venues.append(norm)
            by_title[str(norm["title"])] = norm

    hours_ok = hours_res.status in ("ok", "partial") and bool(hours_items)
    venues_ok = venues_res is not None and venues_res.status in ("ok", "partial")

    status: CampusServiceStatus
    notice: str | None = None
    if hours_ok and (venues_res is None or venues_ok):
        status = "ok"
    elif hours_ok or (venues_ok and venues):
        status = "partial"
        notice = (
            hours_res.notice
            if not hours_ok
            else (venues_res.notice if venues_res is not None else None)
        )
    elif hours_res.status == "ok":
        status = "ok"
    else:
        status = hours_res.status
        notice = (
            hours_res.notice
            or (venues_res.notice if venues_res is not None else None)
            or "体育场馆开放信息暂不可用，请稍后重试或访问同济体育部官网。"
        )

    return CampusServiceEnvelope(
        status=status,
        fetched_at=utc_iso_now(),
        official_portal_url=SPORTS_PORTAL_URL,
        data={
            "semester_label": semester_label,
            "venues": venues,
        },
        notice=notice,
    )


def fetch_sports_info(
    runner: TongjiCliRunner | None = None,
    *,
    include_venues: bool = False,
) -> CampusServiceEnvelope:
    """Fetch official semester sports venue hours, falling back to venue directory if needed."""
    cli = runner or get_runner()
    cache_key = ("sports", id(cli), bool(include_venues))
    return _DEEP_QUERY_SWR_CACHE.get_or_compute(
        cache_key,
        lambda: _compute_sports_info(cli, include_venues=include_venues),
        active=should_use_response_swr(cli),
    )


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in text for kw in keywords)


def _extract_deep_keyword(question: str, fallback: str) -> str:
    quoted = _QUOTED_PHRASE_RE.search(question)
    if quoted:
        phrase = _sanitize_search_arg(quoted.group(1))
        if phrase:
            return phrase[:60]

    cleaned = _sanitize_search_arg(question)
    for phrase in _DEEP_STOP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")
    cleaned = _PUNCT_RE.sub(" ", cleaned).strip()
    tokens = [tok for tok in cleaned.split() if len(tok) >= 2]
    if tokens:
        return " ".join(tokens[:3])[:60]
    compact = cleaned.replace(" ", "")
    return compact[:60] if compact else fallback


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _trace_from_week_digest(env: CampusServiceEnvelope) -> CampusToolTrace:
    data = env.data if isinstance(env.data, dict) else {}
    total_courses = int(data.get("total_courses", 0))
    total_deadlines = int(data.get("total_deadlines", 0))
    urgent_list = _as_dict_list(data.get("urgent_deadlines"))
    raw_warnings = data.get("cross_campus_warnings")
    warnings_list = (
        [str(w) for w in raw_warnings if isinstance(w, str)]
        if isinstance(raw_warnings, list)
        else []
    )
    days_list = _as_dict_list(data.get("days"))

    if env.status == "login_required":
        summary = "需要完成同济统一身份认证后方可查询个人本周课表与作业汇总。"
    elif env.status in ("unavailable", "unverified"):
        summary = env.notice or "本周课表与作业汇总服务暂不可用，请前往 1.tongji.edu.cn 查看。"
    else:
        parts = [f"未来7日共 {total_courses} 节课程、{total_deadlines} 项截止作业"]
        if urgent_list:
            parts.append(f"其中 {len(urgent_list)} 项紧急截止")
        if warnings_list:
            parts.append(f"检测到 {len(warnings_list)} 条跨校区通勤预警：{warnings_list[0]}")
        summary = "；".join(parts) + "。"

    items: list[dict[str, Any]] = []
    for day in days_list:
        courses = _as_dict_list(day.get("courses"))
        deadlines = _as_dict_list(day.get("deadlines"))
        if courses or deadlines or day.get("cross_campus_warning"):
            items.append(
                {
                    "date": day.get("date"),
                    "weekday_label": day.get("weekday_label"),
                    "course_count": len(courses),
                    "deadline_count": len(deadlines),
                    "cross_campus_warning": day.get("cross_campus_warning"),
                }
            )
    return CampusToolTrace(
        tool_name="week_digest",
        source_kind="official_tongji",
        status=env.status,
        summary_text=summary,
        official_url=env.official_portal_url,
        fetched_at=env.fetched_at,
        items=items[:MAX_TRACE_ITEMS],
    )


def _trace_from_courses_explore(env: CampusServiceEnvelope) -> CampusToolTrace:
    data = env.data if isinstance(env.data, dict) else {}
    courses = _as_dict_list(data.get("courses"))
    pk_sections = _as_dict_list(data.get("pk_sections"))

    if env.status in ("unavailable", "unverified"):
        summary = f"[学生社区参考 · YourTJ] {env.notice or YOURTJ_COMMUNITY_NOTICE}"
    elif not courses and not pk_sections:
        summary = (
            f"[学生社区参考 · YourTJ] 未检索到与“{data.get('query', '')}”匹配的课程评价或排课记录"
            f"（{YOURTJ_COMMUNITY_NOTICE}）。"
        )
    else:
        top_labels: list[str] = []
        for course in courses[:3]:
            rating = course.get("rating_avg")
            rating_str = f"评分 {rating}" if rating is not None else "暂无评分"
            top_labels.append(f"{course.get('title', '')}({rating_str})")
        preview = "；".join(top_labels) if top_labels else f"命中 {len(pk_sections)} 门 PK 排课"
        summary = (
            f"[学生社区参考 · YourTJ] 查到 {len(courses)} 门评课与 {len(pk_sections)} 门排课："
            f"{preview}（{YOURTJ_COMMUNITY_NOTICE}）"
        )

    combined_items = courses[:6] + pk_sections[:4]
    return CampusToolTrace(
        tool_name="courses_explore",
        source_kind="community_yourtj",
        status=env.status,
        summary_text=summary,
        official_url=env.official_portal_url,
        fetched_at=env.fetched_at,
        items=combined_items[:MAX_TRACE_ITEMS],
    )


def _trace_from_shuttle(env: CampusServiceEnvelope) -> CampusToolTrace:
    data = env.data if isinstance(env.data, dict) else {}
    next_buses = _as_dict_list(data.get("next_buses"))
    shuttle_lines = _as_dict_list(data.get("shuttle_lines"))
    degraded_notice = data.get("degraded_notice")

    parts: list[str] = []
    if next_buses:
        bus_previews = [
            f"{b.get('from', '')}→{b.get('to', '')} {b.get('departure', '')}"
            for b in next_buses[:2]
        ]
        parts.append("下一班校车：" + "；".join(bus_previews))
    if shuttle_lines:
        parts.append(f"地铁短驳车共 {len(shuttle_lines)} 条方向时刻")
    if isinstance(degraded_notice, str) and degraded_notice:
        parts.append(degraded_notice)
    summary = "；".join(parts) if parts else "班车与短驳车服务当前暂不可用。"

    combined = next_buses + shuttle_lines
    return CampusToolTrace(
        tool_name="life_shuttle",
        source_kind="official_tongji",
        status=env.status,
        summary_text=summary,
        official_url=env.official_portal_url,
        fetched_at=env.fetched_at,
        items=combined[:MAX_TRACE_ITEMS],
    )


def _trace_from_rooms(env: CampusServiceEnvelope) -> CampusToolTrace:
    data = env.data if isinstance(env.data, dict) else {}
    rooms = _as_dict_list(data.get("rooms"))
    buildings = _as_dict_list(data.get("buildings"))

    if env.status in ("unavailable", "unverified") and not rooms and not buildings:
        summary = env.notice or "教室与教学楼公开查询暂不可用。"
    elif rooms:
        room_names = [str(r.get("room", "")) for r in rooms[:5]]
        summary = f"共匹配 {len(rooms)} 间教室：{'、'.join(room_names)}"
    elif buildings:
        b_names = [str(b.get("building", "")) for b in buildings[:5]]
        summary = f"共获取 {len(buildings)} 栋教学楼：{'、'.join(b_names)}"
    else:
        summary = "本次查询成功，但当前条件下未匹配到教室或教学楼记录。"

    items = rooms or buildings
    return CampusToolTrace(
        tool_name="life_rooms",
        source_kind="official_tongji",
        status=env.status,
        summary_text=summary,
        official_url=env.official_portal_url,
        fetched_at=env.fetched_at,
        items=items[:MAX_TRACE_ITEMS],
    )


def _trace_from_sports(env: CampusServiceEnvelope, question: str) -> CampusToolTrace:
    data = env.data if isinstance(env.data, dict) else {}
    semester_label = str(data.get("semester_label") or "当前学期体育场馆开放方案")
    venues = _as_dict_list(data.get("venues"))

    sports_hints = (
        "四平",
        "嘉定",
        "沪西",
        "彰武",
        "游泳",
        "羽毛球",
        "网球",
        "篮球",
        "攀岩",
        "健身",
        "乒乓球",
        "田径",
    )
    matched = [
        v
        for v in venues
        if any(
            hint in question
            and (hint in str(v.get("campus", "")) or hint in str(v.get("title", "")))
            for hint in sports_hints
        )
    ]
    selected = matched if matched else venues

    if env.status in ("unavailable", "unverified") and not selected:
        summary = env.notice or "体育场馆开放信息暂不可用。"
    elif selected:
        previews = [
            f"{v.get('title', '')}({v.get('campus', '')}: {v.get('hours', '')})"
            for v in selected[:4]
        ]
        summary = f"{semester_label}，共 {len(selected)} 个场馆：{'；'.join(previews)}"
    else:
        summary = f"{semester_label}，当前返回 0 个场馆记录。"

    return CampusToolTrace(
        tool_name="life_sports",
        source_kind="official_tongji",
        status=env.status,
        summary_text=summary,
        official_url=env.official_portal_url,
        fetched_at=env.fetched_at,
        items=selected[:MAX_TRACE_ITEMS],
    )


def route_deep_tongji_tools(
    question: str,
    include_personal: bool = False,
    runner: TongjiCliRunner | None = None,
) -> list[CampusToolTrace]:
    """Route deep Tongji campus intents to whitelisted read-only deep query helpers."""
    q = question.strip()
    if not q:
        return []

    q_lower = q.lower()
    cli = runner or get_runner()
    traces: list[CampusToolTrace] = []

    # 1. Weekly digest & cross-campus schedule check (personal, gated on include_personal)
    if include_personal and _contains_any(
        q,
        (
            "这周课表",
            "本周课表",
            "周课表",
            "一周课表",
            "未来七天",
            "未来7天",
            "跨校区",
            "本周作业",
            "这周作业",
            "这周安排",
            "本周安排",
            "7日截止",
            "七日截止",
        ),
    ):
        traces.append(_trace_from_week_digest(build_week_digest(cli)))

    # 2. Course selection, PK timetable catalog, ratings & reviews (public community)
    if len(traces) < MAX_DEEP_TOOLS and _contains_any(
        q_lower,
        ("选课", "排课", "pk", "给分", "水课", "评课", "课程评价", "选什么课", "通识课"),
    ):
        kw = _extract_deep_keyword(q, fallback="软件工程")
        traces.append(_trace_from_courses_explore(explore_courses(cli, query=kw)))

    # 3. Inter-campus bus & metro shuttle (public + 6s bounded fallback)
    if len(traces) < MAX_DEEP_TOOLS and _contains_any(
        q_lower,
        (
            "班车",
            "校车",
            "短驳",
            "11号线",
            "14号线",
            "封浜",
            "汽车城",
            "shuttle",
            "嘉定到四平",
            "四平到嘉定",
        ),
    ):
        traces.append(_trace_from_shuttle(fetch_shuttle_info(cli)))

    # 4. Empty rooms / study rooms / teaching buildings (public)
    if len(traces) < MAX_DEEP_TOOLS and _contains_any(
        q,
        ("自习室", "空教室", "空闲教室", "教室", "教学楼"),
    ):
        room_kw = _extract_deep_keyword(q, fallback="")
        campus_candidate = room_kw.removesuffix("校区")
        room_building = campus_candidate if campus_candidate in _CAMPUS_CLI_VALUES else None
        room_query = "" if room_building is not None else room_kw
        traces.append(
            _trace_from_rooms(fetch_rooms_info(cli, query=room_query, building=room_building))
        )

    # 5. Sports venues & opening hours (public)
    if len(traces) < MAX_DEEP_TOOLS and _contains_any(
        q_lower,
        (
            "体育馆",
            "运动场",
            "体育场",
            "体育场馆",
            "健身房",
            "游泳馆",
            "羽毛球",
            "网球",
            "篮球场",
            "攀岩",
            "sports",
        ),
    ):
        traces.append(_trace_from_sports(fetch_sports_info(cli), q))

    return traces
