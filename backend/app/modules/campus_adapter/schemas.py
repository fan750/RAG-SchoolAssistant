"""Pydantic schemas and official portal metadata for DES-12 Campus Adapter."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel

CampusServiceStatus = Literal[
    "ok",
    "partial",
    "unverified",
    "login_required",
    "unavailable",
]

DayTypeCode = Literal[
    "workday",
    "weekend",
    "holiday",
    "adjusted_workday",
]

YOURTJ_COMMUNITY_NOTICE = (
    "数据源自 YourTJ 学生社区 f.yourtj.de，仅供选课与生活参考，非同济大学官方教务结论"
)

OFFICIAL_PORTAL_URLS: dict[str, str] = {
    "overview": "https://1.tongji.edu.cn/",
    "iam": "https://iam.tongji.edu.cn/",
    "jw": "https://1.tongji.edu.cn/workbench",
    "canvas": "https://canvas.tongji.edu.cn/courses",
    "calendar": "https://1.tongji.edu.cn/",
    "library": "https://www.lib.tongji.edu.cn/",
    "space": "https://space.tongji.edu.cn/",
    "card": "https://yikatong.tongji.edu.cn/",
    "clinic": "https://hospital.tongji.edu.cn/",
    "bus": "https://1.tongji.edu.cn/",
    "notices": "https://www.tongji.edu.cn/",
    "service": "https://all.tongji.edu.cn/",
    "yourtj": "https://f.yourtj.de/",
    "yourtj_courses": "https://f.yourtj.de/courses",
    "yourtj_wiki": "https://f.yourtj.de/wiki",
}


def utc_iso_now() -> str:
    """Return an ISO 8601 UTC timestamp string with trailing Z."""
    return dt.datetime.now(dt.UTC).isoformat().replace("+00:00", "Z")


class CampusServiceEnvelope(BaseModel):
    """Unified DES-12 read-only campus service response envelope matching OpenAPI v0.1."""

    status: CampusServiceStatus
    fetched_at: str
    official_portal_url: str
    data: dict[str, Any] | list[Any] | None = None
    notice: str | None = None


class CalendarDayItem(BaseModel):
    """School calendar day entry matching OpenAPI CalendarDayItem plus semester/week labels."""

    date: str
    day_type: DayTypeCode
    label: str
    semester: str | None = None
    week: int | None = None
    term_week: int | None = None
    source: str
