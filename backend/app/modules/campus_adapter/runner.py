"""Strict read-only tongji-cli runner with browser lock, SWR L1 cache, and circuit breaker.

Enforces ADR-004:
- Only whitelisted read-only subcommands execute with `shell=False`.
- Write / submit / withdraw / reserve / apply / send / renew commands are strictly rejected.
- Browser-backed commands serialize on a module-level threading lock to avoid Chrome SingletonLock
  collisions on the shared persistent profile.
- Browserless HTTP commands execute concurrently and use an in-memory SWR L1 cache
  (300s fresh / 1800s stale-while-revalidate with deduplicated background refresh).
- Non-interactive read commands that time out or return `unavailable` enter a 90s negative
  circuit-breaker cache in live mode (never applied to interactive `login` or `status`).
- Passwords, raw cookies, and sensitive tokens are never logged or returned in error notices.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.privacy import sanitize_question
from app.modules.campus_adapter.schemas import (
    CampusServiceEnvelope,
    CampusServiceStatus,
    utc_iso_now,
)

logger = logging.getLogger(__name__)

_ORIG_SUBPROCESS_RUN = subprocess.run

_BACKEND_DIR = Path(__file__).resolve().parents[3]
BUNDLED_TONGJI_BIN = _BACKEND_DIR / "bin" / "tongji"
_VENDOR_DIR = _BACKEND_DIR / "vendor"
_NO_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HTTP_TIMEOUT_SECONDS: float = 12.0
FAST_HTTP_TIMEOUT_SECONDS: float = 8.0
DORM_BROWSER_TIMEOUT_SECONDS: float = 25.0
BROWSER_TIMEOUT_SECONDS: float = 45.0
BOARD_SYNC_TIMEOUT_SECONDS: float = 75.0
LOGIN_TIMEOUT_SECONDS: float = 180.0
DEFAULT_HTTP_CACHE_TTL_SECONDS: float = 300.0
MIN_HTTP_CACHE_TTL_SECONDS: float = 60.0
MAX_HTTP_CACHE_TTL_SECONDS: float = 300.0
SWR_STALE_TTL_SECONDS: float = 1800.0
NEGATIVE_CACHE_TTL_SECONDS: float = 90.0

_NEVER_NEGATIVE_CACHE_PREFIXES: frozenset[tuple[str, ...]] = frozenset({("login",), ("status",)})

BROWSER_WHITELIST: frozenset[tuple[str, ...]] = frozenset(
    {
        ("status",),
        ("login",),
        ("board-sync",),
        ("today",),
        ("week",),
        ("jw", "timetable"),
        ("jw", "grades"),
        ("jw", "credits"),
        ("jw", "notices"),
        ("jw", "schemes"),
        ("jw", "exams"),
        ("canvas", "assignments"),
        ("canvas", "assignment"),
        ("canvas", "courses"),
        ("library", "loans"),
        ("library", "seats"),
        ("card", "balance"),
        ("bus", "next"),
    }
)

HTTP_WHITELIST: frozenset[tuple[str, ...]] = frozenset(
    {
        ("bus", "shuttle"),
        ("calendar", "week"),
        ("calendar", "range"),
        ("calendar", "terms"),
        ("dorm", "electricity"),
        ("dorm", "guide"),
        ("dorm", "locations"),
        ("dorm", "water"),
        ("library", "hours"),
        ("library", "search"),
        ("clinic", "guide"),
        ("clinic", "hours"),
        ("notices", "list"),
        ("notices", "search"),
        ("rooms", "buildings"),
        ("rooms", "search"),
        ("rooms", "status"),
        ("rooms", "list"),
        ("service", "find"),
        ("sports", "hours"),
        ("sports", "venues"),
        ("yourtj", "courses"),
        ("yourtj", "course"),
        ("yourtj", "pk"),
        ("yourtj", "topics"),
        ("yourtj", "wiki"),
        ("yourtj", "search"),
    }
)

ALLOWED_WHITELIST: frozenset[tuple[str, ...]] = BROWSER_WHITELIST | HTTP_WHITELIST

_ALLOWED_NESTED_SUBCOMMANDS: dict[tuple[str, ...], frozenset[str]] = {
    ("jw", "notices"): frozenset({"list", "show"}),
    ("jw", "schemes"): frozenset({"list", "show"}),
    ("library", "seats"): frozenset({"availability", "list"}),
    ("yourtj", "course"): frozenset({"show", "reviews"}),
    ("yourtj", "pk"): frozenset(
        {
            "terms",
            "campuses",
            "faculties",
            "section-times",
            "majors",
            "search",
            "major",
            "slot",
            "detail",
        }
    ),
    ("yourtj", "wiki"): frozenset({"home", "tree", "search", "show"}),
}

_FORBIDDEN_FLAGS: frozenset[str] = frozenset(
    {
        "--apply",
        "--submit",
        "--withdraw",
        "--reserve",
        "--renew",
        "--send",
        "--output",
        "-o",
        "--file",
        "--export",
        "--import",
        "--delete",
        "--password",
        "--passwd",
        "-p",
        "--cookie",
        "--token",
    }
)

_SHELL_METACHAR_TOKENS: tuple[str, ...] = (";", "|", "&", "`", "$(", "\n", "\r")

_ALLOWED_STATUS_SITES: frozenset[str] = frozenset(
    {
        "all",
        "jw",
        "canvas",
        "service",
        "library",
        "space",
        "card",
        "stadium",
        "media",
        "yourtj",
    }
)

_BOARD_SITES = ("jw", "canvas", "card")

_ALLOWED_FLAGS_BY_PREFIX: dict[tuple[str, ...], frozenset[str]] = {
    ("board-sync",): frozenset({"--week", "--site"}),
    ("calendar", "terms"): frozenset({"--year"}),
    ("today",): frozenset(),
    ("week",): frozenset(),
    ("yourtj", "topics"): frozenset({"--sort", "--category", "--page"}),
    ("dorm", "locations"): frozenset({"--campus", "--building", "--floor"}),
    ("dorm", "electricity"): frozenset({"--meter"}),
    ("dorm", "water"): frozenset({"--meter"}),
    ("dorm", "guide"): frozenset(),
}

_SENSITIVE_TEXT_RE = re.compile(
    r"(?i)(cookie|set-cookie|authorization|password|passwd|pwd|token|jsessionid|sessionid)"
    r"\s*[:=]\s*[^\s,;\"']+"
)

# Module-level Chrome profile serialization lock (ADR-004 / SingletonLock guard).
BROWSER_LOCK = threading.Lock()
_BROWSER_QUEUE = threading.Condition()
_PENDING_LOGINS = 0
_CACHE_LOCK = threading.Lock()
_SITE_STATUS_LOCK = threading.Lock()
_CACHE_RESET_HOOKS_LOCK = threading.Lock()
_CACHE_RESET_HOOKS: list[Callable[[], None]] = []


class _LoginCancelled(Exception):
    pass


@contextmanager
def _browser_turn(login: bool, cancel_event: threading.Event | None) -> Iterator[None]:
    """Let login take the next free turn without interrupting an active profile."""
    global _PENDING_LOGINS
    with _BROWSER_QUEUE:
        if login:
            _PENDING_LOGINS += 1
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise _LoginCancelled
                if (login or not _PENDING_LOGINS) and BROWSER_LOCK.acquire(blocking=False):
                    break
                _BROWSER_QUEUE.wait(timeout=0.1)
        finally:
            if login:
                _PENDING_LOGINS -= 1
    try:
        yield
    finally:
        with _BROWSER_QUEUE:
            BROWSER_LOCK.release()
            _BROWSER_QUEUE.notify_all()


def is_live_subprocess() -> bool:
    """Return True when `subprocess.run` is the unpatched stdlib implementation."""
    return subprocess.run is _ORIG_SUBPROCESS_RUN


def register_cache_reset_hook(hook: Callable[[], None]) -> None:
    """Register a cache-clearing callback invoked by `clear_cache()` and `reset_runner()`."""
    with _CACHE_RESET_HOOKS_LOCK:
        if hook not in _CACHE_RESET_HOOKS:
            _CACHE_RESET_HOOKS.append(hook)


def _invoke_cache_reset_hooks() -> None:
    with _CACHE_RESET_HOOKS_LOCK:
        hooks = list(_CACHE_RESET_HOOKS)
    for hook in hooks:
        try:
            hook()
        except Exception:
            logger.debug("campus adapter cache reset hook raised", exc_info=True)


CORE_SITE_KEYS: tuple[str, ...] = ("jw", "canvas", "space", "card")
STATUS_PROBE_CACHE_TTL_SECONDS: float = 300.0
_TRANSIENT_SITE_STATES: frozenset[str] = frozenset(
    {"unverified", "unavailable", "unknown", "unreachable"}
)


@dataclass(slots=True)
class _SiteStatusCache:
    sites: dict[str, str]
    checked_at: str
    expires_at: float


_SITE_STATUS_CACHE: _SiteStatusCache | None = None


def default_site_statuses(cli_installed: bool) -> dict[str, str]:
    """Return baseline Tongji site statuses when no probe has been executed yet."""
    state = "unverified" if cli_installed else "unavailable"
    return {site: state for site in CORE_SITE_KEYS}


def reset_site_status_cache() -> None:
    """Clear the shared in-memory Tongji site status cache."""
    global _SITE_STATUS_CACHE
    with _SITE_STATUS_LOCK:
        _SITE_STATUS_CACHE = None


def record_site_statuses(
    updates: dict[str, str],
    *,
    checked_at: str | None = None,
    ttl_seconds: float = STATUS_PROBE_CACHE_TTL_SECONDS,
    allow_transient_downgrade: bool = False,
) -> tuple[dict[str, str], str]:
    """Merge observed Tongji site statuses into the shared status cache.

    Transient failures (`unverified`, `unavailable`, `unreachable`, `unknown`) never
    clobber an already-verified `authenticated` site unless `allow_transient_downgrade=True`.
    Explicit `login_required` always transitions the site out of `authenticated`.
    """
    global _SITE_STATUS_CACHE
    ts = checked_at or utc_iso_now()
    now_mono = time.monotonic()
    with _SITE_STATUS_LOCK:
        merged = (
            dict(_SITE_STATUS_CACHE.sites)
            if _SITE_STATUS_CACHE is not None
            else {site: "unverified" for site in CORE_SITE_KEYS}
        )
        for site, state in updates.items():
            if (
                not allow_transient_downgrade
                and merged.get(site) == "authenticated"
                and state in _TRANSIENT_SITE_STATES
            ):
                continue
            merged[site] = state
        for core_site in CORE_SITE_KEYS:
            merged.setdefault(core_site, "unverified")
        _SITE_STATUS_CACHE = _SiteStatusCache(
            sites=merged,
            checked_at=ts,
            expires_at=now_mono + ttl_seconds,
        )
        return dict(merged), ts


def read_cached_site_statuses(cli_installed: bool) -> tuple[dict[str, str], str, bool]:
    """Return `(sites, checked_at, is_fresh)` without invoking any subprocess."""
    now_mono = time.monotonic()
    with _SITE_STATUS_LOCK:
        if _SITE_STATUS_CACHE is None:
            return default_site_statuses(cli_installed), utc_iso_now(), False
        sites = dict(_SITE_STATUS_CACHE.sites)
        for core_site in CORE_SITE_KEYS:
            sites.setdefault(core_site, "unverified" if cli_installed else "unavailable")
        return sites, _SITE_STATUS_CACHE.checked_at, now_mono < _SITE_STATUS_CACHE.expires_at


class CommandNotAllowedError(ValueError):
    """Raised when a caller attempts to run a non-whitelisted or mutating tongji-cli command."""


@dataclass(frozen=True, slots=True)
class CliRunResult:
    """Normalized execution output from a single whitelisted tongji-cli invocation."""

    command: tuple[str, ...]
    status: CampusServiceStatus
    fetched_at: str
    payload: dict[str, Any] | None
    notice: str | None = None
    returncode: int | None = None
    cached: bool = False

    def to_envelope(
        self,
        official_portal_url: str,
        *,
        data: dict[str, Any] | list[Any] | None = None,
        notice_override: str | None = None,
    ) -> CampusServiceEnvelope:
        resolved_data = self.payload if data is None else data
        resolved_notice = notice_override if notice_override is not None else self.notice
        return CampusServiceEnvelope(
            status=self.status,
            fetched_at=self.fetched_at,
            official_portal_url=official_portal_url,
            data=resolved_data,
            notice=resolved_notice,
        )


@dataclass(slots=True)
class _CacheEntry:
    fresh_until: float
    stale_until: float
    result: CliRunResult


@dataclass(slots=True)
class _NegativeCacheEntry:
    expires_at: float
    result: CliRunResult


@dataclass(slots=True)
class _SwrEntry:
    fresh_until: float
    stale_until: float
    value: CampusServiceEnvelope


class SwrMemoCache:
    """Thread-safe bounded in-memory Stale-While-Revalidate cache for campus envelopes."""

    def __init__(
        self,
        *,
        fresh_ttl_seconds: float = 60.0,
        stale_ttl_seconds: float = 600.0,
        max_entries: int = 256,
    ) -> None:
        self._fresh_ttl = fresh_ttl_seconds
        self._stale_ttl = max(fresh_ttl_seconds, stale_ttl_seconds)
        self._max_entries = max(1, max_entries)
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[Any, ...], _SwrEntry] = OrderedDict()
        self._inflight: set[tuple[Any, ...]] = set()
        self._epoch: int = 0

    def clear(self) -> None:
        with self._lock:
            self._epoch += 1
            self._entries.clear()
            self._inflight.clear()

    def peek(self, key: tuple[Any, ...]) -> CampusServiceEnvelope | None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and now < entry.stale_until:
                self._entries.move_to_end(key)
                return entry.value
            return None

    def get_or_compute(
        self,
        key: tuple[Any, ...],
        compute: Callable[[], CampusServiceEnvelope],
        *,
        active: bool,
        force: bool = False,
        should_cache: Callable[[CampusServiceEnvelope], bool] | None = None,
    ) -> CampusServiceEnvelope:
        if not active:
            return compute()

        now = time.monotonic()
        should_refresh = False
        refresh_epoch = 0
        with self._lock:
            entry = None if force else self._entries.get(key)
            if entry is not None:
                if now < entry.fresh_until:
                    self._entries.move_to_end(key)
                    return entry.value
                if now < entry.stale_until:
                    self._entries.move_to_end(key)
                    if key not in self._inflight:
                        self._inflight.add(key)
                        should_refresh = True
                        refresh_epoch = self._epoch
                    stale_value: CampusServiceEnvelope | None = entry.value
                else:
                    self._entries.pop(key, None)
                    stale_value = None
            else:
                stale_value = None
            compute_epoch = self._epoch

        if stale_value is not None:
            if should_refresh:
                self._spawn_refresh(key, compute, refresh_epoch, should_cache)
            return stale_value

        value = compute()
        if should_cache is None or should_cache(value):
            self._store(key, value, compute_epoch)
        return value

    def _store(
        self,
        key: tuple[Any, ...],
        value: CampusServiceEnvelope,
        expected_epoch: int,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            if self._epoch != expected_epoch:
                return
            self._entries[key] = _SwrEntry(
                fresh_until=now + self._fresh_ttl,
                stale_until=now + self._stale_ttl,
                value=value,
            )
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def _spawn_refresh(
        self,
        key: tuple[Any, ...],
        compute: Callable[[], CampusServiceEnvelope],
        expected_epoch: int,
        should_cache: Callable[[CampusServiceEnvelope], bool] | None = None,
    ) -> None:
        try:
            worker = threading.Thread(
                target=self._run_refresh,
                args=(key, compute, expected_epoch, should_cache),
                name="campus-swr-memo-refresh",
                daemon=True,
            )
            worker.start()
        except Exception:
            with self._lock:
                self._inflight.discard(key)
            logger.debug("failed to spawn SWR memo refresh thread", exc_info=True)

    def _run_refresh(
        self,
        key: tuple[Any, ...],
        compute: Callable[[], CampusServiceEnvelope],
        expected_epoch: int,
        should_cache: Callable[[CampusServiceEnvelope], bool] | None = None,
    ) -> None:
        try:
            refreshed = compute()
        except Exception:
            logger.debug("SWR memo background refresh raised", exc_info=True)
            with self._lock:
                self._inflight.discard(key)
            return

        now = time.monotonic()
        with self._lock:
            self._inflight.discard(key)
            if self._epoch != expected_epoch:
                return
            if should_cache is not None and not should_cache(refreshed):
                self._entries.pop(key, None)
                return
            self._entries[key] = _SwrEntry(
                fresh_until=now + self._fresh_ttl,
                stale_until=now + self._stale_ttl,
                value=refreshed,
            )
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)


def _as_cached_result(orig: CliRunResult) -> CliRunResult:
    return CliRunResult(
        command=orig.command,
        status=orig.status,
        fetched_at=orig.fetched_at,
        payload=orig.payload,
        notice=orig.notice,
        returncode=orig.returncode,
        cached=True,
    )


def redact_sensitive_text(raw: str) -> str:
    """Strip credentials, cookies, tokens, phones, and campus IDs before logging or surfacing."""
    redacted = _SENSITIVE_TEXT_RE.sub(r"\1=[REDACTED]", raw)
    return sanitize_question(redacted).sanitized_text


def classify_whitelisted_command(args: Sequence[str]) -> tuple[tuple[str, ...], bool]:
    """Validate read-only whitelist membership and return `(prefix, is_browser)`.

    Raises `CommandNotAllowedError` for any command outside the read-only whitelist,
    any disallowed nested subcommand (e.g. `library seats reserve`), or any write flag.
    """
    if not args:
        raise CommandNotAllowedError("空命令不被允许执行")

    cleaned: list[str] = []
    for token in args:
        if not isinstance(token, str) or not token or "\x00" in token:
            raise CommandNotAllowedError("命令参数包含非法空字符或非字符串")
        if any(meta in token for meta in _SHELL_METACHAR_TOKENS):
            raise CommandNotAllowedError("命令参数包含禁止的 Shell 元字符")
        if token != "--json":
            cleaned.append(token)

    if not cleaned:
        raise CommandNotAllowedError("缺少 tongji 子命令")

    prefix: tuple[str, ...] | None = None
    if len(cleaned) >= 2 and (cleaned[0], cleaned[1]) in ALLOWED_WHITELIST:
        prefix = (cleaned[0], cleaned[1])
    elif (cleaned[0],) in ALLOWED_WHITELIST:
        prefix = (cleaned[0],)

    if prefix is None:
        attempted = " ".join(cleaned[:2])
        raise CommandNotAllowedError(f"命令不在只读白名单中: {attempted}")

    if prefix == ("canvas", "assignment"):
        if not (
            len(cleaned) == 6
            and cleaned[2] == "show"
            and cleaned[4] == "--course"
            and re.fullmatch(r"[1-9][0-9]*", cleaned[3])
            and re.fullmatch(r"[1-9][0-9]*", cleaned[5])
        ):
            raise CommandNotAllowedError("仅支持按作业和课程编号查看 Canvas 作业详情")
        return prefix, True

    allowed_nested = _ALLOWED_NESTED_SUBCOMMANDS.get(prefix)
    if allowed_nested is not None:
        if len(cleaned) < 3 or cleaned[2] not in allowed_nested:
            attempted = " ".join(cleaned[:3])
            raise CommandNotAllowedError(f"子操作不在只读白名单中: {attempted}")

    allowed_prefix_flags = _ALLOWED_FLAGS_BY_PREFIX.get(prefix)
    for idx, token in enumerate(cleaned):
        if token.startswith("-"):
            flag_name = token.split("=", 1)[0].lower()
            if flag_name in _FORBIDDEN_FLAGS or flag_name.startswith("--include-"):
                raise CommandNotAllowedError(f"禁止使用写入或导出参数: {flag_name}")
            if allowed_prefix_flags is not None and flag_name not in allowed_prefix_flags:
                raise CommandNotAllowedError(f"命令不支持该参数: {flag_name}")
            if prefix in {("dorm", "electricity"), ("dorm", "water")} and flag_name == "--meter":
                if "=" in token or idx + 4 >= len(cleaned):
                    raise CommandNotAllowedError(
                        "--meter 需要依次提供校区、楼栋、楼层、房号 4 个参数"
                    )
                meter_values = cleaned[idx + 1 : idx + 5]
                if any(val.startswith("-") or not val.strip() for val in meter_values):
                    raise CommandNotAllowedError(
                        "--meter 需要依次提供校区、楼栋、楼层、房号 4 个参数"
                    )
            if prefix in {("status",), ("login",), ("board-sync",)} and flag_name == "--site":
                site_value: str | None = None
                if "=" in token:
                    site_value = token.split("=", 1)[1]
                elif idx + 1 < len(cleaned):
                    site_value = cleaned[idx + 1]
                sites = _BOARD_SITES if prefix == ("board-sync",) else _ALLOWED_STATUS_SITES
                if site_value not in sites:
                    raise CommandNotAllowedError(f"不支持的站点标识: {site_value}")

    return prefix, prefix in BROWSER_WHITELIST


def _parse_json_stdout(stdout: str) -> dict[str, Any] | None:
    text = stdout.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    for line in reversed(text.splitlines()):
        candidate = line.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue

    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if 0 <= first_brace < last_brace:
        try:
            parsed = json.loads(text[first_brace : last_brace + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return None
    return None


def _normalize_entry_status(raw_status: Any) -> CampusServiceStatus:
    if raw_status in ("ok", "authenticated"):
        return "ok"
    if raw_status == "partial":
        return "partial"
    if raw_status == "login_required":
        return "login_required"
    if raw_status in ("unreachable", "unavailable"):
        return "unavailable"
    return "unverified"


def _derive_status_and_notice(
    payload: dict[str, Any],
) -> tuple[CampusServiceStatus, str | None]:
    if "week" in payload and isinstance(payload["week"], dict):
        week_status = _normalize_entry_status(payload["week"].get("status"))
        week_detail = payload["week"].get("detail")
        notice = (
            redact_sensitive_text(week_detail)
            if isinstance(week_detail, str) and week_detail.strip()
            else None
        )
        return week_status, notice

    statuses: list[tuple[str, CampusServiceStatus]] = []
    details: list[str] = []

    for key, value in payload.items():
        if isinstance(value, dict) and "status" in value:
            mapped = _normalize_entry_status(value.get("status"))
            after_restart = value.get("after_restart")
            if mapped == "ok" and after_restart is not None and after_restart != "authenticated":
                mapped = _normalize_entry_status(after_restart)
            statuses.append((key, mapped))
            detail = value.get("detail")
            if isinstance(detail, str) and detail.strip() and mapped != "ok":
                details.append(f"{key}: {redact_sensitive_text(detail.strip())}")

    if not statuses:
        return "ok", None

    status_values = [st for _, st in statuses]
    if all(st == "ok" for st in status_values):
        return "ok", None

    if any(st in ("ok", "partial") for st in status_values):
        missing = [k for k, st in statuses if st != "ok"]
        if details:
            return "partial", "；".join(details)
        return "partial", f"部分来源暂未核实或需登录：{', '.join(missing)}"

    if any(st == "login_required" for st in status_values):
        return "login_required", "需要完成同济统一身份认证后才能读取该项个人校园数据。"

    if any(st == "unavailable" for st in status_values):
        if details:
            return "unavailable", "；".join(details)
        return "unavailable", "校方服务当前不可达，请稍后重试或直接访问官方门户。"

    if details:
        return "unverified", "；".join(details)
    return "unverified", "校方返回结果暂未能核实，请前往同济官方门户核对。"


def _map_non_json_failure(stderr: str, stdout: str) -> tuple[CampusServiceStatus, str]:
    combined = f"{stderr}\n{stdout}"
    lowered = combined.lower()
    if (
        "singletonlock" in lowered
        or "processsingleton" in lowered
        or "正被另一条 tongji 命令使用" in combined
    ):
        return (
            "unavailable",
            "专用 Chrome 配置正被另一条校园查询占用（SingletonLock），请等待上一条操作完成后重试。",
        )
    if "eperm" in lowered or "operation not permitted" in lowered or "permissionerror" in lowered:
        return (
            "unavailable",
            "当前运行环境缺少启动专用浏览器的权限，请检查浏览器配置或直接前往官方门户。",
        )
    if (
        "net::err_empty_response" in lowered
        or "net::err_connection" in lowered
        or "net::err_timed_out" in lowered
        or "net::err_name_not_resolved" in lowered
    ):
        return (
            "unavailable",
            "同济校内页面当前无法连接，请确认已连接校园网或校内 VPN，"
            "并将 *.tongji.edu.cn 设为代理直连后重试。",
        )
    if (
        "target page, context or browser has been closed" in lowered
        or "browser has been closed" in lowered
        or "target closed" in lowered
        or "context closed" in lowered
    ):
        return (
            "unavailable",
            "认证浏览器窗口已关闭或未能完成启动，请重新点击一键认证并保持弹出窗口打开直至登录完成。",
        )
    if (
        "profile is in use" in lowered
        or "already running" in lowered
        or "cannot create process singleton" in lowered
    ):
        return (
            "unavailable",
            "专用认证浏览器正在处理上一条校园查询，请等待几秒后重试。",
        )
    if "err_proxy" in lowered or "err_tunnel" in lowered:
        return (
            "unavailable",
            "检测到系统代理阻断了同济站点连接，请将 *.tongji.edu.cn 加入直连规则后重试。",
        )
    if (
        "executable doesn't exist" in lowered
        or "download new browsers" in lowered
        or "可执行文件缺失" in combined
        or ("请确认已安装" in combined and ("chrome" in lowered or "chromium" in lowered))
    ):
        return (
            "unavailable",
            "内置认证浏览器未就绪（未找到可用的 Chrome 或 Chromium），"
            "请安装 Google Chrome 或运行 playwright install chromium 后重试。",
        )
    if "未完成操作" in combined:
        return (
            "unavailable",
            "认证浏览器窗口已关闭或未能完成启动，请重新点击一键认证并保持弹出窗口打开直至登录完成。",
        )
    if "login_required" in lowered or "未登录" in combined:
        return (
            "login_required",
            "同济统一身份认证尚未登录或会话已失效，请重新完成认证。",
        )
    stderr_lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    if stderr_lines:
        candidate = redact_sensitive_text(stderr_lines[-1]).strip()
        if (
            candidate
            and not candidate.startswith("Traceback")
            and not candidate.startswith('File "')
            and len(candidate) <= 180
        ):
            return ("unverified", candidate)
    return (
        "unverified",
        "校园服务暂未返回有效结构化数据，请稍后重试或前往同济官方门户核对。",
    )


BoardUpdate = Callable[[str, dict[str, Any]], None]


def _run_with_progress(
    command: list[str],
    env: dict[str, str] | None,
    timeout: float,
    on_browser_ready: Callable[[], None] | None,
    cancel_event: threading.Event | None,
    on_board_update: BoardUpdate | None,
) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="tongji-") as directory:
        ready = Path(directory) / "ready"
        child_env = (os.environ if env is None else env).copy()
        if on_browser_ready is not None:
            child_env["TONGJI_LOGIN_READY_FILE"] = str(ready)
        if on_board_update is not None:
            child_env["TONGJI_BOARD_PROGRESS_DIR"] = directory
        pending = set(_BOARD_SITES)

        with subprocess.Popen(
            command,
            shell=False,
            creationflags=_NO_CONSOLE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=child_env,
            text=True,
            encoding="utf-8",
        ) as process:
            deadline = time.monotonic() + timeout
            try:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise _LoginCancelled
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        stdout, stderr = process.communicate(timeout=min(0.05, remaining))
                    except subprocess.TimeoutExpired:
                        if on_browser_ready is not None and ready.exists():
                            on_browser_ready()
                            on_browser_ready = None
                        if on_board_update is not None:
                            _publish_progress(Path(directory), pending, on_board_update)
                        continue
                    if on_board_update is not None:
                        _publish_progress(Path(directory), pending, on_board_update)
                    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
            finally:
                if process.poll() is None:
                    process.kill()


def _publish_progress(directory: Path, pending: set[str], publish: BoardUpdate) -> None:
    # The bundled CLI atomically renames one JSON file per completed site.
    for site in _BOARD_SITES:
        if site not in pending:
            continue
        path = directory / f"{site}.json"
        if path.is_file():
            block = _parse_json_stdout(path.read_text(encoding="utf-8"))
            pending.remove(site)
            if block is not None:
                publish(site, block)


class TongjiCliRunner:
    """Thread-safe read-only adapter executing whitelisted `tongji` CLI commands."""

    def __init__(
        self,
        *,
        binary: str | None = None,
        http_timeout: float | None = None,
        browser_timeout: float = BROWSER_TIMEOUT_SECONDS,
        login_timeout: float = LOGIN_TIMEOUT_SECONDS,
        default_cache_ttl: float = DEFAULT_HTTP_CACHE_TTL_SECONDS,
        stale_ttl: float = SWR_STALE_TTL_SECONDS,
        negative_cache_ttl: float = NEGATIVE_CACHE_TTL_SECONDS,
        enable_negative_cache: bool | None = None,
        enable_swr: bool | None = None,
    ) -> None:
        self._explicit_binary = binary
        self._explicit_http_timeout = http_timeout is not None
        self._http_timeout = HTTP_TIMEOUT_SECONDS if http_timeout is None else http_timeout
        self._browser_timeout = browser_timeout
        self._login_timeout = login_timeout
        self._default_cache_ttl = default_cache_ttl
        self._stale_ttl = stale_ttl
        self._negative_cache_ttl = negative_cache_ttl
        self._enable_negative_cache = enable_negative_cache
        self._enable_swr = enable_swr
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, ...], _CacheEntry] = {}
        self._negative_cache: dict[tuple[str, ...], _NegativeCacheEntry] = {}
        self._inflight_refreshes: set[tuple[str, ...]] = set()
        self._cache_epoch: int = 0

    @property
    def swr_explicit_override(self) -> bool | None:
        return self._enable_swr

    @property
    def negative_cache_explicit_override(self) -> bool | None:
        return self._enable_negative_cache

    def _swr_enabled(self) -> bool:
        if self._enable_swr is not None:
            return self._enable_swr
        return is_live_subprocess()

    def _negative_cache_enabled(self) -> bool:
        if self._enable_negative_cache is not None:
            return self._enable_negative_cache
        return is_live_subprocess()

    def resolve_binary(self) -> str | None:
        if self._explicit_binary is not None:
            return self._explicit_binary or None
        env_bin = os.environ.get("TONGJI_CLI_BIN")
        if env_bin:
            return env_bin
        if sys.platform == "win32":
            if (_VENDOR_DIR / "tongji_cli" / "__main__.py").is_file():
                return sys.executable
            return shutil.which("tongji")
        if BUNDLED_TONGJI_BIN.is_file() and os.access(BUNDLED_TONGJI_BIN, os.X_OK):
            return str(BUNDLED_TONGJI_BIN)
        return shutil.which("tongji")

    def is_bundled(self) -> bool:
        binary = self.resolve_binary()
        if not binary:
            return False
        if sys.platform == "win32":
            return binary == sys.executable
        candidate = binary if os.path.sep in binary else shutil.which(binary)
        if not candidate:
            return False
        try:
            return Path(candidate).resolve() == BUNDLED_TONGJI_BIN.resolve()
        except OSError:
            return False

    def is_installed(self) -> bool:
        binary = self.resolve_binary()
        if not binary:
            return False
        if os.path.sep in binary:
            return os.path.isfile(binary) and os.access(binary, os.X_OK)
        return shutil.which(binary) is not None

    def clear_cache(self) -> None:
        with self._lock:
            self._cache_epoch += 1
            self._cache.clear()
            self._negative_cache.clear()
            self._inflight_refreshes.clear()
        _invoke_cache_reset_hooks()

    def _resolve_timeout(
        self,
        *,
        prefix: tuple[str, ...],
        is_browser: bool,
        timeout: float | None,
        timeout_override: float | None,
        timeout_seconds: float | None,
    ) -> float:
        resolved = (
            timeout_override
            if timeout_override is not None
            else (timeout_seconds if timeout_seconds is not None else timeout)
        )
        if resolved is not None:
            return resolved
        if prefix == ("login",):
            return self._login_timeout
        if prefix == ("board-sync",):
            return BOARD_SYNC_TIMEOUT_SECONDS
        if prefix[0] == "dorm":
            return DORM_BROWSER_TIMEOUT_SECONDS
        if is_browser:
            return self._browser_timeout
        if not self._explicit_http_timeout and is_live_subprocess():
            return FAST_HTTP_TIMEOUT_SECONDS
        return self._http_timeout

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        timeout_seconds: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        on_browser_ready: Callable[[], None] | None = None,
        cancel_event: threading.Event | None = None,
        on_board_update: BoardUpdate | None = None,
    ) -> CliRunResult:
        """Validate whitelist, apply SWR/circuit-breaker policy, run subprocess, normalize."""
        prefix, is_browser = classify_whitelisted_command(args)

        cmd_args = [tok for tok in args if tok != "--json"]
        cmd_args.append("--json")
        cmd_tuple = tuple(cmd_args)

        effective_timeout = self._resolve_timeout(
            prefix=prefix,
            is_browser=is_browser,
            timeout=timeout,
            timeout_override=timeout_override,
            timeout_seconds=timeout_seconds,
        )

        ttl = self._default_cache_ttl if cache_ttl_seconds is None else cache_ttl_seconds
        cache_http = not is_browser and use_cache and ttl > 0
        if cache_http and self._enable_swr is not True:
            ttl = max(MIN_HTTP_CACHE_TTL_SECONDS, min(MAX_HTTP_CACHE_TTL_SECONDS, ttl))
        if cache_http and not force_refresh:
            cached_result, needs_refresh, refresh_epoch = self._read_positive_cache(cmd_tuple)
            if cached_result is not None:
                if needs_refresh:
                    binary_for_refresh = self.resolve_binary()
                    if binary_for_refresh:
                        self._spawn_background_refresh(
                            binary=binary_for_refresh,
                            cmd_tuple=cmd_tuple,
                            prefix=prefix,
                            timeout=effective_timeout,
                            ttl=ttl,
                            expected_epoch=refresh_epoch,
                        )
                    else:
                        with self._lock:
                            self._inflight_refreshes.discard(cmd_tuple)
                return cached_result

        can_negative_cache = (
            use_cache
            and not force_refresh
            and self._negative_cache_enabled()
            and prefix not in _NEVER_NEGATIVE_CACHE_PREFIXES
            and self._negative_cache_ttl > 0
        )
        if can_negative_cache:
            neg_cached = self._read_negative_cache(cmd_tuple)
            if neg_cached is not None:
                return neg_cached

        binary = self.resolve_binary()
        if not binary:
            return CliRunResult(
                command=cmd_tuple,
                status="unavailable",
                fetched_at=utc_iso_now(),
                payload=None,
                notice=(
                    "未检测到 tongji CLI，请安装 tongji-cli 或配置 TONGJI_CLI_BIN，"
                    "或直接访问同济官方门户。"
                ),
                returncode=None,
            )

        with self._lock:
            exec_epoch = self._cache_epoch

        if is_browser:
            try:
                with _browser_turn(prefix == ("login",), cancel_event):
                    result = self._exec_subprocess(
                        binary,
                        cmd_tuple,
                        prefix,
                        effective_timeout,
                        on_browser_ready,
                        cancel_event,
                        on_board_update,
                    )
            except _LoginCancelled:
                return CliRunResult(
                    command=cmd_tuple,
                    status="unavailable",
                    fetched_at=utc_iso_now(),
                    payload=None,
                    notice="已取消本次登录",
                )
        else:
            result = self._exec_subprocess(binary, cmd_tuple, prefix, effective_timeout)

        if cache_http and result.status in ("ok", "partial"):
            self._write_positive_cache(cmd_tuple, result, ttl, exec_epoch)
        elif can_negative_cache and (
            result.status == "unavailable"
            or (prefix[0] == "dorm" and result.status == "unverified")
        ):
            self._write_negative_cache(cmd_tuple, result, exec_epoch)

        return result

    def _read_positive_cache(self, key: tuple[str, ...]) -> tuple[CliRunResult | None, bool, int]:
        now = time.monotonic()
        swr_active = self._swr_enabled()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None, False, self._cache_epoch
            if now < entry.fresh_until:
                return _as_cached_result(entry.result), False, self._cache_epoch
            if swr_active and now < entry.stale_until:
                needs_refresh = key not in self._inflight_refreshes
                if needs_refresh:
                    self._inflight_refreshes.add(key)
                return _as_cached_result(entry.result), needs_refresh, self._cache_epoch
            self._cache.pop(key, None)
            return None, False, self._cache_epoch

    def _write_positive_cache(
        self,
        key: tuple[str, ...],
        result: CliRunResult,
        ttl: float,
        expected_epoch: int,
    ) -> None:
        now = time.monotonic()
        stale_window = max(ttl, self._stale_ttl) if self._swr_enabled() else ttl
        with self._lock:
            if self._cache_epoch != expected_epoch:
                return
            self._cache[key] = _CacheEntry(
                fresh_until=now + ttl,
                stale_until=now + stale_window,
                result=result,
            )
            self._negative_cache.pop(key, None)

    def _read_negative_cache(self, key: tuple[str, ...]) -> CliRunResult | None:
        now = time.monotonic()
        with self._lock:
            entry = self._negative_cache.get(key)
            if entry is None:
                return None
            if now < entry.expires_at:
                return _as_cached_result(entry.result)
            self._negative_cache.pop(key, None)
            return None

    def _write_negative_cache(
        self,
        key: tuple[str, ...],
        result: CliRunResult,
        expected_epoch: int,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            if self._cache_epoch != expected_epoch:
                return
            self._negative_cache[key] = _NegativeCacheEntry(
                expires_at=now + self._negative_cache_ttl,
                result=result,
            )

    def _spawn_background_refresh(
        self,
        *,
        binary: str,
        cmd_tuple: tuple[str, ...],
        prefix: tuple[str, ...],
        timeout: float,
        ttl: float,
        expected_epoch: int,
    ) -> None:
        try:
            worker = threading.Thread(
                target=self._run_background_refresh,
                args=(binary, cmd_tuple, prefix, timeout, ttl, expected_epoch),
                name=f"tongji-swr-{'-'.join(prefix)}",
                daemon=True,
            )
            worker.start()
        except Exception:
            with self._lock:
                self._inflight_refreshes.discard(cmd_tuple)
            logger.debug("failed to spawn CLI SWR refresh thread", exc_info=True)

    def _run_background_refresh(
        self,
        binary: str,
        cmd_tuple: tuple[str, ...],
        prefix: tuple[str, ...],
        timeout: float,
        ttl: float,
        expected_epoch: int,
    ) -> None:
        refreshed: CliRunResult | None = None
        try:
            refreshed = self._exec_subprocess(binary, cmd_tuple, prefix, timeout)
        except Exception:
            logger.debug("CLI SWR background refresh raised", exc_info=True)

        now = time.monotonic()
        with self._lock:
            self._inflight_refreshes.discard(cmd_tuple)
            if self._cache_epoch != expected_epoch:
                return
            if refreshed is not None and refreshed.status in ("ok", "partial"):
                stale_window = max(ttl, self._stale_ttl) if self._swr_enabled() else ttl
                self._cache[cmd_tuple] = _CacheEntry(
                    fresh_until=now + ttl,
                    stale_until=now + stale_window,
                    result=refreshed,
                )
                self._negative_cache.pop(cmd_tuple, None)
            elif cmd_tuple in self._cache:
                existing = self._cache[cmd_tuple]
                cooldown = min(self._negative_cache_ttl, max(ttl, 1.0))
                existing.fresh_until = min(existing.stale_until, now + cooldown)

    def _exec_subprocess(
        self,
        binary: str,
        cmd_tuple: tuple[str, ...],
        prefix: tuple[str, ...],
        timeout: float,
        on_browser_ready: Callable[[], None] | None = None,
        cancel_event: threading.Event | None = None,
        on_board_update: BoardUpdate | None = None,
    ) -> CliRunResult:
        started = time.monotonic()
        command = [binary, *cmd_tuple]
        env = None
        if sys.platform == "win32" and binary == sys.executable:
            command = [binary, "-m", "tongji_cli", *cmd_tuple]
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            env["PYTHONPATH"] = os.pathsep.join(
                filter(None, (str(_VENDOR_DIR), env.get("PYTHONPATH")))
            )
        try:
            if (
                on_browser_ready is not None
                or cancel_event is not None
                or on_board_update is not None
            ):
                completed = _run_with_progress(
                    command, env, timeout, on_browser_ready, cancel_event, on_board_update
                )
            else:
                completed = subprocess.run(
                    command,
                    shell=False,
                    creationflags=_NO_CONSOLE,
                    capture_output=True,
                    text=True,
                    env=env,
                    encoding="utf-8" if env else None,
                    timeout=timeout,
                    check=False,
                )
        except FileNotFoundError:
            logger.warning("tongji-cli binary not found for prefix=%s", " ".join(prefix))
            return CliRunResult(
                command=cmd_tuple,
                status="unavailable",
                fetched_at=utc_iso_now(),
                payload=None,
                notice=(
                    "未找到可执行 tongji 命令，请确认 tongji-cli 已安装，或直接前往同济官方门户。"
                ),
                returncode=None,
            )
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - started
            logger.warning(
                "tongji-cli timeout prefix=%s elapsed=%.2fs timeout=%.1fs",
                " ".join(prefix),
                elapsed,
                timeout,
            )
            timeout_notice = (
                "同济统一身份认证窗口等待超时，请重新发起登录并在官方窗口完成验证。"
                if prefix == ("login",)
                else "同济校园服务查询超时，请稍后重试或直接前往官方门户核对。"
            )
            return CliRunResult(
                command=cmd_tuple,
                status="unavailable",
                fetched_at=utc_iso_now(),
                payload=None,
                notice=timeout_notice,
                returncode=None,
            )
        except OSError:
            logger.warning("tongji-cli os error prefix=%s", " ".join(prefix))
            return CliRunResult(
                command=cmd_tuple,
                status="unavailable",
                fetched_at=utc_iso_now(),
                payload=None,
                notice="调用 tongji CLI 失败，请检查本机环境权限或直接访问同济官方门户。",
                returncode=None,
            )

        fetched_at = utc_iso_now()
        elapsed = time.monotonic() - started
        payload = _parse_json_stdout(completed.stdout)

        if payload is not None:
            status, notice = _derive_status_and_notice(payload)
            logger.info(
                "tongji-cli finished prefix=%s rc=%s status=%s elapsed=%.2fs",
                " ".join(prefix),
                completed.returncode,
                status,
                elapsed,
            )
            return CliRunResult(
                command=cmd_tuple,
                status=status,
                fetched_at=fetched_at,
                payload=payload,
                notice=notice,
                returncode=completed.returncode,
            )

        status, notice = _map_non_json_failure(completed.stderr, completed.stdout)
        stderr_lines = [line.strip() for line in completed.stderr.splitlines() if line.strip()]
        stderr_snippet = redact_sensitive_text(stderr_lines[-1])[:200] if stderr_lines else ""
        logger.warning(
            "tongji-cli non-json failure prefix=%s rc=%s status=%s elapsed=%.2fs detail=%s",
            " ".join(prefix),
            completed.returncode,
            status,
            elapsed,
            stderr_snippet or "<empty>",
        )
        return CliRunResult(
            command=cmd_tuple,
            status=status,
            fetched_at=fetched_at,
            payload=None,
            notice=notice,
            returncode=completed.returncode,
        )


_DEFAULT_RUNNER: TongjiCliRunner = TongjiCliRunner()


def is_live_cli_runner(runner: TongjiCliRunner) -> bool:
    """Return True when `runner` will execute real unpatched subprocesses."""
    return is_live_subprocess() and type(runner).run is TongjiCliRunner.run


def should_use_response_swr(runner: TongjiCliRunner) -> bool:
    """Return True when response-level SWR memoization should be enabled for `runner`."""
    if runner.swr_explicit_override is not None:
        return runner.swr_explicit_override
    return is_live_cli_runner(runner)


def get_runner() -> TongjiCliRunner:
    """Return the active module-level TongjiCliRunner instance."""
    return _DEFAULT_RUNNER


def set_runner(runner: TongjiCliRunner | None) -> None:
    """Override or reset the module-level TongjiCliRunner (primarily for tests)."""
    global _DEFAULT_RUNNER
    _DEFAULT_RUNNER.clear_cache()
    _DEFAULT_RUNNER = runner if runner is not None else TongjiCliRunner()


def reset_runner() -> None:
    """Reset the active TongjiCliRunner and clear all runner and query SWR caches."""
    global _DEFAULT_RUNNER
    _DEFAULT_RUNNER.clear_cache()
    _DEFAULT_RUNNER = TongjiCliRunner()
    _invoke_cache_reset_hooks()
