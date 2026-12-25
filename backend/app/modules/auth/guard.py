"""GuardG0 session validation and RBAC dependencies (DES-01) with per-Engine L1 actor cache."""

from __future__ import annotations

import datetime as dt
import re
import threading
import uuid
import weakref
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import Connection, Engine, event, select
from sqlalchemy.orm import ORMExecuteState, Session, UOWTransaction
from sqlalchemy.sql.elements import TextClause

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.persistence.database import get_db
from app.persistence.models import AppSession, User, UserRole, utcnow

_MAX_CACHED_SESSIONS_PER_ENGINE = 4096

_AUTH_TRACKED_MODELS: tuple[type[Any], ...] = (AppSession, User, UserRole)
_AUTH_TRACKED_TABLE_NAMES: frozenset[str] = frozenset(
    {
        AppSession.__tablename__,
        User.__tablename__,
        UserRole.__tablename__,
    }
)
_WRITE_SQL_RE = re.compile(
    r"\b(?:insert|update|delete|truncate|replace|drop|alter)\b",
    re.IGNORECASE,
)

_AUTH_SESSION_TOUCHED_KEY = "_auth_actor_cache_touched"
_AUTH_CONN_DATA_VERSION_KEY = "_auth_actor_cache_sqlite_dv"

_AUTH_EPOCH_LOCK = threading.Lock()
_AUTH_MUTATION_EPOCH = 0

_AUTH_SQL_STAMP_QUERY = """
SELECT
    s.c_all,
    s.c_rev,
    s.m_rev,
    s.min_exp,
    s.max_exp,
    u.c_all,
    u.c_inact,
    u.names,
    r.c_all,
    r.roles
FROM
    (
        SELECT
            count(*) AS c_all,
            count(revoked_at) AS c_rev,
            max(revoked_at) AS m_rev,
            min(expires_at) AS min_exp,
            max(expires_at) AS max_exp
        FROM app_sessions
    ) AS s,
    (
        SELECT
            count(*) AS c_all,
            coalesce(sum(CASE WHEN status != 'active' THEN 1 ELSE 0 END), 0) AS c_inact,
            coalesce(group_concat(display_name, '|'), '') AS names
        FROM users
    ) AS u,
    (
        SELECT
            count(*) AS c_all,
            coalesce(group_concat(role_code, ','), '') AS roles
        FROM user_roles
    ) AS r
"""


@dataclass(frozen=True, slots=True)
class AuthenticatedActor:
    user_id: uuid.UUID
    display_name: str
    roles: frozenset[str]
    session_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class _CachedSessionActor:
    actor: AuthenticatedActor
    expires_at_utc: dt.datetime
    local_auth_epoch: int


@dataclass(slots=True)
class _EngineAuthCache:
    lock: threading.RLock = field(default_factory=threading.RLock)
    sessions: dict[uuid.UUID, _CachedSessionActor] = field(default_factory=dict)
    local_epoch: int = -1
    auth_sql_stamp: tuple[Any, ...] | None = None


_ENGINE_CACHES_LOCK = threading.Lock()
_ENGINE_AUTH_CACHES: weakref.WeakKeyDictionary[Engine, _EngineAuthCache] = (
    weakref.WeakKeyDictionary()
)


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def _get_auth_mutation_epoch() -> int:
    with _AUTH_EPOCH_LOCK:
        return _AUTH_MUTATION_EPOCH


def _bump_auth_mutation_epoch() -> int:
    global _AUTH_MUTATION_EPOCH
    with _AUTH_EPOCH_LOCK:
        _AUTH_MUTATION_EPOCH += 1
        return _AUTH_MUTATION_EPOCH


def _resolve_engine(bind: Engine | Connection) -> Engine:
    if isinstance(bind, Connection):
        return bind.engine
    return bind


def _get_engine_auth_cache(engine: Engine) -> _EngineAuthCache:
    with _ENGINE_CACHES_LOCK:
        cache = _ENGINE_AUTH_CACHES.get(engine)
        if cache is None:
            cache = _EngineAuthCache()
            _ENGINE_AUTH_CACHES[engine] = cache
        return cache


def _has_tracked_auth_objects(collection: Any) -> bool:
    return any(isinstance(obj, _AUTH_TRACKED_MODELS) for obj in collection)


def _session_has_unflushed_auth_changes(session: Session) -> bool:
    if session.new and _has_tracked_auth_objects(session.new):
        return True
    if session.deleted and _has_tracked_auth_objects(session.deleted):
        return True
    if session.dirty and _has_tracked_auth_objects(session.dirty):
        return True
    return False


