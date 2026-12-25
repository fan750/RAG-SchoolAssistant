"""Shared Tongji campus payload, timetable section, campus, and deadline parsers.

Single source of truth imported by `campus_adapter.service`, `campus_adapter.deep_queries`,
and `hud.student_board` so schedule math and CLI envelope extraction are never duplicated.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.modules.campus_adapter.runner import record_site_statuses

CampusName = Literal["四平", "嘉定", "彰武", "沪西", "未知"]
UrgencyLevel = Literal["critical", "high", "medium", "low"]

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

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
    ("彰武", ("彰武", "铁岭", "彰武楼")),
    ("沪西", ("沪西", "真南", "沪西楼", "沪西教学楼", "沪西图书馆", "沪西体育馆", "生乐", "落英")),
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

SECTION_RANGE_RE = re.compile(r"(\d{1,2})\s*[-~至到—－]\s*(\d{1,2})")
SINGLE_SECTION_RE = re.compile(r"(\d{1,2})")
LOCATION_HINT_RE = re.compile(r"(楼|馆|室|中心|校区|场|厅|\d{3})")
TEACHER_LABEL_RE = re.compile(r"(?:教师|老师|任课教师)\s*[:：]\s*([^\s,，;；]+)")


def extract_block(payload: dict[str, Any] | None, key: str) -> dict[str, Any]:
    if not payload:
        return {}
    block = payload.get(key)
    return block if isinstance(block, dict) else {}


def extract_items(payload: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    raw_items = extract_block(payload, key).get("items")
    if not isinstance(raw_items, list):
        return []
    return [item for item in raw_items if isinstance(item, dict)]


def record_observed_sites(payload: dict[str, Any] | None, checked_at: str) -> None:
    if not payload:
        return
    updates: dict[str, str] = {}
    for site_key in ("jw", "canvas", "space", "card", "library"):
        block = payload.get(site_key)
        if isinstance(block, dict) and isinstance(block.get("status"), str):
            updates[site_key] = block["status"]
    if updates:
        record_site_statuses(updates, checked_at=checked_at)


def first_non_empty_str(raw: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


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


def clamp_section(value: int) -> int:
    return max(1, min(12, value))


def section_time_range(start_section: int, end_section: int) -> str:
    s = clamp_section(start_section)
    e = clamp_section(max(start_section, end_section))
    return f"{SECTION_TIMES[s][0]}-{SECTION_TIMES[e][1]}"


def clock_to_minutes(clock: str) -> int:
    hour_str, minute_str = clock.split(":", 1)
    return int(hour_str) * 60 + int(minute_str)


def parse_section_bounds(
    raw: dict[str, Any],
    *,
    default_bounds: tuple[int, int] = (1, 2),
) -> tuple[int, int]:
    raw_start = raw.get("start_section")
    raw_end = raw.get("end_section")
    if isinstance(raw_start, int) and not isinstance(raw_start, bool):
        start = clamp_section(raw_start)
        if isinstance(raw_end, int) and not isinstance(raw_end, bool):
            return start, clamp_section(max(start, raw_end))
        return start, start

    period_text = ""
    for key in ("period", "sections", "section", "slot"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            period_text = val.strip()
            break
        if isinstance(val, int) and not isinstance(val, bool):
            sec = clamp_section(val)
            return sec, sec

    if period_text:
        range_match = SECTION_RANGE_RE.search(period_text)
        if range_match:
            s_val = clamp_section(int(range_match.group(1)))
            e_val = clamp_section(int(range_match.group(2)))
            return (s_val, e_val) if s_val <= e_val else (e_val, s_val)
        single_match = SINGLE_SECTION_RE.search(period_text)
        if single_match:
            sec = clamp_section(int(single_match.group(1)))
            return sec, sec
        if "上午" in period_text:
            return 1, 2
        if "下午" in period_text:
            return 5, 6
        if "晚" in period_text:
            return 9, 10
    return default_bounds


def parse_due_datetime(raw_due: str | None) -> dt.datetime | None:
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
