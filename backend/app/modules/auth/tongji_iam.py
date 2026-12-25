"""DES-01 Tongji Unified Identity Authentication endpoints backed by tongji-cli."""

from __future__ import annotations

import datetime as dt
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.privacy import hash_campus_uid
from app.modules.auth.router import UserProfile
from app.modules.campus_adapter.runner import get_runner
from app.modules.campus_adapter.schemas import utc_iso_now
from app.persistence.database import get_db
from app.persistence.models import AppSession, User, UserRole, utcnow
from app.persistence.seed import seed_fixed_roles

router = APIRouter(tags=["DES-01 Tongji IAM"])

TONGJI_IAM_SUBJECT_KEY = "tongji-iam:local-profile"
TONGJI_IAM_DEFAULT_DISPLAY_NAME = "同济统一认证用户"
TONGJI_IAM_DEFAULT_ROLES: tuple[str, ...] = ("user", "organizer", "kb_admin")
CORE_SITE_KEYS: tuple[str, ...] = ("jw", "canvas", "space", "card")
OFFICIAL_AUTH_SITES: tuple[str, ...] = ("jw", "canvas")
STATUS_PROBE_CACHE_TTL_SECONDS: float = 60.0


class TongjiAuthStatusResponse(BaseModel):
    """Combined application session and Tongji IAM site authentication state."""

    app_authenticated: bool
    user: UserProfile | None = None
    cli_installed: bool
    sites: dict[str, str]
    checked_at: str


class TongjiLoginRequest(BaseModel):
    """Request body for Tongji unified identity login via local tongji-cli browser."""

    site: Literal["jw", "canvas", "all"] = "jw"
    interactive: bool = True
    display_name: str | None = Field(default=None, max_length=64)


@dataclass(slots=True)
class _SiteStatusCache:
    sites: dict[str, str]
    checked_at: str
    expires_at: float
    probed: bool


_STATUS_CACHE_LOCK = threading.Lock()
_STATUS_CACHE: _SiteStatusCache | None = None


def _default_sites(cli_installed: bool) -> dict[str, str]:
    default_state = "unverified" if cli_installed else "unavailable"
    return {site: default_state for site in CORE_SITE_KEYS}


def reset_tongji_status_cache() -> None:
    """Clear the in-memory Tongji site status cache (primarily for tests)."""
    global _STATUS_CACHE
    with _STATUS_CACHE_LOCK:
        _STATUS_CACHE = None


def record_site_statuses(
    updates: dict[str, str],
    *,
    checked_at: str | None = None,
    ttl_seconds: float = STATUS_PROBE_CACHE_TTL_SECONDS,
) -> tuple[dict[str, str], str]:
    """Merge observed Tongji site statuses into the 60s status cache."""
    global _STATUS_CACHE
    ts = checked_at or utc_iso_now()
    now_mono = time.monotonic()
    with _STATUS_CACHE_LOCK:
        merged = (
            dict(_STATUS_CACHE.sites)
            if _STATUS_CACHE is not None
            else {site: "unverified" for site in CORE_SITE_KEYS}
        )
        for site, state in updates.items():
            merged[site] = state
        for core_site in CORE_SITE_KEYS:
            merged.setdefault(core_site, "unverified")
        _STATUS_CACHE = _SiteStatusCache(
            sites=merged,
            checked_at=ts,
            expires_at=now_mono + ttl_seconds,
            probed=True,
        )
        return dict(merged), ts


def _read_cached_statuses(cli_installed: bool) -> tuple[dict[str, str], str, bool]:
    """Return `(sites, checked_at, is_fresh)` without invoking any subprocess."""
    now_mono = time.monotonic()
    with _STATUS_CACHE_LOCK:
        if _STATUS_CACHE is None:
            return _default_sites(cli_installed), utc_iso_now(), False
        sites = dict(_STATUS_CACHE.sites)
        for core_site in CORE_SITE_KEYS:
            sites.setdefault(core_site, "unverified" if cli_installed else "unavailable")
        return sites, _STATUS_CACHE.checked_at, now_mono < _STATUS_CACHE.expires_at


def _extract_site_statuses(payload: dict[str, Any] | None) -> dict[str, str]:
    if not payload:
        return {}
    extracted: dict[str, str] = {}
    for site, entry in payload.items():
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


@router.get("/api/v1/auth/tongji/status", response_model=TongjiAuthStatusResponse)
def get_tongji_auth_status(
    request: Request,
    probe: bool = Query(default=False),
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiAuthStatusResponse:
    """Return app session and Tongji IAM site statuses without spawning Chrome by default."""
    user_profile = _resolve_optional_user(request, db, settings)
    runner = get_runner()
    cli_installed = runner.is_installed()

    if not probe:
        sites, checked_at, _fresh = _read_cached_statuses(cli_installed)
        return TongjiAuthStatusResponse(
            app_authenticated=user_profile is not None,
            user=user_profile,
            cli_installed=cli_installed,
            sites=sites,
            checked_at=checked_at,
        )

    if not cli_installed:
        return TongjiAuthStatusResponse(
            app_authenticated=user_profile is not None,
            user=user_profile,
            cli_installed=False,
            sites=_default_sites(cli_installed=False),
            checked_at=utc_iso_now(),
        )

    cached_sites, cached_at, is_fresh = _read_cached_statuses(cli_installed=True)
    if is_fresh and not force:
        return TongjiAuthStatusResponse(
            app_authenticated=user_profile is not None,
            user=user_profile,
            cli_installed=True,
            sites=cached_sites,
            checked_at=cached_at,
        )

    result = runner.run(["status"])
    observed = _extract_site_statuses(result.payload)
    if not observed:
        observed = {"jw": result.status, "canvas": result.status}
    merged_sites, checked_at = record_site_statuses(observed, checked_at=result.fetched_at)
    return TongjiAuthStatusResponse(
        app_authenticated=user_profile is not None,
        user=user_profile,
        cli_installed=True,
        sites=merged_sites,
        checked_at=checked_at,
    )


@router.post("/api/v1/auth/tongji/login", response_model=TongjiAuthStatusResponse)
def login_with_tongji_iam(
    payload: TongjiLoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TongjiAuthStatusResponse:
    """Verify or trigger official Tongji IAM login via tongji-cli and issue an app session."""
    runner = get_runner()
    cli_installed = runner.is_installed()

    status_result = runner.run(["status", "--site", payload.site])
    observed = _extract_site_statuses(status_result.payload)
    checked_at = status_result.fetched_at

    def _is_official_authenticated(site_states: dict[str, str]) -> bool:
        return any(site_states.get(site) == "authenticated" for site in OFFICIAL_AUTH_SITES)

    if not _is_official_authenticated(observed) and payload.interactive:
        login_result = runner.run(["login", "--site", payload.site])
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

    user, assigned_roles = _upsert_tongji_iam_user(db, settings, payload.display_name)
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

    return TongjiAuthStatusResponse(
        app_authenticated=True,
        user=UserProfile(
            user_id=user.id,
            display_name=user.display_name,
            roles=assigned_roles,
        ),
        cli_installed=cli_installed,
        sites=merged_sites,
        checked_at=checked_at,
    )
