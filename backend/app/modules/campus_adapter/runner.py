"""Strict read-only tongji-cli subprocess runner with browser serialization and TTL cache.

Enforces ADR-004:
- Only whitelisted read-only subcommands execute via `subprocess.run(..., shell=False)`.
- Write / submit / withdraw / reserve / apply / send / renew commands are strictly rejected.
- Browser-backed commands serialize on a module-level threading lock to avoid Chrome SingletonLock
  collisions on the shared persistent profile.
- Browserless HTTP commands execute concurrently and use an in-memory TTL cache (60-300s).
- Passwords, raw cookies, and sensitive tokens are never logged or returned in error notices.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.core.privacy import sanitize_question
from app.modules.campus_adapter.schemas import (
    CampusServiceEnvelope,
    CampusServiceStatus,
    utc_iso_now,
)

logger = logging.getLogger(__name__)

HTTP_TIMEOUT_SECONDS: float = 12.0
BROWSER_TIMEOUT_SECONDS: float = 25.0
LOGIN_TIMEOUT_SECONDS: float = 180.0
DEFAULT_HTTP_CACHE_TTL_SECONDS: float = 120.0
MIN_HTTP_CACHE_TTL_SECONDS: float = 60.0
MAX_HTTP_CACHE_TTL_SECONDS: float = 300.0

BROWSER_WHITELIST: frozenset[tuple[str, ...]] = frozenset(
    {
        ("status",),
        ("login",),
        ("today",),
        ("week",),
        ("jw", "timetable"),
        ("jw", "grades"),
        ("jw", "credits"),
        ("jw", "notices"),
        ("canvas", "assignments"),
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
        ("library", "hours"),
        ("library", "search"),
        ("clinic", "guide"),
        ("clinic", "hours"),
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
        ("yourtj", "wiki"),
        ("yourtj", "search"),
    }
)

ALLOWED_WHITELIST: frozenset[tuple[str, ...]] = BROWSER_WHITELIST | HTTP_WHITELIST

_ALLOWED_NESTED_SUBCOMMANDS: dict[tuple[str, ...], frozenset[str]] = {
    ("jw", "notices"): frozenset({"list", "show"}),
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
        "chaoxing",
        "service",
        "library",
        "space",
        "card",
        "stadium",
        "media",
        "yourtj",
    }
)

_SENSITIVE_TEXT_RE = re.compile(
    r"(?i)(cookie|set-cookie|authorization|password|passwd|pwd|token|jsessionid|sessionid)"
    r"\s*[:=]\s*[^\s,;\"']+"
)

# Module-level Chrome profile serialization lock (ADR-004 / SingletonLock guard).
BROWSER_LOCK = threading.Lock()
_CACHE_LOCK = threading.Lock()
_SITE_STATUS_LOCK = threading.Lock()

CORE_SITE_KEYS: tuple[str, ...] = ("jw", "canvas", "space", "card")
STATUS_PROBE_CACHE_TTL_SECONDS: float = 60.0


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
) -> tuple[dict[str, str], str]:
    """Merge observed Tongji site statuses into the shared 60s status cache."""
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
    expires_at: float
    result: CliRunResult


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

    allowed_nested = _ALLOWED_NESTED_SUBCOMMANDS.get(prefix)
    if allowed_nested is not None:
        if len(cleaned) < 3 or cleaned[2] not in allowed_nested:
            attempted = " ".join(cleaned[:3])
            raise CommandNotAllowedError(f"子操作不在只读白名单中: {attempted}")

    for idx, token in enumerate(cleaned):
        if token.startswith("-"):
            flag_name = token.split("=", 1)[0].lower()
            if flag_name in _FORBIDDEN_FLAGS:
                raise CommandNotAllowedError(f"禁止使用写入或导出参数: {flag_name}")
            if prefix in {("status",), ("login",)} and flag_name == "--site":
                site_value: str | None = None
                if "=" in token:
                    site_value = token.split("=", 1)[1]
                elif idx + 1 < len(cleaned):
                    site_value = cleaned[idx + 1]
                if site_value not in _ALLOWED_STATUS_SITES:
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
    if "login_required" in lowered or "未登录" in combined:
        return (
            "login_required",
            "同济统一身份认证尚未登录或会话已失效，请重新完成认证。",
        )
    return (
        "unverified",
        "校园服务暂未返回有效结构化数据，请稍后重试或前往同济官方门户核对。",
    )


class TongjiCliRunner:
    """Thread-safe read-only adapter executing whitelisted `tongji` CLI commands."""

    def __init__(
        self,
        *,
        binary: str | None = None,
        http_timeout: float = HTTP_TIMEOUT_SECONDS,
        browser_timeout: float = BROWSER_TIMEOUT_SECONDS,
        login_timeout: float = LOGIN_TIMEOUT_SECONDS,
        default_cache_ttl: float = DEFAULT_HTTP_CACHE_TTL_SECONDS,
    ) -> None:
        self._explicit_binary = binary
        self._http_timeout = http_timeout
        self._browser_timeout = browser_timeout
        self._login_timeout = login_timeout
        self._default_cache_ttl = default_cache_ttl
        self._cache: dict[tuple[str, ...], _CacheEntry] = {}

    def resolve_binary(self) -> str | None:
        if self._explicit_binary is not None:
            return self._explicit_binary or None
        env_bin = os.environ.get("TONGJI_CLI_BIN")
        if env_bin:
            return env_bin
        return shutil.which("tongji")

    def is_installed(self) -> bool:
        binary = self.resolve_binary()
        if not binary:
            return False
        if os.path.sep in binary:
            return os.path.isfile(binary) and os.access(binary, os.X_OK)
        return shutil.which(binary) is not None

    def clear_cache(self) -> None:
        with _CACHE_LOCK:
            self._cache.clear()

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        """Validate whitelist, apply lock/cache policy, run subprocess, and normalize output."""
        prefix, is_browser = classify_whitelisted_command(args)

        cmd_args = [tok for tok in args if tok != "--json"]
        cmd_args.append("--json")
        cmd_tuple = tuple(cmd_args)

        ttl = self._default_cache_ttl if cache_ttl_seconds is None else cache_ttl_seconds
        if not is_browser and use_cache and ttl > 0:
            ttl = max(MIN_HTTP_CACHE_TTL_SECONDS, min(MAX_HTTP_CACHE_TTL_SECONDS, ttl))
            cached_result = self._read_cache(cmd_tuple)
            if cached_result is not None:
                return cached_result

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

        resolved_timeout = timeout_override if timeout_override is not None else timeout
        if resolved_timeout is not None:
            effective_timeout = resolved_timeout
        elif prefix == ("login",):
            effective_timeout = self._login_timeout
        elif is_browser:
            effective_timeout = self._browser_timeout
        else:
            effective_timeout = self._http_timeout

        if is_browser:
            with BROWSER_LOCK:
                result = self._exec_subprocess(binary, cmd_tuple, prefix, effective_timeout)
        else:
            result = self._exec_subprocess(binary, cmd_tuple, prefix, effective_timeout)
            if use_cache and ttl > 0 and result.status in ("ok", "partial"):
                self._write_cache(cmd_tuple, result, ttl)

        return result

    def _read_cache(self, key: tuple[str, ...]) -> CliRunResult | None:
        now = time.monotonic()
        with _CACHE_LOCK:
            entry = self._cache.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._cache.pop(key, None)
                return None
            orig = entry.result
            return CliRunResult(
                command=orig.command,
                status=orig.status,
                fetched_at=orig.fetched_at,
                payload=orig.payload,
                notice=orig.notice,
                returncode=orig.returncode,
                cached=True,
            )

    def _write_cache(self, key: tuple[str, ...], result: CliRunResult, ttl: float) -> None:
        with _CACHE_LOCK:
            self._cache[key] = _CacheEntry(expires_at=time.monotonic() + ttl, result=result)

    def _exec_subprocess(
        self,
        binary: str,
        cmd_tuple: tuple[str, ...],
        prefix: tuple[str, ...],
        timeout: float,
    ) -> CliRunResult:
        started = time.monotonic()
        try:
            completed = subprocess.run(
                [binary, *cmd_tuple],
                shell=False,
                capture_output=True,
                text=True,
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
        logger.warning(
            "tongji-cli non-json failure prefix=%s rc=%s status=%s elapsed=%.2fs",
            " ".join(prefix),
            completed.returncode,
            status,
            elapsed,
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


def get_runner() -> TongjiCliRunner:
    """Return the active module-level TongjiCliRunner instance."""
    return _DEFAULT_RUNNER


def set_runner(runner: TongjiCliRunner | None) -> None:
    """Override or reset the module-level TongjiCliRunner (primarily for tests)."""
    global _DEFAULT_RUNNER
    _DEFAULT_RUNNER = runner if runner is not None else TongjiCliRunner()
