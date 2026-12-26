"""DES-01 Tongji Unified Identity Authentication endpoints backed by tongji-cli."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.privacy import hash_campus_uid
from app.modules.auth.guard import resolve_optional_actor
from app.modules.auth.router import UserProfile
from app.modules.campus_adapter.runner import (
    CORE_SITE_KEYS,
    STATUS_PROBE_CACHE_TTL_SECONDS,
    TongjiCliRunner,
    default_site_statuses,
    get_runner,
    is_live_cli_runner,
    read_cached_site_statuses,
    record_site_statuses,
    reset_site_status_cache,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.hud.student_board import DEMO_DISPLAY_NAMES, spawn_personal_cache_warmup
from app.persistence.database import get_db, release_read_session_if_clean
from app.persistence.models import AppSession, User, UserRole, utcnow
from app.persistence.seed import seed_fixed_roles

logger = logging.getLogger(__name__)
router = APIRouter(tags=["DES-01 Tongji IAM"])

TONGJI_IAM_SUBJECT_KEY = "tongji-iam:local-profile"
TONGJI_IAM_DEFAULT_DISPLAY_NAME = "同济统一认证用户"
TONGJI_IAM_DEFAULT_ROLES: tuple[str, ...] = ("user",)
OFFICIAL_AUTH_SITES: tuple[str, ...] = ("jw", "canvas")

TongjiLoginPhase = Literal[
    "idle",
    "launching_browser",
    "waiting_user_login",
    "authenticated",
    "failed",
    "cancelled",
]

__all__ = [
    "CORE_SITE_KEYS",
    "OFFICIAL_AUTH_SITES",
    "STATUS_PROBE_CACHE_TTL_SECONDS",
    "TONGJI_IAM_DEFAULT_DISPLAY_NAME",
    "TONGJI_IAM_DEFAULT_ROLES",
    "TONGJI_IAM_SUBJECT_KEY",
    "TongjiAuthStatusResponse",
    "TongjiLoginPhase",
    "TongjiLoginProgressResponse",
    "TongjiLoginRequest",
    "record_site_statuses",
    "reset_tongji_login_flow",
    "reset_tongji_status_cache",
    "router",
]


class TongjiAuthStatusResponse(BaseModel):
    """Combined application session and Tongji IAM site authentication state."""

    app_authenticated: bool
    user: UserProfile | None = None
    cli_installed: bool
    cli_bundled: bool = False
    sites: dict[str, str]
    checked_at: str


class TongjiLoginRequest(BaseModel):
    """Request body for Tongji unified identity login via local tongji-cli browser."""

    site: Literal["jw", "canvas", "space", "all"] = "all"
    interactive: bool = True
    display_name: str | None = Field(default=None, max_length=64)


class TongjiLoginProgressResponse(BaseModel):
    """Non-blocking Tongji unified SSO login flow progress snapshot."""

    flow_id: str
    phase: TongjiLoginPhase
    message: str
    started_at: str | None = None
    updated_at: str
    app_authenticated: bool
    user: UserProfile | None = None
    cli_installed: bool
    cli_bundled: bool = False
    sites: dict[str, str]


@dataclass(slots=True)
class _TongjiLoginFlowState:
    flow_id: str = ""
    phase: TongjiLoginPhase = "idle"
    message: str = "尚未发起同济统一身份认证"
    started_at: str | None = None
    updated_at: str = field(default_factory=utc_iso_now)
    site: Literal["jw", "canvas", "space", "all"] = "all"
    display_name: str | None = None
    sites: dict[str, str] = field(default_factory=dict)
    cancel_event: threading.Event = field(default_factory=threading.Event)


_LOGIN_FLOW_LOCK = threading.Lock()
_LOGIN_FLOW_STATE = _TongjiLoginFlowState()

# Single-flight status probe deduplication so concurrent `probe=true` callers share one run.
_STATUS_PROBE_LOCK = threading.Lock()
_STATUS_PROBE_INFLIGHT: threading.Event | None = None
_STATUS_PROBE_RESULT: tuple[dict[str, str], str] | None = None


def _run_singleflight_status_probe(runner: TongjiCliRunner) -> tuple[dict[str, str], str]:
    global _STATUS_PROBE_INFLIGHT, _STATUS_PROBE_RESULT
    with _STATUS_PROBE_LOCK:
        inflight = _STATUS_PROBE_INFLIGHT
        if inflight is None:
            inflight = threading.Event()
            _STATUS_PROBE_INFLIGHT = inflight
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        inflight.wait(timeout=60.0)
        with _STATUS_PROBE_LOCK:
            if _STATUS_PROBE_RESULT is not None:
                return dict(_STATUS_PROBE_RESULT[0]), _STATUS_PROBE_RESULT[1]
        cached_sites, cached_at, _ = read_cached_site_statuses(cli_installed=True)
        return cached_sites, cached_at

    try:
        result = runner.run(["status"])
        observed = _extract_site_statuses(result.payload)
        if not observed:
            observed = {"jw": result.status, "canvas": result.status}
        sites, checked_at = record_site_statuses(observed, checked_at=result.fetched_at)
        with _STATUS_PROBE_LOCK:
            _STATUS_PROBE_RESULT = (dict(sites), checked_at)
        return sites, checked_at
    finally:
        with _STATUS_PROBE_LOCK:
            _STATUS_PROBE_INFLIGHT = None
        inflight.set()


def _is_runner_bundled(runner: object) -> bool:
    check = getattr(runner, "is_bundled", None)
    if callable(check):
        return bool(check())
    return False


def reset_tongji_login_flow() -> None:
    """Clear the in-memory non-blocking Tongji login flow state (primarily for tests)."""
    global _LOGIN_FLOW_STATE
    with _LOGIN_FLOW_LOCK:
        _LOGIN_FLOW_STATE.cancel_event.set()
        _LOGIN_FLOW_STATE = _TongjiLoginFlowState()


def reset_tongji_status_cache() -> None:
    """Stop active logins and discard cached site status without touching browser cookies."""
    global _STATUS_PROBE_RESULT
    with _STATUS_PROBE_LOCK:
        _STATUS_PROBE_RESULT = None
    reset_tongji_login_flow()
    reset_site_status_cache()


_KNOWN_TONGJI_SITES: frozenset[str] = frozenset(
    {"jw", "canvas", "space", "card", "library", "service", "stadium", "media", "yourtj"}
)


def _is_official_authenticated(site_states: dict[str, str]) -> bool:
    return any(site_states.get(site) == "authenticated" for site in OFFICIAL_AUTH_SITES)


def _are_target_sites_authenticated(
    site_states: dict[str, str],
    target_site: Literal["jw", "canvas", "space", "all"],
) -> bool:
    required = OFFICIAL_AUTH_SITES if target_site == "all" else (target_site,)
    return all(site_states.get(site) == "authenticated" for site in required)


def _extract_site_statuses(payload: dict[str, Any] | None) -> dict[str, str]:
    if not payload:
        return {}
    extracted: dict[str, str] = {}
    for site, entry in payload.items():
        if site not in _KNOWN_TONGJI_SITES:
            continue
        if not isinstance(entry, dict):
            continue
        raw_status = entry.get("status")
        if not isinstance(raw_status, str):
            continue
        after_restart = entry.get("after_restart")
        if raw_status == "authenticated" and isinstance(after_restart, str):
            extracted[site] = after_restart
        else:
            extracted[site] = raw_status
    return extracted


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def _resolve_optional_user(
    request: Request,
    db: Session,
    settings: Settings,
    response: Response | None = None,
) -> UserProfile | None:
    """Resolve current user from `campus_session` cookie without raising 401 on absence."""
    actor = resolve_optional_actor(request, db, settings)
    if actor is None:
        return None
    if response is not None and not (db.new or db.dirty or db.deleted):
        session = db.get(AppSession, actor.session_id)
        ttl = dt.timedelta(hours=settings.session_ttl_hours)
        if session is not None and _as_utc(session.expires_at) - utcnow() < ttl / 2:
            session.expires_at = utcnow() + ttl
            db.commit()
            _set_session_cookie(response, settings, session.id)
    return UserProfile(
        user_id=actor.user_id,
        display_name=actor.display_name,
        roles=sorted(actor.roles),
    )


def _set_session_cookie(response: Response, settings: Settings, session_id: uuid.UUID) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=str(session_id),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def _upsert_tongji_iam_user(
    db: Session,
    settings: Settings,
    display_name: str | None,
) -> tuple[User, list[str]]:
    uid_hash = hash_campus_uid(TONGJI_IAM_SUBJECT_KEY, settings.campus_uid_hash_salt)
    cleaned_name = display_name.strip() if display_name and display_name.strip() else None

    user = db.scalar(select(User).where(User.campus_uid_hash == uid_hash))
    if user is None:
        seed_fixed_roles(db)
        user = User(
            campus_uid_hash=uid_hash,
            display_name=cleaned_name or TONGJI_IAM_DEFAULT_DISPLAY_NAME,
            status="active",
        )
        db.add(user)
        db.flush()
    else:
        if cleaned_name is not None:
            user.display_name = cleaned_name
        user.status = "active"

    existing_roles = set(
        db.scalars(select(UserRole.role_code).where(UserRole.user_id == user.id)).all()
    )
    for role_code in TONGJI_IAM_DEFAULT_ROLES:
        if role_code not in existing_roles:
            db.add(UserRole(user_id=user.id, role_code=role_code))
            existing_roles.add(role_code)

    return user, sorted(existing_roles)


def _issue_tongji_iam_session(
    db: Session,
    settings: Settings,
    response: Response,
    display_name: str | None = None,
) -> UserProfile:
    user, assigned_roles = _upsert_tongji_iam_user(db, settings, display_name)
    expires_at = utcnow() + dt.timedelta(hours=settings.session_ttl_hours)
    app_session = AppSession(
        user_id=user.id,
        expires_at=expires_at,
        redirect_path="/portal",
    )
    db.add(app_session)
    db.commit()

    _set_session_cookie(response, settings, app_session.id)
    return UserProfile(
        user_id=user.id,
        display_name=user.display_name,
        roles=assigned_roles,
    )


@router.get("/api/v1/auth/tongji/status", response_model=TongjiAuthStatusResponse)
def get_tongji_auth_status(
    request: Request,
    response: Response,
    probe: bool = Query(default=False),
    force: bool = Query(default=False),
    auto_restore: bool = Query(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiAuthStatusResponse:
    """Return app session and Tongji IAM site statuses without spawning Chrome by default."""
    user_profile = _resolve_optional_user(request, db, settings, response=response)
    runner = get_runner()
    cli_installed = runner.is_installed()

    if not probe:
        sites, checked_at, is_fresh = read_cached_site_statuses(cli_installed)
        if (
            user_profile is not None
            and user_profile.display_name not in DEMO_DISPLAY_NAMES
            and cli_installed
            and not _is_official_authenticated(sites)
            and sites.get("jw") != "login_required"
            and sites.get("canvas") != "login_required"
            and is_live_cli_runner(runner)
        ):
            spawn_personal_cache_warmup(runner)
    elif not cli_installed:
        is_fresh = False
        sites = default_site_statuses(cli_installed=False)
        checked_at = utc_iso_now()
    else:
        cached_sites, cached_at, is_fresh = read_cached_site_statuses(cli_installed=True)
        if is_fresh and not force:
            sites, checked_at = cached_sites, cached_at
        else:
            # Release pooled DB connection before potentially slow browser subprocess.
            release_read_session_if_clean(db)
            sites, checked_at = _run_singleflight_status_probe(runner)
            is_fresh = True

    if _is_official_authenticated(sites) and is_fresh:
        if user_profile is None and auto_restore:
            user_profile = _issue_tongji_iam_session(db, settings, response)
        if probe or (auto_restore and user_profile is not None):
            spawn_personal_cache_warmup(runner)

    return TongjiAuthStatusResponse(
        app_authenticated=user_profile is not None,
        user=user_profile,
        cli_installed=cli_installed,
        cli_bundled=_is_runner_bundled(runner),
        sites=sites,
        checked_at=checked_at,
    )


@router.post("/api/v1/auth/tongji/login", response_model=TongjiAuthStatusResponse)
def login_with_tongji_iam(
    payload: TongjiLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiAuthStatusResponse:
    """Verify or trigger official Tongji unified SSO via local tongji-cli and issue session."""
    runner = get_runner()
    cli_installed = runner.is_installed()
    cli_bundled = _is_runner_bundled(runner)

    # Never pass `--site all` to tongji-cli; bare `status` / `login` performs unified Tongji SSO
    # covering `jw` + `canvas` cleanly in one browser step.
    release_read_session_if_clean(db)
    status_args = ["status"] if payload.site == "all" else ["status", "--site", payload.site]
    login_args = ["login"] if payload.site == "all" else ["login", "--site", payload.site]

    status_result = runner.run(status_args)
    observed = _extract_site_statuses(status_result.payload)
    checked_at = status_result.fetched_at

    if not _login_succeeded(observed, payload.site) and payload.interactive:
        login_result = runner.run(login_args)
        login_observed = _extract_site_statuses(login_result.payload)
        observed.update(login_observed)
        checked_at = login_result.fetched_at

    if _login_succeeded(observed, payload.site) and payload.site != "space":
        runner.clear_cache()
    if observed:
        merged_sites, checked_at = record_site_statuses(observed, checked_at=checked_at)
    else:
        fallback_state = status_result.status if cli_installed else "unavailable"
        target_sites = OFFICIAL_AUTH_SITES if payload.site == "all" else (payload.site,)
        merged_sites, checked_at = record_site_statuses(
            {site: fallback_state for site in target_sites},
            checked_at=checked_at,
        )

    if not _login_succeeded(observed, payload.site):
        raise AppError(
            401,
            "TONGJI_IAM_LOGIN_REQUIRED",
            "尚未完成同济统一身份认证，请在官方认证窗口登录后重试",
        )

    user_profile = _issue_tongji_iam_session(db, settings, response, payload.display_name)
    spawn_personal_cache_warmup(runner)

    return TongjiAuthStatusResponse(
        app_authenticated=True,
        user=user_profile,
        cli_installed=cli_installed,
        cli_bundled=cli_bundled,
        sites=merged_sites,
        checked_at=checked_at,
    )


def _login_succeeded(sites: dict[str, str], target_site: str) -> bool:
    if target_site == "all":
        return _is_official_authenticated(sites)
    return sites.get(target_site) == "authenticated"


def _login_message(sites: dict[str, str], target_site: str) -> str:
    if target_site == "space":
        return "已连接空间预约"
    if sites.get("jw") != "authenticated":
        return "已连接 Canvas，教务尚未连接"
    if sites.get("canvas") in {"unverified", "unreachable"}:
        return "已连接教务，正在同步 Canvas"
    if sites.get("canvas") != "authenticated":
        return "已连接教务，Canvas 尚未连接"
    return "已登录，正在同步课表和 Canvas"


def _run_tongji_login_worker(
    *,
    flow: _TongjiLoginFlowState,
    runner: TongjiCliRunner,
    login_args: list[str],
) -> None:
    def browser_ready() -> None:
        with _LOGIN_FLOW_LOCK:
            if flow.phase == "launching_browser":
                flow.phase = "waiting_user_login"
                flow.message = "请在同济认证窗口完成登录"
                flow.updated_at = utc_iso_now()

    try:
        result = runner.run(
            login_args, on_browser_ready=browser_ready, cancel_event=flow.cancel_event
        )
    except Exception:
        logger.warning("background tongji login worker failed", exc_info=True)
        with _LOGIN_FLOW_LOCK:
            if not flow.cancel_event.is_set():
                flow.phase = "failed"
                flow.message = "同济统一身份认证启动失败，请重试"
                flow.updated_at = utc_iso_now()
        return

    observed = _extract_site_statuses(result.payload)
    authenticated = _login_succeeded(observed, flow.site)
    if not observed:
        targets = OFFICIAL_AUTH_SITES if flow.site == "all" else (flow.site,)
        observed = {site: result.status for site in targets}
    with _LOGIN_FLOW_LOCK:
        if flow.cancel_event.is_set():
            return
        if authenticated and flow.site != "space":
            runner.clear_cache()
        flow.sites, flow.updated_at = record_site_statuses(observed, checked_at=result.fetched_at)
        if not authenticated:
            flow.phase = "failed"
            notice = result.notice or ""
            if not notice or "校园服务暂未返回有效结构化数据" in notice:
                notice = "未能确认登录状态，请重新打开同济认证窗口"
            flow.message = notice
            return
        flow.phase = "authenticated"
        flow.message = _login_message(flow.sites, flow.site)

    if flow.site != "space":
        spawn_personal_cache_warmup(runner)


@router.post("/api/v1/auth/tongji/login/start", response_model=TongjiLoginProgressResponse)
def start_tongji_login_flow(
    request: Request,
    response: Response,
    payload: TongjiLoginRequest = Body(default_factory=TongjiLoginRequest),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiLoginProgressResponse:
    """Start the official login directly. The CLI reports when its window is ready."""
    global _LOGIN_FLOW_STATE
    runner = get_runner()
    cli_installed = runner.is_installed()
    user_profile = _resolve_optional_user(request, db, settings)
    sites, _checked_at, is_fresh = read_cached_site_statuses(cli_installed)
    now = utc_iso_now()

    with _LOGIN_FLOW_LOCK:
        flow = _LOGIN_FLOW_STATE
        if flow.phase in ("launching_browser", "waiting_user_login"):
            if payload.display_name and not flow.display_name:
                flow.display_name = payload.display_name
            return _login_progress(flow, runner, user_profile, sites)

        flow = _TongjiLoginFlowState(
            flow_id=str(uuid.uuid4()),
            started_at=now,
            updated_at=now,
            site=payload.site,
            display_name=payload.display_name,
            sites=sites,
        )
        if not cli_installed:
            flow.phase = "failed"
            flow.message = "未检测到内置 tongji 认证引擎，请检查运行环境"
        elif is_fresh and _are_target_sites_authenticated(sites, payload.site):
            flow.phase = "authenticated"
            flow.message = _login_message(sites, payload.site)
        else:
            flow.phase = "launching_browser"
            flow.message = "正在打开同济认证窗口…"
        _LOGIN_FLOW_STATE = flow
        progress = _login_progress(flow, runner, user_profile, sites)

    if flow.phase == "authenticated":
        if (
            user_profile is None
            or user_profile.display_name in DEMO_DISPLAY_NAMES
            or payload.display_name
        ):
            progress.user = _issue_tongji_iam_session(db, settings, response, payload.display_name)
        progress.app_authenticated = True
        if flow.site != "space":
            spawn_personal_cache_warmup(runner)
    elif flow.phase == "launching_browser":
        target = payload.site
        if target == "all" and is_fresh and sites.get("jw") == "authenticated":
            target = "canvas"
        login_args = ["login"] if target == "all" else ["login", "--site", target]
        threading.Thread(
            target=_run_tongji_login_worker,
            kwargs={"flow": flow, "runner": runner, "login_args": login_args},
            name=f"tongji-sso-login-{flow.flow_id[:8]}",
            daemon=True,
        ).start()
    return progress


def _login_progress(
    flow: _TongjiLoginFlowState,
    runner: TongjiCliRunner,
    user: UserProfile | None,
    sites: dict[str, str],
) -> TongjiLoginProgressResponse:
    return TongjiLoginProgressResponse(
        flow_id=flow.flow_id,
        phase=flow.phase,
        message=flow.message,
        started_at=flow.started_at,
        updated_at=flow.updated_at,
        app_authenticated=user is not None,
        user=user,
        cli_installed=runner.is_installed(),
        cli_bundled=_is_runner_bundled(runner),
        sites=flow.sites | sites,
    )


@router.get("/api/v1/auth/tongji/login/progress", response_model=TongjiLoginProgressResponse)
def get_tongji_login_progress(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiLoginProgressResponse:
    """Issue the application session after the active worker confirms authentication."""
    runner = get_runner()
    user = _resolve_optional_user(request, db, settings)
    with _LOGIN_FLOW_LOCK:
        flow = _LOGIN_FLOW_STATE
        sites, _, fresh = read_cached_site_statuses(runner.is_installed())
        progress = _login_progress(flow, runner, user, sites)

    if progress.phase == "authenticated" and (
        user is None or user.display_name in DEMO_DISPLAY_NAMES
    ):
        if not fresh or not _login_succeeded(sites, flow.site):
            progress.phase = "failed"
            progress.message = "登录状态已失效，请重新认证"
        else:
            progress.user = _issue_tongji_iam_session(db, settings, response, flow.display_name)
            progress.app_authenticated = True
    return progress


@router.post("/api/v1/auth/tongji/login/cancel", response_model=TongjiLoginProgressResponse)
def cancel_tongji_login_flow(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiLoginProgressResponse:
    """Stop a queued or open login without affecting other browser queries."""
    runner = get_runner()
    user = _resolve_optional_user(request, db, settings)
    cached_sites, _, _ = read_cached_site_statuses(runner.is_installed())
    with _LOGIN_FLOW_LOCK:
        flow = _LOGIN_FLOW_STATE
        flow.cancel_event.set()
        flow.phase = "cancelled"
        flow.message = "已取消本次登录等待"
        flow.updated_at = utc_iso_now()
        return _login_progress(flow, runner, user, cached_sites)
