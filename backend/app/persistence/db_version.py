"""Shared SQLAlchemy Engine write-generation and SQLite `PRAGMA data_version` tracker.

Unifies the SQLite connection change-detection machinery used by HUD snapshot/statistics
L1 caches and Ops eval corpus caches so each subsystem does not duplicate SQLAlchemy
commit/rollback hooks, weakref engine eviction, and `PRAGMA data_version` inspection.
"""

from __future__ import annotations

import threading
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine, event
from sqlalchemy.orm import Session


@dataclass(frozen=True, slots=True)
class SqliteConnState:
    """Point-in-time SQLite connection version snapshot for L1 cache validation."""

    bind_id: int
    conn_id: int
    data_version: int
    write_gen: int
    total_changes: int
    has_uncommitted: bool
    raw_conn: Any


def resolve_session_engine(db: Session) -> Engine:
    """Return the underlying SQLAlchemy `Engine` for a `Session` (works for Connection binds)."""
    bind = db.get_bind()
    return bind if isinstance(bind, Engine) else bind.engine


class EngineWriteTracker:
    """Per-subsystem SQLAlchemy engine write-generation & SQLite data_version tracker."""

    def __init__(self, namespace: str) -> None:
        self._tc_key = f"_{namespace}_last_tc"
        self._dv_key = f"_{namespace}_last_dv"
        self._lock = threading.RLock()
        self._write_gen: dict[int, int] = {}
        self._watched_ids: set[int] = set()

    def ensure_watched(
        self,
        engine: Engine,
        *,
        on_evict: Callable[[int], None] | None = None,
    ) -> int:
        """Attach commit/rollback listeners and weakref cleanup once per `Engine`."""
        bind_id = id(engine)
        with self._lock:
            if bind_id in self._watched_ids:
                return bind_id
            self._watched_ids.add(bind_id)
            self._write_gen.setdefault(bind_id, 0)

        is_sqlite = engine.dialect.name == "sqlite"
        tc_key = self._tc_key

        def _on_commit(conn: Any) -> None:
            if is_sqlite:
                if getattr(conn, "closed", False) or getattr(conn, "invalidated", False):
                    return
                dbapi_proxy = conn.connection
                raw = getattr(dbapi_proxy, "driver_connection", None)
                if raw is None:
                    return
                tc = int(getattr(raw, "total_changes", 0))
                rec_info = dbapi_proxy.info
                prev_tc = rec_info.get(tc_key)
                rec_info[tc_key] = tc
                if (prev_tc is None and tc > 0) or (prev_tc is not None and tc != prev_tc):
                    with self._lock:
                        self._write_gen[bind_id] = self._write_gen.get(bind_id, 0) + 1
            else:
                with self._lock:
                    self._write_gen[bind_id] = self._write_gen.get(bind_id, 0) + 1

        def _on_rollback(conn: Any) -> None:
            if is_sqlite:
                if getattr(conn, "closed", False) or getattr(conn, "invalidated", False):
                    return
                dbapi_proxy = conn.connection
                raw = getattr(dbapi_proxy, "driver_connection", None)
                if raw is not None:
                    dbapi_proxy.info[tc_key] = int(getattr(raw, "total_changes", 0))

        def _finalize(bid: int) -> None:
            with self._lock:
                self._watched_ids.discard(bid)
                self._write_gen.pop(bid, None)
            if on_evict is not None:
                on_evict(bid)

        event.listen(engine, "commit", _on_commit)
        event.listen(engine, "rollback", _on_rollback)
        weakref.finalize(engine, _finalize, bind_id)
        return bind_id

    def write_gen(self, bind_id: int) -> int:
        with self._lock:
            return self._write_gen.get(bind_id, 0)

    def read_sqlite_state(
        self,
        db: Session,
        *,
        on_evict: Callable[[int], None] | None = None,
    ) -> SqliteConnState | None:
        """Read SQLite `(conn_id, data_version, write_gen, total_changes, has_uncommitted)`.

        Returns `None` on non-SQLite engines or when no driver connection is available.
        """
        engine = resolve_session_engine(db)
        bind_id = self.ensure_watched(engine, on_evict=on_evict)
        if engine.dialect.name != "sqlite":
            return None

        conn = db.connection()
        dbapi_proxy = conn.connection
        raw = getattr(dbapi_proxy, "driver_connection", None)
        if raw is None:
            return None

        rec_info = dbapi_proxy.info
        tc = int(getattr(raw, "total_changes", 0))
        prev_tc = rec_info.get(self._tc_key)
        if prev_tc is None:
            rec_info[self._tc_key] = tc
            has_uncommitted = False
        else:
            has_uncommitted = tc != prev_tc

        cur = raw.execute("PRAGMA data_version")
        try:
            row = cur.fetchone()
        finally:
            cur.close()
        dv = int(row[0]) if row else 0
        prev_dv = rec_info.get(self._dv_key)
        with self._lock:
            if prev_dv is not None and dv != prev_dv:
                self._write_gen[bind_id] = self._write_gen.get(bind_id, 0) + 1
            rec_info[self._dv_key] = dv
            gen = self._write_gen.get(bind_id, 0)

        return SqliteConnState(
            bind_id=bind_id,
            conn_id=id(raw),
            data_version=dv,
            write_gen=gen,
            total_changes=tc,
            has_uncommitted=has_uncommitted,
            raw_conn=raw,
        )
