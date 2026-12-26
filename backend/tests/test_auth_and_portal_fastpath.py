"""Performance, invalidation, dynamic expiry, and parity tests for Auth L1 & Public Portal cache."""

from __future__ import annotations

import datetime as dt
import sqlite3
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, delete, event
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.auth.guard import (
    clear_auth_actor_cache,
    require_authenticated_actor,
    require_roles,
    resolve_optional_actor,
)
from app.modules.public_portal.router import (
    clear_public_portal_cache,
    project_public_entry_card,
    public_get_entry_detail,
    public_list_entries,
)
from app.persistence.models import (
    AppSession,
    EntryVersion,
    EvalRun,
    KnowledgeEntry,
    QaConversation,
    QaTurn,
    User,
    UserRole,
    utcnow,
)


def _make_request(cookie_value: str | None = None, path: str = "/api/v1/auth/me") -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if cookie_value is not None:
        cookie_name = get_settings().session_cookie_name
        headers.append((b"cookie", f"{cookie_name}={cookie_value}".encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": headers,
        }
    )


def _create_user_with_session(
    db: Session,
    *,
    tag: str,
    display_name: str = "缓存测试同学",
    roles: tuple[str, ...] = ("user",),
    status: str = "active",
    ttl: dt.timedelta = dt.timedelta(hours=2),
    revoked_at: dt.datetime | None = None,
    commit: bool = True,
) -> tuple[User, AppSession]:
    user = User(
        campus_uid_hash=f"{tag}-{uuid.uuid4().hex}",
        display_name=display_name,
        status=status,
    )
    db.add(user)
    db.flush()
    for role_code in roles:
        db.add(UserRole(user_id=user.id, role_code=role_code))
    app_session = AppSession(
        user_id=user.id,
        expires_at=utcnow() + ttl,
        revoked_at=revoked_at,
    )
    db.add(app_session)
    db.flush()
    if commit:
        db.commit()
    return user, app_session


def _create_entry(
    db: Session,
    *,
    source_url: str,
    title: str,
    scene: str = "lecture",
    visibility: str = "public",
    publish_status: str = "published",
    review_status: str = "approved",
    index_status: str = "indexed",
    pending_fields: list[str] | None = None,
    valid_until: dt.datetime | None = None,
    structured_fields: dict[str, Any] | None = None,
    attach_current_version: bool = True,
    commit: bool = True,
) -> tuple[KnowledgeEntry, EntryVersion]:
    entry = KnowledgeEntry(
        source_url=source_url,
        scene=scene,
        visibility=visibility,
        publish_status=publish_status,
        pending_fields=list(pending_fields or []),
        valid_until=valid_until,
    )
    db.add(entry)
    db.flush()
    version = EntryVersion(
        entry_id=entry.id,
        version_no=1,
        content_fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        title=title,
        review_status=review_status,
        index_status=index_status,
        structured_fields=dict(structured_fields or {}),
    )
    db.add(version)
    db.flush()
    if attach_current_version:
        entry.current_version_id = version.id
        db.flush()
    if commit:
        db.commit()
    return entry, version


def _count_table_selects(
    statements: list[str],
    table_names: tuple[str, ...],
) -> list[str]:
    """Filter SQL statements that SELECT directly from given tables (excluding stamp queries)."""
    matched: list[str] = []
    for sql in statements:
        lowered = " ".join(sql.lower().split())
        if not lowered.startswith("select "):
            continue
        if "count(revoked_at)" in lowered or "group_concat(" in lowered:
            continue
        if any(f"from {tbl}" in lowered or f'from "{tbl}"' in lowered for tbl in table_names):
            matched.append(sql)
    return matched


