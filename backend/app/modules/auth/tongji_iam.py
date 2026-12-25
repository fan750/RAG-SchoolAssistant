"""DES-01 Tongji Unified Identity Authentication endpoints backed by tongji-cli."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.privacy import hash_campus_uid
from app.modules.auth.router import UserProfile
from app.modules.campus_adapter.runner import (
    CORE_SITE_KEYS,
    STATUS_PROBE_CACHE_TTL_SECONDS,
    default_site_statuses,
    get_runner,
    read_cached_site_statuses,
    record_site_statuses,
    reset_site_status_cache,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.hud.student_board import spawn_personal_cache_warmup
from app.persistence.database import get_db
from app.persistence.models import AppSession, User, UserRole, utcnow
from app.persistence.seed import seed_fixed_roles

router = APIRouter(tags=["DES-01 Tongji IAM"])

TONGJI_IAM_SUBJECT_KEY = "tongji-iam:local-profile"
TONGJI_IAM_DEFAULT_DISPLAY_NAME = "同济统一认证用户"
TONGJI_IAM_DEFAULT_ROLES: tuple[str, ...] = ("user", "organizer", "kb_admin")
OFFICIAL_AUTH_SITES: tuple[str, ...] = ("jw", "canvas")

__all__ = [
    "CORE_SITE_KEYS",
    "OFFICIAL_AUTH_SITES",
    "STATUS_PROBE_CACHE_TTL_SECONDS",
    "TONGJI_IAM_DEFAULT_DISPLAY_NAME",
    "TONGJI_IAM_DEFAULT_ROLES",
    "TONGJI_IAM_SUBJECT_KEY",
    "TongjiAuthStatusResponse",
    "TongjiLoginRequest",
    "record_site_statuses",
    "reset_tongji_status_cache",
    "router",
]


class TongjiAuthStatusResponse(BaseModel):
    """Combined application session and Tongji IAM site authentication state."""

    app_authenticated: bool
    user: UserProfile | None = None
    cli_installed: bool
    sites: dict[str, str]
    checked_at: str


class TongjiLoginRequest(BaseModel):
    """Request body for Tongji unified identity login via local tongji-cli browser."""

    site: Literal["jw", "canvas", "all"] = "all"
    interactive: bool = True
    display_name: str | None = Field(default=None, max_length=64)


def reset_tongji_status_cache() -> None:
    """Clear the in-memory Tongji site status cache (primarily for tests)."""
    reset_site_status_cache()


_KNOWN_TONGJI_SITES: frozenset[str] = frozenset(
    {"jw", "canvas", "space", "card", "library", "service", "stadium", "media", "yourtj"}
)


def _is_official_authenticated(site_states: dict[str, str]) -> bool:
    return any(site_states.get(site) == "authenticated" for site in OFFICIAL_AUTH_SITES)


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
) -> UserProfile | None:
    """Resolve current user from `campus_session` cookie without raising 401 on absence."""
    raw_session_id = request.cookies.get(settings.session_cookie_name)
    if not raw_session_id:
        return None
    try:
        session_uuid = uuid.UUID(raw_session_id)
    except ValueError:
        return None

    app_session = db.get(AppSession, session_uuid)
    if (
        app_session is None
        or app_session.revoked_at is not None
        or _as_utc(app_session.expires_at) <= utcnow()
    ):
        return None

    user = db.get(User, app_session.user_id)
    if user is None or user.status != "active":
        return None

    role_rows = db.scalars(select(UserRole.role_code).where(UserRole.user_id == user.id)).all()
    return UserProfile(
        user_id=user.id,
        display_name=user.display_name,
        roles=sorted(role_rows),
    )


def _upsert_tongji_iam_user(
    db: Session,
    settings: Settings,
    display_name: str | None,
) -> tuple[User, list[str]]:
    seed_fixed_roles(db)
    uid_hash = hash_campus_uid(TONGJI_IAM_SUBJECT_KEY, settings.campus_uid_hash_salt)
    cleaned_name = display_name.strip() if display_name and display_name.strip() else None

    user = db.scalar(select(User).where(User.campus_uid_hash == uid_hash))
    if user is None:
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

    response.set_cookie(
        key=settings.session_cookie_name,
        value=str(app_session.id),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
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
    user_profile = _resolve_optional_user(request, db, settings)
    runner = get_runner()
    cli_installed = runner.is_installed()

    if not probe:
        sites, checked_at, _fresh = read_cached_site_statuses(cli_installed)
    elif not cli_installed:
        sites = default_site_statuses(cli_installed=False)
        checked_at = utc_iso_now()
    else:
        cached_sites, cached_at, is_fresh = read_cached_site_statuses(cli_installed=True)
        if is_fresh and not force:
            sites, checked_at = cached_sites, cached_at
        else:
            result = runner.run(["status"])
            observed = _extract_site_statuses(result.payload)
            if not observed:
                observed = {"jw": result.status, "canvas": result.status}
            sites, checked_at = record_site_statuses(observed, checked_at=result.fetched_at)

    if user_profile is None and auto_restore and _is_official_authenticated(sites):
        user_profile = _issue_tongji_iam_session(db, settings, response)
        spawn_personal_cache_warmup(runner)

    return TongjiAuthStatusResponse(
        app_authenticated=user_profile is not None,
        user=user_profile,
        cli_installed=cli_installed,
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

    # Never pass `--site all` to tongji-cli; bare `status` / `login` performs unified Tongji SSO
    # covering `jw` + `canvas` cleanly in one browser step.
    status_args = ["status"] if payload.site == "all" else ["status", "--site", payload.site]
    login_args = ["login"] if payload.site == "all" else ["login", "--site", payload.site]

    status_result = runner.run(status_args)
    observed = _extract_site_statuses(status_result.payload)
    checked_at = status_result.fetched_at

    if not _is_official_authenticated(observed) and payload.interactive:
        login_result = runner.run(login_args)
        login_observed = _extract_site_statuses(login_result.payload)
        observed.update(login_observed)
        checked_at = login_result.fetched_at

    if observed:
        merged_sites, checked_at = record_site_statuses(observed, checked_at=checked_at)
    else:
        fallback_state = status_result.status if cli_installed else "unavailable"
        target_sites = OFFICIAL_AUTH_SITES if payload.site == "all" else (payload.site,)
        merged_sites, checked_at = record_site_statuses(
            {site: fallback_state for site in target_sites},
            checked_at=checked_at,
        )

    if not _is_official_authenticated(observed):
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
        sites=merged_sites,
        checked_at=checked_at,
    )
