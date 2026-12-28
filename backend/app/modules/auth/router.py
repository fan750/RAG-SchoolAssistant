"""DES-01 authentication, role management, and audit log endpoints."""

from __future__ import annotations

import base64
import datetime as dt
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.privacy import hash_campus_uid
from app.external_gateways.interfaces import OAuthProvider
from app.external_gateways.mocks import MockOAuthProvider
from app.modules.auth.guard import (
    AuthenticatedActor,
    require_authenticated_actor,
    require_roles,
)
from app.persistence.database import get_db
from app.persistence.models import (
    FIXED_ROLE_CODES,
    AppSession,
    AuditLog,
    User,
    UserRole,
    utcnow,
)
from app.persistence.seed import seed_fixed_roles

router = APIRouter(tags=["DES-01 Auth"])
_REQUIRE_SYS_ADMIN = require_roles("sys_admin")


class UserProfile(BaseModel):
    user_id: uuid.UUID
    display_name: str
    roles: list[str]


class UpdateUserRolesRequest(BaseModel):
    roles: list[str] = Field(min_length=1)


class AuditLogItem(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    target_type: str
    target_id: str
    action: str
    summary_json: dict[str, Any]
    created_at: dt.datetime


def _sanitize_redirect_path(raw: str | None) -> str:
    if raw and raw.startswith("/") and not raw.startswith("//"):
        return raw
    return "/portal"


def _encode_state(redirect_path: str) -> str:
    return base64.urlsafe_b64encode(redirect_path.encode("utf-8")).decode("ascii")


def _decode_state(state: str | None) -> str:
    if not state:
        return "/portal"
    try:
        decoded = base64.urlsafe_b64decode(state.encode("ascii")).decode("utf-8")
        return _sanitize_redirect_path(decoded)
    except Exception:
        return "/portal"


def get_oauth_provider(settings: Settings = Depends(get_settings)) -> OAuthProvider:
    if settings.auth_mode == "mock":
        return MockOAuthProvider()
    raise AppError(503, "OAUTH_NOT_CONFIGURED", "校方统一身份认证适配器尚未配置")


@router.get("/api/v1/auth/login")
def auth_login_redirect(
    redirect_path: str | None = Query(default=None),
    provider: OAuthProvider = Depends(get_oauth_provider),
) -> RedirectResponse:
    safe_redirect = _sanitize_redirect_path(redirect_path)
    authorize_url = provider.build_authorize_url(state=_encode_state(safe_redirect))
    return RedirectResponse(url=authorize_url, status_code=302)


@router.get("/api/v1/auth/callback")
def auth_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    provider: OAuthProvider = Depends(get_oauth_provider),
) -> RedirectResponse:
    if error or not code:
        raise AppError(401, "OAUTH_CALLBACK_FAILED", "统一身份认证已取消或未完成")

    try:
        identity = provider.exchange_code(code)
    except ValueError as exc:
        raise AppError(401, "OAUTH_CODE_INVALID", "认证授权码无效") from exc

    seed_fixed_roles(db)
    uid_hash = hash_campus_uid(identity.campus_uid, settings.campus_uid_hash_salt)
    user = db.scalar(select(User).where(User.campus_uid_hash == uid_hash))
    if user is None:
        user = User(
            campus_uid_hash=uid_hash,
            display_name=identity.display_name,
            status="active",
        )
        db.add(user)
        db.flush()
        for role_code in identity.initial_roles:
            db.add(UserRole(user_id=user.id, role_code=role_code))
    else:
        existing_roles = set(
            db.scalars(select(UserRole.role_code).where(UserRole.user_id == user.id)).all()
        )
        if not existing_roles:
            for role_code in identity.initial_roles:
                db.add(UserRole(user_id=user.id, role_code=role_code))

    redirect_target = _decode_state(state)
    expires_at = utcnow() + dt.timedelta(hours=settings.session_ttl_hours)
    app_session = AppSession(
        user_id=user.id,
        expires_at=expires_at,
        redirect_path=redirect_target,
    )
    db.add(app_session)
    db.commit()

    response = RedirectResponse(url=redirect_target, status_code=302)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=str(app_session.id),
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    return response


@router.post("/api/v1/auth/logout", status_code=204)
def auth_logout(
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    app_session = db.get(AppSession, actor.session_id)
    if app_session is not None and app_session.revoked_at is None:
        app_session.revoked_at = utcnow()
        db.commit()
    # Both HUD windows use the same local IAM profile and status cache.
    from app.modules.auth.tongji_iam import reset_tongji_status_cache
    from app.modules.campus_adapter.runner import get_runner

    reset_tongji_status_cache()
    get_runner().clear_cache()
    response = Response(status_code=204)
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    return response


@router.get("/api/v1/auth/me", response_model=UserProfile)
def auth_get_current_user(
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
) -> UserProfile:
    return UserProfile(
        user_id=actor.user_id,
        display_name=actor.display_name,
        roles=sorted(actor.roles),
    )


@router.put("/api/v1/admin/users/{user_id}/roles", response_model=UserProfile)
def admin_update_user_roles(
    user_id: uuid.UUID,
    payload: UpdateUserRolesRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_SYS_ADMIN),
    db: Session = Depends(get_db),
) -> UserProfile:
    invalid_roles = [code for code in payload.roles if code not in FIXED_ROLE_CODES]
    if invalid_roles:
        raise AppError(
            400,
            "INVALID_ROLE_CODE",
            "仅允许分配五类固定角色，不支持自定义角色",
            detail={"invalid_roles": invalid_roles},
        )

    target_user = db.get(User, user_id)
    if target_user is None:
        raise AppError(404, "USER_NOT_FOUND", "目标用户不存在")

    seed_fixed_roles(db)
    previous_roles = sorted(
        db.scalars(select(UserRole.role_code).where(UserRole.user_id == target_user.id)).all()
    )
    new_roles = sorted(set(payload.roles))

    db.execute(delete(UserRole).where(UserRole.user_id == target_user.id))
    for role_code in new_roles:
        db.add(UserRole(user_id=target_user.id, role_code=role_code))

    db.add(
        AuditLog(
            actor_user_id=actor.user_id,
            target_type="user",
            target_id=str(target_user.id),
            action="update_roles",
            summary_json={"before": previous_roles, "after": new_roles},
        )
    )
    db.commit()

    return UserProfile(
        user_id=target_user.id,
        display_name=target_user.display_name,
        roles=new_roles,
    )


@router.get("/api/v1/admin/audit-logs", response_model=list[AuditLogItem])
def admin_list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    _actor: AuthenticatedActor = Depends(_REQUIRE_SYS_ADMIN),
    db: Session = Depends(get_db),
) -> list[AuditLogItem]:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        AuditLogItem(
            id=row.id,
            actor_user_id=row.actor_user_id,
            target_type=row.target_type,
            target_id=row.target_id,
            action=row.action,
            summary_json=row.summary_json,
            created_at=row.created_at,
        )
        for row in rows
    ]