def _session_has_uncommitted_auth_changes(session: Session) -> bool:
    if session.info.get(_AUTH_SESSION_TOUCHED_KEY):
        return True
    return _session_has_unflushed_auth_changes(session)


def _statement_touches_auth_tables(execute_state: ORMExecuteState) -> bool:
    stmt = execute_state.statement
    if execute_state.is_insert or execute_state.is_update or execute_state.is_delete:
        table = getattr(stmt, "table", None)
        if table is not None and getattr(table, "name", None) in _AUTH_TRACKED_TABLE_NAMES:
            return True
        if any(mapper.class_ in _AUTH_TRACKED_MODELS for mapper in execute_state.all_mappers):
            return True
        return False

    if isinstance(stmt, TextClause):
        sql_text = stmt.text
        if _WRITE_SQL_RE.search(sql_text) is not None:
            lowered = sql_text.lower()
            if "truncate" in lowered or any(tbl in lowered for tbl in _AUTH_TRACKED_TABLE_NAMES):
                return True
    return False


@event.listens_for(Session, "after_flush")
def _on_auth_session_after_flush(session: Session, _flush_context: UOWTransaction) -> None:
    if _session_has_unflushed_auth_changes(session):
        session.info[_AUTH_SESSION_TOUCHED_KEY] = True
        _bump_auth_mutation_epoch()


@event.listens_for(Session, "after_commit")
def _on_auth_session_after_commit(session: Session) -> None:
    if session.info.pop(_AUTH_SESSION_TOUCHED_KEY, False):
        _bump_auth_mutation_epoch()


@event.listens_for(Session, "after_rollback")
def _on_auth_session_after_rollback(session: Session) -> None:
    if session.info.pop(_AUTH_SESSION_TOUCHED_KEY, False):
        _bump_auth_mutation_epoch()


@event.listens_for(Session, "do_orm_execute")
def _on_auth_session_do_orm_execute(execute_state: ORMExecuteState) -> None:
    if execute_state.is_select:
        return
    if _statement_touches_auth_tables(execute_state):
        execute_state.session.info[_AUTH_SESSION_TOUCHED_KEY] = True
        _bump_auth_mutation_epoch()


def _query_auth_sql_stamp(conn: Connection) -> tuple[Any, ...] | None:
    """Return a <0.04ms SQLite state stamp scoped strictly to auth tables."""
    if conn.dialect.name != "sqlite":
        return None
    row = conn.exec_driver_sql(_AUTH_SQL_STAMP_QUERY).first()
    return tuple(row) if row is not None else None


def clear_auth_actor_cache(bind: Engine | Connection | None = None) -> None:
    """Invalidate cached session actors globally or for a single SQLAlchemy Engine."""
    _bump_auth_mutation_epoch()
    if bind is None:
        with _ENGINE_CACHES_LOCK:
            caches = list(_ENGINE_AUTH_CACHES.values())
        for cache in caches:
            with cache.lock:
                cache.sessions.clear()
                cache.local_epoch = -1
                cache.auth_sql_stamp = None
        return

    engine = _resolve_engine(bind)
    with _ENGINE_CACHES_LOCK:
        target = _ENGINE_AUTH_CACHES.get(engine)
    if target is not None:
        with target.lock:
            target.sessions.clear()
            target.local_epoch = -1
            target.auth_sql_stamp = None


def _load_actor_from_db(
    session_uuid: uuid.UUID,
    db: Session,
) -> tuple[AuthenticatedActor | None, dt.datetime | None, tuple[int, str, str] | None]:
    app_session = db.get(AppSession, session_uuid)
    if app_session is None or app_session.revoked_at is not None:
        return None, None, (401, "SESSION_EXPIRED", "会话已失效，请重新登录")

    expires_at_utc = _as_utc(app_session.expires_at)
    if expires_at_utc <= utcnow():
        return None, None, (401, "SESSION_EXPIRED", "会话已失效，请重新登录")

    user = db.get(User, app_session.user_id)
    if user is None or user.status != "active":
        return None, None, (401, "USER_INACTIVE", "账号不可用")

    role_rows = db.scalars(select(UserRole.role_code).where(UserRole.user_id == user.id)).all()
    actor = AuthenticatedActor(
        user_id=user.id,
        display_name=user.display_name,
        roles=frozenset(role_rows),
        session_id=app_session.id,
    )
    return actor, expires_at_utc, None