def test_auth_l1_actor_cache_speed_and_unrelated_writes_do_not_thrash(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Warm L1 auth cache eliminates auth SELECTs (< 0.2 ms) and ignores QaTurn/EvalRun commits."""
    clear_auth_actor_cache()
    settings = get_settings()

    with db_session_factory() as db:
        user, app_session = _create_user_with_session(
            db,
            tag="auth-speed",
            display_name="加速测试用户",
            roles=("user", "organizer"),
        )
        req = _make_request(str(app_session.id))

        # Cold call warms per-Engine L1 actor cache.
        cold_actor = require_authenticated_actor(req, db, settings)
        assert cold_actor.user_id == user.id
        assert cold_actor.display_name == "加速测试用户"
        assert cold_actor.roles == frozenset({"user", "organizer"})
        assert cold_actor.session_id == app_session.id

        engine = db.get_bind().engine
        executed_sql: list[str] = []

        def _capture_sql(
            _conn: Connection,
            _cursor: Any,
            statement: str,
            _parameters: Any,
            _context: Any,
            _executemany: bool,
        ) -> None:
            executed_sql.append(statement)

        event.listen(engine, "before_cursor_execute", _capture_sql)
        try:
            # 1. Warm repeated calls on same session: 0 auth SELECTs and median < 0.2 ms.
            same_session_ms: list[float] = []
            for _ in range(100):
                t0 = time.perf_counter()
                actor = require_authenticated_actor(req, db, settings)
                same_session_ms.append((time.perf_counter() - t0) * 1000.0)
                assert actor == cold_actor

            assert _count_table_selects(executed_sql, ("app_sessions", "users", "user_roles")) == []
            median_same_ms = statistics.median(same_session_ms)
            assert median_same_ms < 0.2, (
                f"Expected warm auth L1 median < 0.2 ms, got {median_same_ms:.4f} ms"
            )

            # 2. Warm calls across fresh sessions (simulating per-HTTP-request get_db).
            executed_sql.clear()
            fresh_session_ms: list[float] = []
            for _ in range(40):
                with db_session_factory() as req_db:
                    t0 = time.perf_counter()
                    opt_actor = resolve_optional_actor(req, req_db, settings)
                    fresh_session_ms.append((time.perf_counter() - t0) * 1000.0)
                    assert opt_actor == cold_actor

            assert _count_table_selects(executed_sql, ("app_sessions", "users", "user_roles")) == []
            median_fresh_ms = statistics.median(fresh_session_ms)
            assert median_fresh_ms < 0.2, (
                f"Expected fresh-session warm auth L1 median < 0.2 ms, got {median_fresh_ms:.4f} ms"
            )

            # 3. Unrelated QaTurn & EvalRun commits on a SECOND connection MUST NOT thrash cache.
            with db_session_factory() as writer_db:
                conv = QaConversation(owner_user_id=user.id)
                writer_db.add(conv)
                writer_db.flush()
                writer_db.add(
                    QaTurn(
                        conversation_id=conv.id,
                        turn_index=1,
                        sanitized_question="图书馆几点开门？",
                        verification_status="completed",
                        repair_count=0,
                    )
                )
                writer_db.add(
                    EvalRun(
                        dataset_version="v1",
                        triggered_by_user_id=user.id,
                    )
                )
                writer_db.commit()

            # End db's open read snapshot so conn 1 observes writer_db's bumped PRAGMA data_version,
            # exercising the SQLite auth stamp query without thrashing the L1 actor cache.
            db.rollback()
            executed_sql.clear()
            actor_on_conn1 = require_authenticated_actor(req, db, settings)
            assert actor_on_conn1 == cold_actor
            assert _count_table_selects(executed_sql, ("app_sessions", "users", "user_roles")) == []
            if engine.dialect.name == "sqlite":
                assert any("count(revoked_at)" in sql.lower() for sql in executed_sql)

            executed_sql.clear()
            with db_session_factory() as reader_db:
                actor_after = require_authenticated_actor(req, reader_db, settings)
                assert actor_after == cold_actor
            assert _count_table_selects(executed_sql, ("app_sessions", "users", "user_roles")) == []
        finally:
            event.remove(engine, "before_cursor_execute", _capture_sql)
            clear_auth_actor_cache()


def test_auth_l1_cache_invalidation_on_logout_roles_deactivation_and_external_sqlite(
    client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Logout, role change, deactivation, dirty session, and external sqlite3 all invalidate."""
    clear_auth_actor_cache()
    settings = get_settings()

    try:
        # 1. End-to-end HTTP login -> warm /me -> role update -> logout -> 401
        cb_user = client.get(
            "/api/v1/auth/callback",
            params={"code": "mock:fastpath_u1:快路径用户:user"},
            follow_redirects=False,
        )
        assert cb_user.status_code == 302
        user_cookie = cb_user.cookies[settings.session_cookie_name]

        me_1 = client.get("/api/v1/auth/me")
        assert me_1.status_code == 200
        user_id = uuid.UUID(me_1.json()["user_id"])
        assert me_1.json()["roles"] == ["user"]

        # Warm hit on /me
        me_2 = client.get("/api/v1/auth/me")
        assert me_2.status_code == 200
        assert me_2.json()["roles"] == ["user"]

        # Update roles via ORM delete+insert on another session -> immediate invalidation!
        with db_session_factory() as admin_db:
            admin_db.execute(delete(UserRole).where(UserRole.user_id == user_id))
            admin_db.add(UserRole(user_id=user_id, role_code="user"))
            admin_db.add(UserRole(user_id=user_id, role_code="kb_admin"))
            admin_db.commit()

        me_3 = client.get("/api/v1/auth/me")
        assert me_3.status_code == 200
        assert me_3.json()["roles"] == ["kb_admin", "user"]

        # Logout revokes session -> immediate 401 even if old cookie is replayed!
        logout_resp = client.post("/api/v1/auth/logout")
        assert logout_resp.status_code == 204
        client.cookies.set(settings.session_cookie_name, user_cookie)
        me_revoked = client.get("/api/v1/auth/me")
        assert me_revoked.status_code == 401
        assert me_revoked.json()["code"] == "SESSION_EXPIRED"

        # 2. Uncommitted dirty deactivation bypasses cache without leaking to other sessions,
        #    and commit invalidates all sessions immediately.
        with db_session_factory() as db1:
            user2, sess2 = _create_user_with_session(
                db1,
                tag="deactivate-test",
                display_name="停用测试用户",
                roles=("user",),
            )
            req2 = _make_request(str(sess2.id))
            assert require_authenticated_actor(req2, db1, settings).user_id == user2.id

            # Dirty uncommitted mutation on db1 -> db1 sees 401 USER_INACTIVE, db2 still sees active
            user2.status = "inactive"
            with pytest.raises(AppError) as exc_dirty:
                require_authenticated_actor(req2, db1, settings)
            assert exc_dirty.value.status_code == 401
            assert exc_dirty.value.code == "USER_INACTIVE"
            assert resolve_optional_actor(req2, db1, settings) is None

            with db_session_factory() as db2:
                assert require_authenticated_actor(req2, db2, settings).user_id == user2.id

            # Rollback restores active on db1
            db1.rollback()
            assert require_authenticated_actor(req2, db1, settings).user_id == user2.id

            # Commit deactivation -> immediate 401 USER_INACTIVE across ALL sessions
            user2.status = "inactive"
            db1.commit()
            with db_session_factory() as db2:
                with pytest.raises(AppError) as exc_committed:
                    require_authenticated_actor(req2, db2, settings)
                assert exc_committed.value.status_code == 401
                assert exc_committed.value.code == "USER_INACTIVE"

        # 3. External raw sqlite3 session revocation & role mutation via PRAGMA data_version
        with db_session_factory() as db3:
            user3, sess3 = _create_user_with_session(
                db3,
                tag="ext-sqlite",
                display_name="外部SQL测试",
                roles=("user",),
            )
            req3 = _make_request(str(sess3.id))
            actor_before = require_authenticated_actor(req3, db3, settings)
            assert actor_before.roles == frozenset({"user"})
            is_sqlite_db = str(db3.get_bind().engine.url).startswith("sqlite")
            db_file_path = db3.get_bind().engine.url.database
            user3_id_hex = user3.id.hex
            sess3_id_hex = sess3.id.hex

        if is_sqlite_db and db_file_path:
            # External sqlite3 role swap (same row count in user_roles!) -> immediately reflected
            raw_conn = sqlite3.connect(db_file_path)
            try:
                raw_conn.execute(
                    "UPDATE user_roles SET role_code = 'sys_admin' WHERE user_id = ?",
                    (user3_id_hex,),
                )
                raw_conn.commit()
            finally:
                raw_conn.close()

            with db_session_factory() as db4:
                actor_upgraded = require_authenticated_actor(req3, db4, settings)
                assert actor_upgraded.roles == frozenset({"sys_admin"})

            # External sqlite3 session revocation -> immediately raises 401 SESSION_EXPIRED
            raw_conn = sqlite3.connect(db_file_path)
            try:
                raw_conn.execute(
                    "UPDATE app_sessions SET revoked_at = ? WHERE id = ?",
                    (utcnow().isoformat(), sess3_id_hex),
                )
                raw_conn.commit()
            finally:
                raw_conn.close()

            with db_session_factory() as db5:
                with pytest.raises(AppError) as exc_ext_revoke:
                    require_authenticated_actor(req3, db5, settings)
                assert exc_ext_revoke.value.status_code == 401
                assert exc_ext_revoke.value.code == "SESSION_EXPIRED"
                assert resolve_optional_actor(req3, db5, settings) is None
    finally:
        clear_auth_actor_cache()


def test_auth_l1_cache_dynamic_expiry_error_codes_and_concurrency(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Cached sessions expire dynamically without DB writes and preserve exact 401/403 codes."""
    clear_auth_actor_cache()
    settings = get_settings()

    try:
        with db_session_factory() as db:
            # Exact error codes on missing / invalid / unknown cookies
            with pytest.raises(AppError) as exc_missing:
                require_authenticated_actor(_make_request(None), db, settings)
            assert (exc_missing.value.status_code, exc_missing.value.code) == (401, "UNAUTHORIZED")
            assert resolve_optional_actor(_make_request(None), db, settings) is None

            with pytest.raises(AppError) as exc_bad_uuid:
                require_authenticated_actor(_make_request("not-a-uuid"), db, settings)
            assert (exc_bad_uuid.value.status_code, exc_bad_uuid.value.code) == (
                401,
                "INVALID_SESSION",
            )
            assert resolve_optional_actor(_make_request("not-a-uuid"), db, settings) is None

            unknown_req = _make_request(str(uuid.uuid4()))
            with pytest.raises(AppError) as exc_unknown:
                require_authenticated_actor(unknown_req, db, settings)
            assert (exc_unknown.value.status_code, exc_unknown.value.code) == (
                401,
                "SESSION_EXPIRED",
            )
            assert resolve_optional_actor(unknown_req, db, settings) is None

            # RBAC 403 parity via require_roles
            _u_plain, sess_plain = _create_user_with_session(
                db,
                tag="rbac-plain",
                roles=("user",),
            )
            actor_plain = require_authenticated_actor(
                _make_request(str(sess_plain.id)), db, settings
            )
            admin_dep = require_roles("sys_admin")
            with pytest.raises(AppError) as exc_forbidden:
                admin_dep(actor=actor_plain)
            assert (exc_forbidden.value.status_code, exc_forbidden.value.code) == (403, "FORBIDDEN")

            # Short-lived session expiring in 80 ms without any DB write
            _u_short, sess_short = _create_user_with_session(
                db,
                tag="short-ttl",
                roles=("user",),
                ttl=dt.timedelta(milliseconds=80),
            )
            short_req = _make_request(str(sess_short.id))
            assert require_authenticated_actor(short_req, db, settings).session_id == sess_short.id
            assert resolve_optional_actor(short_req, db, settings) is not None

            time.sleep(0.12)

            with pytest.raises(AppError) as exc_expired:
                require_authenticated_actor(short_req, db, settings)
            assert (exc_expired.value.status_code, exc_expired.value.code) == (
                401,
                "SESSION_EXPIRED",
            )
            assert resolve_optional_actor(short_req, db, settings) is None

            # Thread-safe concurrent reads across fresh sessions
            plain_req = _make_request(str(sess_plain.id))

            def _worker(_idx: int) -> uuid.UUID:
                with db_session_factory() as thread_db:
                    return require_authenticated_actor(plain_req, thread_db, settings).user_id

            with ThreadPoolExecutor(max_workers=6) as pool:
                ids = list(pool.map(_worker, range(24)))
            assert ids == [actor_plain.user_id] * 24

            clear_auth_actor_cache(db.get_bind())
            assert require_authenticated_actor(plain_req, db, settings).user_id == (
                actor_plain.user_id
            )
    finally:
        clear_auth_actor_cache()


def test_public_portal_ram_fastpath_speed_br09_and_403_404_parity(
    client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Public portal list & detail hit RAM (< 0.1 ms), enforce BR-09, and preserve 403/404."""
    clear_public_portal_cache()
    future = utcnow() + dt.timedelta(days=7)
    past = utcnow() - dt.timedelta(days=1)

    try:
        with db_session_factory() as db:
            # Public pending_location entry (BR-09 must hide confirmed_location)
            e_pending_loc, v_pending_loc = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-fast/pending-loc",
                title="周五学术讲座（地点变更核实中）",
                scene="lecture",
                visibility="public",
                pending_fields=["location"],
                valid_until=future,
                structured_fields={"time": "周五 14:00", "location": "旧报告厅 101"},
                commit=False,
            )
            # Public pending non-location field (BR-09 keeps confirmed_location)
            e_pending_other, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-fast/pending-other",
                title="图书馆延长开放通知",
                scene="notice",
                visibility="public",
                pending_fields=["registration"],
                valid_until=None,
                structured_fields={"time": "每日 08:00-23:00", "location": "四平路图书馆"},
                commit=False,
            )
            # Clean published public entry
            e_clean, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-fast/clean-guide",
                title="一卡通补办指南",
                scene="guide",
                visibility="public",
                pending_fields=[],
                valid_until=None,
                structured_fields={"time": "工作日 08:30-16:30", "location": "综合服务大厅"},
                commit=False,
            )
            # Non-public (campus_only) -> 403 FORBIDDEN on detail, hidden from list
            e_campus, _ = _create_entry(
                db,
                source_url="https://internal.tongji.edu.cn/portal-fast/campus-only",
                title="校内限定通知",
                scene="notice",
                visibility="campus_only",
                valid_until=future,
                commit=False,
            )
            # Non-published (withdrawn) -> 404 ENTRY_NOT_PUBLISHED
            e_withdrawn, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-fast/withdrawn",
                title="已撤回公告",
                scene="notice",
                visibility="public",
                publish_status="withdrawn",
                valid_until=future,
                commit=False,
            )
            # Expired -> 404 ENTRY_EXPIRED
            e_expired, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-fast/expired",
                title="已过期公告",
                scene="lecture",
                visibility="public",
                valid_until=past,
                commit=False,
            )
            # Unindexed version -> 404 ENTRY_VERSION_UNAVAILABLE
            e_unindexed, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-fast/unindexed",
                title="未索引公告",
                scene="guide",
                visibility="public",
                index_status="pending",
                valid_until=future,
                commit=False,
            )
            db.commit()

            # Exported project_public_entry_card intact
            direct_card = project_public_entry_card(e_pending_loc, v_pending_loc)
            assert direct_card.display_status == "pending_change"
            assert direct_card.confirmed_time == "周五 14:00"
            assert direct_card.confirmed_location is None
            assert direct_card.pending_notice == "公告有更新，地点待核实"

            # Warm portal RAM cache
            warm_list = public_list_entries(scene=None, page=1, page_size=20, db=db)
            assert {c.entry_id for c in warm_list} == {
                e_pending_loc.id,
                e_pending_other.id,
                e_clean.id,
            }
            warm_detail = public_get_entry_detail(e_pending_loc.id, db=db)
            assert warm_detail == direct_card

            # Verify ZERO DB SELECTs on knowledge_entries/entry_versions & < 0.1 ms latency
            engine = db.get_bind().engine
            executed_sql: list[str] = []

            def _capture_sql(
                _conn: Connection,
                _cursor: Any,
                statement: str,
                _parameters: Any,
                _context: Any,
                _executemany: bool,
            ) -> None:
                executed_sql.append(statement)

            event.listen(engine, "before_cursor_execute", _capture_sql)
            try:
                list_times_ms: list[float] = []
                for _ in range(60):
                    t0 = time.perf_counter()
                    cards = public_list_entries(scene=None, page=1, page_size=20, db=db)
                    list_times_ms.append((time.perf_counter() - t0) * 1000.0)
                    assert len(cards) == 3

                detail_times_ms: list[float] = []
                for _ in range(60):
                    t0 = time.perf_counter()
                    card = public_get_entry_detail(e_clean.id, db=db)
                    detail_times_ms.append((time.perf_counter() - t0) * 1000.0)
                    assert card.title == "一卡通补办指南"

                assert (
                    _count_table_selects(executed_sql, ("knowledge_entries", "entry_versions"))
                    == []
                )
                assert statistics.median(list_times_ms) < 0.1, (
                    f"Expected public_list_entries median < 0.1 ms, got "
                    f"{statistics.median(list_times_ms):.4f} ms"
                )
                assert statistics.median(detail_times_ms) < 0.1, (
                    f"Expected public_get_entry_detail median < 0.1 ms, got "
                    f"{statistics.median(detail_times_ms):.4f} ms"
                )
            finally:
                event.remove(engine, "before_cursor_execute", _capture_sql)

        # HTTP endpoint parity: list + scene filter + pagination + 200/403/404 exact error codes
        all_resp = client.get("/api/v1/public/entries")
        assert all_resp.status_code == 200
        assert len(all_resp.json()) == 3

        lec_resp = client.get("/api/v1/public/entries", params={"scene": "lecture"})
        assert lec_resp.status_code == 200
        lec_cards = lec_resp.json()
        assert len(lec_cards) == 1
        assert lec_cards[0]["confirmed_location"] is None
        assert lec_cards[0]["pending_notice"] == "公告有更新，地点待核实"

        other_detail = client.get(f"/api/v1/public/entries/{e_pending_other.id}")
        assert other_detail.status_code == 200
        assert other_detail.json()["display_status"] == "pending_change"
        assert other_detail.json()["confirmed_location"] == "四平路图书馆"
        assert other_detail.json()["pending_notice"] == "公告有更新，部分信息待核实"

        resp_403 = client.get(f"/api/v1/public/entries/{e_campus.id}")
        assert resp_403.status_code == 403
        assert resp_403.json()["code"] == "FORBIDDEN"

        resp_not_found = client.get(f"/api/v1/public/entries/{uuid.uuid4()}")
        assert resp_not_found.status_code == 404
        assert resp_not_found.json()["code"] == "ENTRY_NOT_FOUND"

        resp_withdrawn = client.get(f"/api/v1/public/entries/{e_withdrawn.id}")
        assert resp_withdrawn.status_code == 404
        assert resp_withdrawn.json()["code"] == "ENTRY_NOT_PUBLISHED"

        resp_expired = client.get(f"/api/v1/public/entries/{e_expired.id}")
        assert resp_expired.status_code == 404
        assert resp_expired.json()["code"] == "ENTRY_EXPIRED"

        resp_unindexed = client.get(f"/api/v1/public/entries/{e_unindexed.id}")
        assert resp_unindexed.status_code == 404
        assert resp_unindexed.json()["code"] == "ENTRY_VERSION_UNAVAILABLE"
    finally:
        clear_public_portal_cache()


