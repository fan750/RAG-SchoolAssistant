"""GuardG0 session validation and RBAC dependencies (DES-01)."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.persistence.database import get_db
from app.persistence.models import AppSession, User, UserRole, utcnow


@dataclass(frozen=True, slots=True)
class AuthenticatedActor:
    user_id: uuid.UUID
    display_name: str
    roles: frozenset[str]
    session_id: uuid.UUID


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def require_authenticated_actor(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedActor:
    raw_session_id = request.cookies.get(settings.session_cookie_name)
    if not raw_session_id:
        raise AppError(401, "UNAUTHORIZED", "请先登录后再访问")

    try:
        session_uuid = uuid.UUID(raw_session_id)
    except ValueError as exc:
        raise AppError(401, "INVALID_SESSION", "会话凭据无效，请重新登录") from exc

    app_session = db.get(AppSession, session_uuid)
    if (
        app_session is None
        or app_session.revoked_at is not None
        or _as_utc(app_session.expires_at) <= utcnow()
    ):
        raise AppError(401, "SESSION_EXPIRED", "会话已失效，请重新登录")

    user = db.get(User, app_session.user_id)
    if user is None or user.status != "active":
        raise AppError(401, "USER_INACTIVE", "账号不可用")

    role_rows = db.scalars(select(UserRole.role_code).where(UserRole.user_id == user.id)).all()
    return AuthenticatedActor(
        user_id=user.id,
        display_name=user.display_name,
        roles=frozenset(role_rows),
        session_id=app_session.id,
    )


def require_roles(*allowed_roles: str) -> Callable[..., AuthenticatedActor]:
    allowed = frozenset(allowed_roles)

    def _dependency(
        actor: AuthenticatedActor = Depends(require_authenticated_actor),
    ) -> AuthenticatedActor:
        if not actor.roles.intersection(allowed):
            raise AppError(403, "FORBIDDEN", "当前角色无权执行该操作")
        return actor

    return _dependency