def _resolve_session_actor(
    session_uuid: uuid.UUID,
    db: Session,
) -> tuple[AuthenticatedActor | None, tuple[int, str, str] | None]:
    if _session_has_uncommitted_auth_changes(db):
        actor, _expires_at_utc, error = _load_actor_from_db(session_uuid, db)
        return actor, error

    engine = _resolve_engine(db.get_bind())
    cache = _get_engine_auth_cache(engine)

    current_auth_stamp: tuple[Any, ...] | None = None
    is_sqlite = engine.dialect.name == "sqlite"
    if is_sqlite:
        conn = db.connection()
        raw_dv = conn.exec_driver_sql("PRAGMA data_version").scalar()
        sqlite_dv = int(raw_dv) if raw_dv is not None else None
        if sqlite_dv is not None:
            prev_dv = conn.info.get(_AUTH_CONN_DATA_VERSION_KEY)
            if prev_dv is None or prev_dv != sqlite_dv:
                conn.info[_AUTH_CONN_DATA_VERSION_KEY] = sqlite_dv
                with cache.lock:
                    has_cached = bool(cache.sessions)
                    cached_stamp = cache.auth_sql_stamp
                    cached_epoch = cache.local_epoch
                if has_cached and cached_epoch == _get_auth_mutation_epoch():
                    current_auth_stamp = _query_auth_sql_stamp(conn)
                    if cached_stamp is None or current_auth_stamp != cached_stamp:
                        new_epoch = _bump_auth_mutation_epoch()
                        with cache.lock:
                            if cache.local_epoch < new_epoch:
                                cache.sessions.clear()
                                cache.local_epoch = new_epoch
                                cache.auth_sql_stamp = current_auth_stamp

    epoch_before = _get_auth_mutation_epoch()
    need_stamp_refresh = False
    with cache.lock:
        if cache.local_epoch == epoch_before:
            cached = cache.sessions.get(session_uuid)
            if cached is not None and cached.local_auth_epoch == epoch_before:
                if cached.expires_at_utc <= utcnow():
                    cache.sessions.pop(session_uuid, None)
                    return None, (401, "SESSION_EXPIRED", "会话已失效，请重新登录")
                return cached.actor, None
            need_stamp_refresh = is_sqlite and cache.auth_sql_stamp is None
        else:
            need_stamp_refresh = is_sqlite

    actor, expires_at_utc, error = _load_actor_from_db(session_uuid, db)
    if error is not None or actor is None or expires_at_utc is None:
        return None, error

    if need_stamp_refresh and current_auth_stamp is None:
        current_auth_stamp = _query_auth_sql_stamp(db.connection())

    epoch_after = _get_auth_mutation_epoch()
    if epoch_after == epoch_before:
        with cache.lock:
            if cache.local_epoch < epoch_before:
                cache.sessions.clear()
                cache.local_epoch = epoch_before
                cache.auth_sql_stamp = current_auth_stamp
            elif cache.local_epoch == epoch_before:
                if current_auth_stamp is not None and cache.auth_sql_stamp is None:
                    cache.auth_sql_stamp = current_auth_stamp
            if cache.local_epoch == epoch_before:
                if len(cache.sessions) >= _MAX_CACHED_SESSIONS_PER_ENGINE:
                    cache.sessions.clear()
                cache.sessions[session_uuid] = _CachedSessionActor(
                    actor=actor,
                    expires_at_utc=expires_at_utc,
                    local_auth_epoch=epoch_before,
                )

    return actor, None


def resolve_optional_actor(
    request: Request,
    db: Session,
    settings: Settings,
) -> AuthenticatedActor | None:
    """Resolve authenticated actor from session cookie without raising 401."""
    raw_session_id = request.cookies.get(settings.session_cookie_name)
    if not raw_session_id:
        return None

    try:
        session_uuid = uuid.UUID(raw_session_id)
    except ValueError:
        return None

    actor, error = _resolve_session_actor(session_uuid, db)
    if error is not None:
        return None
    return actor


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

    actor, error = _resolve_session_actor(session_uuid, db)
    if error is not None or actor is None:
        status_code, code, message = error or (401, "SESSION_EXPIRED", "会话已失效，请重新登录")
        raise AppError(status_code, code, message)
    return actor


def require_roles(*allowed_roles: str) -> Callable[..., AuthenticatedActor]:
    allowed = frozenset(allowed_roles)

    def _dependency(
        actor: AuthenticatedActor = Depends(require_authenticated_actor),
    ) -> AuthenticatedActor:
        if not actor.roles.intersection(allowed):
            raise AppError(403, "FORBIDDEN", "当前角色无权执行该操作")
        return actor

    return _dependency
