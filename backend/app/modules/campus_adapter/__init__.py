"""DES-12 read-only Tongji campus service adapter package (ADR-004)."""

from app.modules.campus_adapter.router import router
from app.modules.campus_adapter.runner import (
    ALLOWED_WHITELIST,
    BROWSER_LOCK,
    BROWSER_WHITELIST,
    HTTP_WHITELIST,
    CliRunResult,
    CommandNotAllowedError,
    TongjiCliRunner,
    get_runner,
    set_runner,
)
from app.modules.campus_adapter.schemas import (
    OFFICIAL_PORTAL_URLS,
    YOURTJ_COMMUNITY_NOTICE,
    CalendarDayItem,
    CampusServiceEnvelope,
    CampusServiceStatus,
)
from app.modules.campus_adapter.tools import (
    CampusToolTrace,
    route_and_execute_tongji_tools,
)

__all__ = [
    "ALLOWED_WHITELIST",
    "BROWSER_LOCK",
    "BROWSER_WHITELIST",
    "CalendarDayItem",
    "CampusServiceEnvelope",
    "CampusServiceStatus",
    "CampusToolTrace",
    "CliRunResult",
    "CommandNotAllowedError",
    "HTTP_WHITELIST",
    "OFFICIAL_PORTAL_URLS",
    "TongjiCliRunner",
    "YOURTJ_COMMUNITY_NOTICE",
    "get_runner",
    "route_and_execute_tongji_tools",
    "router",
    "set_runner",
]