def test_public_portal_dynamic_expiry_pagination_and_kb_invalidation(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Dynamic expiry re-slices pages accurately and KB mutations invalidate immediately."""
    clear_public_portal_cache()
    future = utcnow() + dt.timedelta(days=3)

    try:
        with db_session_factory() as db:
            e1, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-dyn/e1",
                title="短时效讲座 E1",
                scene="lecture",
                valid_until=utcnow() + dt.timedelta(milliseconds=90),
                structured_fields={"time": "今天 18:00", "location": "济事楼 401"},
                commit=False,
            )
            e2, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-dyn/e2",
                title="长期讲座 E2",
                scene="lecture",
                valid_until=future,
                structured_fields={"time": "明天 14:00", "location": "衷和楼 202"},
                commit=False,
            )
            e3, _ = _create_entry(
                db,
                source_url="https://news.tongji.edu.cn/portal-dyn/e3",
                title="长期讲座 E3",
                scene="lecture",
                valid_until=None,
                structured_fields={"time": "后天 10:00", "location": "大礼堂"},
                commit=False,
            )
            db.commit()

            # Before E1 expires: page 1 (size 2) returns [e1, e2], detail(e1) succeeds.
            before_page1 = public_list_entries(scene="lecture", page=1, page_size=2, db=db)
            assert [c.entry_id for c in before_page1] == [e1.id, e2.id]
            assert public_get_entry_detail(e1.id, db=db).title == "短时效讲座 E1"

            time.sleep(0.13)

            # After E1 expires with ZERO DB writes: page 1 (size 2) MUST re-slice to [e2, e3]!
            after_page1 = public_list_entries(scene="lecture", page=1, page_size=2, db=db)
            assert [c.entry_id for c in after_page1] == [e2.id, e3.id]
            with pytest.raises(AppError) as exc_e1_exp:
                public_get_entry_detail(e1.id, db=db)
            assert (exc_e1_exp.value.status_code, exc_e1_exp.value.code) == (404, "ENTRY_EXPIRED")

            # Dirty uncommitted BR-09 mutation on db is visible on db, isolated from other sessions.
            e2.pending_fields = ["location"]
            dirty_card = public_get_entry_detail(e2.id, db=db)
            assert dirty_card.confirmed_location is None
            assert dirty_card.display_status == "pending_change"

            with db_session_factory() as other_db:
                other_card = public_get_entry_detail(e2.id, db=other_db)
                assert other_card.confirmed_location == "衷和楼 202"
                assert other_card.display_status == "published"

            # Commit BR-09 mutation -> immediately invalidated across all sessions!
            db.commit()
            with db_session_factory() as other_db:
                committed_card = public_get_entry_detail(e2.id, db=other_db)
                assert committed_card.confirmed_location is None
                assert committed_card.display_status == "pending_change"

            # Withdraw e3 -> immediately disappears from list and raises 404 ENTRY_NOT_PUBLISHED
            e3.publish_status = "withdrawn"
            db.commit()
            with db_session_factory() as other_db:
                remaining = public_list_entries(scene="lecture", page=1, page_size=10, db=other_db)
                assert [c.entry_id for c in remaining] == [e2.id]
                with pytest.raises(AppError) as exc_e3:
                    public_get_entry_detail(e3.id, db=other_db)
                assert (exc_e3.value.status_code, exc_e3.value.code) == (
                    404,
                    "ENTRY_NOT_PUBLISHED",
                )

            # External raw sqlite3 update to knowledge_entries invalidates portal cache
            is_sqlite_portal = str(db.get_bind().engine.url).startswith("sqlite")
            db_file_path = db.get_bind().engine.url.database
            e2_url = e2.source_url

        if is_sqlite_portal and db_file_path:
            raw_conn = sqlite3.connect(db_file_path)
            try:
                raw_conn.execute(
                    "UPDATE knowledge_entries SET pending_fields = '[]' WHERE source_url = ?",
                    (e2_url,),
                )
                raw_conn.commit()
            finally:
                raw_conn.close()

            with db_session_factory() as fresh_db:
                restored = public_get_entry_detail(e2.id, db=fresh_db)
                assert restored.display_status == "published"
                assert restored.confirmed_location == "衷和楼 202"
                clear_public_portal_cache(fresh_db.get_bind())
                assert (
                    public_get_entry_detail(e2.id, db=fresh_db).confirmed_location == "衷和楼 202"
                )
        else:
            with db_session_factory() as fresh_db:
                clear_public_portal_cache(fresh_db.get_bind())
                assert public_get_entry_detail(e2.id, db=fresh_db).display_status == (
                    "pending_change"
                )
    finally:
        clear_public_portal_cache()
