"""Database engine and session lifecycle management."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


def build_engine(database_url: str) -> Engine:
    connect_args: dict[str, Any] = {}
    engine_kwargs: dict[str, Any] = {}
    is_sqlite = database_url.startswith("sqlite")
    use_wal = is_sqlite and ":memory:" not in database_url and "mode=memory" not in database_url
    if is_sqlite:
        connect_args["check_same_thread"] = False
    if use_wal:
        engine_kwargs["pool_use_lifo"] = True
        engine_kwargs["pool_size"] = 24
        engine_kwargs["max_overflow"] = 48
        engine_kwargs["pool_timeout"] = 15

    engine = create_engine(
        database_url,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
        **engine_kwargs,
    )

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _configure_sqlite_connection(
            dbapi_connection: Any,
            _connection_record: Any,
        ) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
                if use_wal:
                    cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA temp_store=MEMORY")
                cursor.execute("PRAGMA cache_size=-64000")
                cursor.execute("PRAGMA mmap_size=268435456")
            finally:
                cursor.close()

    return engine


def build_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


_DEFAULT_SESSION_FACTORY: sessionmaker[Session] | None = None


def get_session_factory() -> sessionmaker[Session]:
    global _DEFAULT_SESSION_FACTORY
    if _DEFAULT_SESSION_FACTORY is None:
        _DEFAULT_SESSION_FACTORY = build_session_factory()
    return _DEFAULT_SESSION_FACTORY


def reset_session_factory(factory: sessionmaker[Session] | None = None) -> None:
    global _DEFAULT_SESSION_FACTORY
    _DEFAULT_SESSION_FACTORY = factory


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def release_read_session_if_clean(db: Session) -> None:
    """Return a clean file-backed read session to the pool before slow subprocess/network I/O."""
    if db.new or db.dirty or db.deleted:
        return
    bind = db.get_bind()
    if not isinstance(bind, Engine):
        return
    url_text = str(bind.url)
    if ":memory:" in url_text or "mode=memory" in url_text:
        return
    db.close()
