"""Shared pytest fixtures supporting both PostgreSQL 16 + pgvector (CI) and SQLite (local)."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.main import create_app
from app.persistence.database import build_engine, reset_session_factory
from app.persistence.models import Base
from app.persistence.seed import seed_fixed_roles


def _truncate_all_tables(session: Session) -> None:
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        table_list = ", ".join(f'"{name}"' for name in Base.metadata.tables)
        session.execute(text(f"TRUNCATE TABLE {table_list} RESTART IDENTITY CASCADE"))
    else:
        session.execute(text("PRAGMA foreign_keys=OFF"))
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.execute(text("PRAGMA foreign_keys=ON"))
    session.commit()


@pytest.fixture()
def db_session_factory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[sessionmaker[Session], None, None]:
    env_url = os.environ.get("DATABASE_URL", "")
    use_postgres = env_url.startswith("postgresql")

    if use_postgres:
        db_url = env_url
    else:
        db_file = tmp_path / "test_campus_rag.db"
        db_url = f"sqlite+pysqlite:///{db_file}"
        monkeypatch.setenv("DATABASE_URL", db_url)

    monkeypatch.setenv("AUTH_MODE", "mock")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("CAMPUS_UID_HASH_SALT", "test-salt-value-123456")
    get_settings.cache_clear()

    engine = build_engine(db_url)
    if not use_postgres:
        Base.metadata.create_all(bind=engine)

    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    reset_session_factory(factory)

    with factory() as session:
        _truncate_all_tables(session)
        seed_fixed_roles(session)

    yield factory

    with factory() as session:
        _truncate_all_tables(session)
        seed_fixed_roles(session)
    reset_session_factory(None)
    get_settings.cache_clear()
    engine.dispose()


@pytest.fixture()
def db_session(db_session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    with db_session_factory() as session:
        yield session


@pytest.fixture()
def client(db_session_factory: sessionmaker[Session]) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
