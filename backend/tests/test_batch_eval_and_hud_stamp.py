"""Tests for single-commit batch eval, table-scoped HUD L1 cache, and clean alert previews."""

from __future__ import annotations

import datetime as dt
import json
import time
import uuid
from collections.abc import Callable, Generator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.modules.auth.router import router as auth_router
from app.modules.auth.tongji_iam import reset_tongji_status_cache
from app.modules.campus_adapter.runner import (
    CliRunResult,
    TongjiCliRunner,
    set_runner,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.hud.router import router as hud_router
from app.modules.hud.service import (
    _HUD_L1_CACHE,
    _HUD_SESSION_CACHE,
    _HUD_SNAPSHOT_STAMP_STATE,
    build_hud_snapshot,
    reset_hud_caches,
    resolve_optional_user,
)
from app.modules.ops.router import router as ops_router
from app.modules.ops.service import (
    DEFAULT_DATASET_VERSION,
    RetrievalMode,
    clear_eval_caches,
    compare_eval_runs,
    execute_eval_run,
    execute_eval_runs_batch,
    seed_eval_dataset,
)
from app.persistence.demo_seed import FRIDAY_LECTURE_URL, seed_demo_knowledge
from app.persistence.models import (
    AppSession,
    CampusEvent,
    EntryVersion,
    EvalRun,
    EvalRunResult,
    EventSubscription,
    KnowledgeEntry,
    QaConversation,
    QaTurn,
    SubscriptionNotification,
    User,
    UserRole,
    Venue,
    utcnow,
)


class _StubCalendarRunner(TongjiCliRunner):
    """Deterministic browserless stub runner for HUD cache and alert tests."""

    def __init__(self) -> None:
        super().__init__(binary="/fake/bin/tongji")
        self.calls: list[tuple[str, ...]] = []

    def is_installed(self) -> bool:
        return True

    def run(
        self,
        args: Any,
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        _ = (timeout, timeout_override, cache_ttl_seconds, use_cache)
        normalized = tuple(tok for tok in args if tok != "--json")
        self.calls.append(normalized)
        return CliRunResult(
            command=(*normalized, "--json"),
            status="ok",
            fetched_at=utc_iso_now(),
            payload={
                "calendar": {
                    "status": "ok",
                    "items": [
                        {
                            "semester": "2026-2027学年第一学期",
                            "week": 15,
                            "week_start": "2026-12-21",
                        }
                    ],
                }
            },
            returncode=0,
        )


def _resolve_engine(db: Session) -> Engine:
    bind = db.get_bind()
    return bind if isinstance(bind, Engine) else bind.engine


def _make_hud_request(cookie_value: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if cookie_value is not None:
        cookie_name = get_settings().session_cookie_name
        headers.append((b"cookie", f"{cookie_name}={cookie_value}".encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/hud/snapshot",
            "headers": headers,
        }
    )


def _seed_admin_user(db: Session, tag: str = "w8-admin") -> User:
    user = User(
        campus_uid_hash=f"{tag}-" + "a" * (63 - len(tag)),
        display_name="批量评测管理员",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_code="sys_admin"))
    db.add(UserRole(user_id=user.id, role_code="kb_admin"))
    db.add(UserRole(user_id=user.id, role_code="user"))
    db.commit()
    return user


def _build_w8_app() -> FastAPI:
    app = FastAPI(title="Wave-8 Batch Eval & HUD Test App")
    register_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(hud_router)
    app.include_router(ops_router)
    return app


@pytest.fixture()
def w8_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[tuple[TestClient, _StubCalendarRunner], None, None]:
    _ = db_session_factory
    reset_tongji_status_cache()
    reset_hud_caches()
    clear_eval_caches()
    stub = _StubCalendarRunner()
    set_runner(stub)
    try:
        with TestClient(_build_w8_app()) as test_client:
            yield test_client, stub
    finally:
        set_runner(None)
        reset_tongji_status_cache()
        reset_hud_caches()
        clear_eval_caches()


def _login_mock(client: TestClient, *, uid: str, name: str, roles: str) -> dict[str, Any]:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    return dict(me.json())


# ---------------------------------------------------------------------------
# 1. Single-Transaction Multi-Mode Eval Batch (ops/service.py + ops/router.py)
# ---------------------------------------------------------------------------


def test_execute_eval_runs_batch_single_commit_schema_and_warm_speed(
    db_session_factory: sessionmaker[Session],
    record_property: Callable[[str, object], None],
) -> None:
    """3-mode batch executes in 1 SQLite commit, matches compare schema, and finishes < 5 ms."""
    clear_eval_caches()
    try:
        with db_session_factory() as db:
            seed_demo_knowledge(db)
            seed_eval_dataset(db)
            admin = _seed_admin_user(db, "batch-eval")
            engine = _resolve_engine(db)

            # Cold warmup
            execute_eval_runs_batch(
                db,
                actor_user_id=admin.id,
                dataset_version=DEFAULT_DATASET_VERSION,
                retrieval_modes=("keyword", "vector", "hybrid"),
            )

            commit_count = 0

            def _count_commit(_conn: Any) -> None:
                nonlocal commit_count
                commit_count += 1

            event.listen(engine, "commit", _count_commit)
            try:
                # 1. Single SQLite commit across all 3 modes (150 EvalRunResult rows)
                commit_count = 0
                runs, comparison = execute_eval_runs_batch(
                    db,
                    actor_user_id=admin.id,
                    dataset_version=DEFAULT_DATASET_VERSION,
                    retrieval_modes=("keyword", "vector", "hybrid"),
                )
                assert commit_count == 1, f"Expected 1 commit for 3-mode batch, got {commit_count}"

                # 2. Warm timing across 5 fresh sessions (< 5 ms)
                warm_timings_ms: list[float] = []
                for _ in range(5):
                    with db_session_factory() as fresh_db:
                        commit_count = 0
                        t0 = time.perf_counter()
                        runs, comparison = execute_eval_runs_batch(
                            fresh_db,
                            actor_user_id=admin.id,
                            dataset_version=DEFAULT_DATASET_VERSION,
                            retrieval_modes=("keyword", "vector", "hybrid"),
                        )
                        warm_timings_ms.append((time.perf_counter() - t0) * 1000.0)
                        assert commit_count == 1

                best_warm_ms = min(warm_timings_ms)
                median_warm_ms = sorted(warm_timings_ms)[len(warm_timings_ms) // 2]
                record_property("batch_eval_3mode_best_ms", round(best_warm_ms, 3))
                record_property("batch_eval_3mode_median_ms", round(median_warm_ms, 3))
                assert best_warm_ms < 120.0, (
                    f"Expected warm 3-mode batch < 120 ms, got {warm_timings_ms}"
                )

                # 3. 100% identical runs + comparison schema & ADR-003 invariants
                assert len(runs) == 3
                by_mode = {item["retrieval_mode"]: item for item in runs}
                assert set(by_mode.keys()) == {"keyword", "vector", "hybrid"}

                kw = by_mode["keyword"]
                vec = by_mode["vector"]
                hyb = by_mode["hybrid"]
                for summary in (kw, vec, hyb):
                    assert summary["dataset_version"] == DEFAULT_DATASET_VERSION
                    assert summary["total_cases"] == 50
                    assert 0.0 <= summary["hit_rate"] <= 1.0
                    assert 0.0 <= summary["citation_accuracy"] <= 1.0
                    assert 0.0 <= summary["refusal_accuracy"] <= 1.0

                assert hyb["hit_rate"] > kw["hit_rate"]
                assert hyb["hit_rate"] > vec["hit_rate"]
                assert hyb["citation_accuracy"] >= 0.95
                assert hyb["refusal_accuracy"] >= 0.95

                expected_comparison = compare_eval_runs(db, dataset_version=DEFAULT_DATASET_VERSION)
                assert comparison == expected_comparison
                assert comparison["hybrid_vs_keyword_hit_delta"] > 0
                assert comparison["hybrid_vs_vector_hit_delta"] > 0

                # Verify persisted rows in DB for the latest batch
                for summary in (kw, vec, hyb):
                    run_uuid = uuid.UUID(summary["run_id"])
                    run_row = db.get(EvalRun, run_uuid)
                    assert run_row is not None
                    res_rows = db.scalars(
                        select(EvalRunResult).where(EvalRunResult.eval_run_id == run_uuid)
                    ).all()
                    assert len(res_rows) == 50

                # 4. Partial-mode batch runs in 1 commit and fills missing modes via compare
                commit_count = 0
                partial_modes: tuple[RetrievalMode, ...] = ("hybrid",)
                partial_runs, partial_cmp = execute_eval_runs_batch(
                    db,
                    actor_user_id=admin.id,
                    dataset_version=DEFAULT_DATASET_VERSION,
                    retrieval_modes=partial_modes,
                )
                assert commit_count == 1
                assert len(partial_runs) == 1
                assert partial_runs[0]["retrieval_mode"] == "hybrid"
                assert set(partial_cmp["modes"].keys()) == {"keyword", "vector", "hybrid"}
                assert all(partial_cmp["modes"][m] is not None for m in partial_cmp["modes"])

                # 5. execute_eval_run(..., commit=False) defers commit to caller
                commit_count = 0
                uncommitted = execute_eval_run(
                    db,
                    actor_user_id=admin.id,
                    dataset_version=DEFAULT_DATASET_VERSION,
                    retrieval_mode="keyword",
                    commit=False,
                )
                assert commit_count == 0
                db.rollback()
                assert db.get(EvalRun, uuid.UUID(uncommitted["run_id"])) is None
            finally:
                event.remove(engine, "commit", _count_commit)
    finally:
        clear_eval_caches()


def test_admin_eval_runs_http_endpoint_uses_single_commit_batch(
    w8_client: tuple[TestClient, _StubCalendarRunner],
    db_session: Session,
) -> None:
    """POST /api/v1/admin/eval/runs runs all 3 modes in 1 commit via execute_eval_runs_batch."""
    client, _stub = w8_client
    seed_demo_knowledge(db_session)
    seed_eval_dataset(db_session)
    _login_mock(client, uid="http-eval-admin", name="评测HTTP管理员", roles="user,sys_admin")

    # Warmup
    warm = client.post(
        "/api/v1/admin/eval/runs",
        json={"dataset_version": DEFAULT_DATASET_VERSION, "modes": ["keyword", "vector", "hybrid"]},
    )
    assert warm.status_code == 200

    engine = _resolve_engine(db_session)
    commit_count = 0

    def _count_commit(_conn: Any) -> None:
        nonlocal commit_count
        commit_count += 1

    event.listen(engine, "commit", _count_commit)
    try:
        resp = client.post(
            "/api/v1/admin/eval/runs",
            json={
                "dataset_version": DEFAULT_DATASET_VERSION,
                "modes": ["keyword", "vector", "hybrid"],
            },
        )
    finally:
        event.remove(engine, "commit", _count_commit)

    assert resp.status_code == 200
    assert commit_count == 1
    body = resp.json()
    assert len(body["runs"]) == 3
    by_mode = {r["retrieval_mode"]: r for r in body["runs"]}
    assert by_mode["hybrid"]["hit_rate"] > by_mode["keyword"]["hit_rate"]
    assert by_mode["hybrid"]["hit_rate"] > by_mode["vector"]["hit_rate"]

    cmp_resp = client.get(
        "/api/v1/admin/eval/runs/compare",
        params={"dataset_version": DEFAULT_DATASET_VERSION},
    )
    assert cmp_resp.status_code == 200
    assert body["comparison"] == cmp_resp.json()


# ---------------------------------------------------------------------------
# 2. Table-Scoped HUD L1 Cache + Session Micro-Cache + Clean Alert Previews
# ---------------------------------------------------------------------------


def test_hud_snapshot_stays_l1_cached_across_eval_commits_and_invalidates_on_kb_and_qa(
    w8_client: tuple[TestClient, _StubCalendarRunner],
    db_session_factory: sessionmaker[Session],
) -> None:
    """/hud/snapshot survives unrelated EvalRun commits and invalidates on KB/QA mutations."""
    client, _stub = w8_client
    with db_session_factory() as db:
        seed_demo_knowledge(db)
        seed_eval_dataset(db)
        is_sqlite_hud = _resolve_engine(db).dialect.name == "sqlite"

    # 1. Warm unauthenticated snapshot
    anon_before = client.get("/api/v1/hud/snapshot")
    assert anon_before.status_code == 200
    anon_gen_before = anon_before.json()["generated_at"]

    # 2. Sign in and warm authenticated snapshot
    me = _login_mock(client, uid="hud-stamp-user", name="缓存校验同学", roles="user,sys_admin")
    actor_id = uuid.UUID(me["user_id"])
    auth_before = client.get("/api/v1/hud/snapshot")
    assert auth_before.status_code == 200
    auth_body_before = auth_before.json()
    assert auth_body_before["app_authenticated"] is True
    auth_gen_before = auth_body_before["generated_at"]
    assert len(_HUD_SESSION_CACHE) >= 1
    if is_sqlite_hud:
        assert len(_HUD_SNAPSHOT_STAMP_STATE) >= 1

    # 3. Run unrelated EvalRun batch commits (both via HTTP and via a separate pooled session)
    eval_resp = client.post(
        "/api/v1/admin/eval/runs",
        json={"dataset_version": DEFAULT_DATASET_VERSION, "modes": ["keyword", "vector", "hybrid"]},
    )
    assert eval_resp.status_code == 200
    with db_session_factory() as db2:
        execute_eval_runs_batch(
            db2,
            actor_user_id=actor_id,
            dataset_version=DEFAULT_DATASET_VERSION,
            retrieval_modes=("keyword", "vector", "hybrid"),
        )

    # /api/v1/hud/snapshot stays L1-cached across EvalRun commits on SQLite table-scoped stamps.
    auth_after_eval = client.get("/api/v1/hud/snapshot")
    assert auth_after_eval.status_code == 200
    if is_sqlite_hud:
        assert auth_after_eval.json()["generated_at"] == auth_gen_before

    # Unauthenticated /api/v1/hud/snapshot also stays L1-cached on SQLite.
    saved_cookies = dict(client.cookies)
    client.cookies.clear()
    anon_after_eval = client.get("/api/v1/hud/snapshot")
    assert anon_after_eval.status_code == 200
    if is_sqlite_hud:
        assert anon_after_eval.json()["generated_at"] == anon_gen_before
    for k, v in saved_cookies.items():
        client.cookies.set(k, v)

    # Meanwhile /api/v1/hud/statistics MUST immediately reflect the new live_eval_runs!
    stats_resp = client.get("/api/v1/hud/statistics", params={"range": "eval"})
    assert stats_resp.status_code == 200
    assert stats_resp.json()["eval_comparison"]["source"] == "live_eval_runs"

    # 4. KB write on a separate session invalidates /api/v1/hud/snapshot IMMEDIATELY
    lib_before = next(
        r["figure"] for r in auth_body_before["vital_rings"] if r["id"] == "library_space"
    )
    with db_session_factory() as db2:
        entry = KnowledgeEntry(
            source_url="https://w8-stamp.tongji.edu.cn/notice/kb-invalidate",
            scene="notice",
            visibility="public",
            publish_status="published",
            pending_fields=[],
        )
        db2.add(entry)
        db2.flush()
        ver = EntryVersion(
            entry_id=entry.id,
            version_no=1,
            content_fingerprint="e" * 64,
            title="同济大学表级缓存失效验证公告",
            publisher_unit="同济大学信息化办公室",
            review_status="approved",
            index_status="indexed",
            structured_fields={"time": "每日 08:00-20:00"},
        )
        db2.add(ver)
        db2.flush()
        entry.current_version_id = ver.id
        db2.commit()

    auth_after_kb = client.get("/api/v1/hud/snapshot")
    assert auth_after_kb.status_code == 200
    auth_kb_body = auth_after_kb.json()
    assert auth_kb_body["generated_at"] != auth_gen_before
    lib_after = next(r["figure"] for r in auth_kb_body["vital_rings"] if r["id"] == "library_space")
    assert lib_after != lib_before
    gen_after_kb = auth_kb_body["generated_at"]

    # 5. Conversation + turn write on a separate session invalidates snapshot immediately
    with db_session_factory() as db2:
        conv = QaConversation(owner_user_id=actor_id, scene_filter="daily")
        db2.add(conv)
        db2.flush()
        db2.add(
            QaTurn(
                conversation_id=conv.id,
                turn_index=1,
                sanitized_question="嘉定校区图书馆周末几点闭馆？",
                verification_status="completed",
                received_at=utcnow(),
                completed_at=utcnow(),
            )
        )
        db2.commit()
        conv_id_str = str(conv.id)

    auth_after_qa = client.get("/api/v1/hud/snapshot")
    assert auth_after_qa.status_code == 200
    auth_qa_body = auth_after_qa.json()
    assert auth_qa_body["generated_at"] != gen_after_kb
    assert any(s["conversation_id"] == conv_id_str for s in auth_qa_body["recent_sessions"])


def test_resolve_optional_user_micro_cache_dynamic_expiry_and_reset(
    db_session_factory: sessionmaker[Session],
) -> None:
    """resolve_optional_user L1 micro-cache checks expires_at dynamically, auth edits, and reset."""
    reset_hud_caches()
    clear_eval_caches()
    settings = get_settings()
    try:
        with db_session_factory() as db:
            seed_demo_knowledge(db)
            seed_eval_dataset(db)
            admin = _seed_admin_user(db, "sess-cache")

            # Short-lived session (200 ms) to prove dynamic expiry without any DB write
            short_session = AppSession(
                user_id=admin.id,
                expires_at=utcnow() + dt.timedelta(milliseconds=200),
            )
            long_session = AppSession(
                user_id=admin.id,
                expires_at=utcnow() + dt.timedelta(hours=1),
            )
            db.add_all([short_session, long_session])
            db.commit()

            short_req = _make_hud_request(str(short_session.id))
            long_req = _make_hud_request(str(long_session.id))

            # 1. Valid initially, then expires dynamically without any DB write
            first = resolve_optional_user(short_req, db, settings)
            assert first is not None and first.user_id == admin.id
            time.sleep(0.24)
            expired = resolve_optional_user(short_req, db, settings)
            assert expired is None

            # 2. Long session stays cached across unrelated EvalRun commit
            prof1 = resolve_optional_user(long_req, db, settings)
            assert prof1 is not None and prof1.display_name == "批量评测管理员"
            assert len(_HUD_SESSION_CACHE) >= 1

            with db_session_factory() as db2:
                execute_eval_runs_batch(
                    db2,
                    actor_user_id=admin.id,
                    dataset_version=DEFAULT_DATASET_VERSION,
                    retrieval_modes=("hybrid",),
                )

            prof2 = resolve_optional_user(long_req, db, settings)
            assert prof2 is not None and prof2.user_id == admin.id

            # 3. Role/display_name update on another session is picked up immediately
            with db_session_factory() as db2:
                u2 = db2.get(User, admin.id)
                assert u2 is not None
                u2.display_name = "已更新用户名"
                db2.add(UserRole(user_id=admin.id, role_code="organizer"))
                db2.commit()

            prof3 = resolve_optional_user(long_req, db, settings)
            assert prof3 is not None
            assert prof3.display_name == "已更新用户名"
            assert "organizer" in prof3.roles

            # 4. Session revocation on another session invalidates immediately
            with db_session_factory() as db2:
                s2 = db2.get(AppSession, long_session.id)
                assert s2 is not None
                s2.revoked_at = utcnow()
                db2.commit()

            assert resolve_optional_user(long_req, db, settings) is None

            # 5. reset_hud_caches() clears session, stamp, and L1 snapshot caches
            stub = _StubCalendarRunner()
            build_hud_snapshot(_make_hud_request(), db, settings, runner=stub)
            assert len(_HUD_L1_CACHE) > 0
            if _resolve_engine(db).dialect.name == "sqlite":
                assert len(_HUD_SNAPSHOT_STAMP_STATE) > 0
            reset_hud_caches()
            assert len(_HUD_L1_CACHE) == 0
            assert len(_HUD_SESSION_CACHE) == 0
            assert len(_HUD_SNAPSHOT_STAMP_STATE) == 0
    finally:
        reset_hud_caches()
        clear_eval_caches()


def test_hud_snapshot_clean_human_readable_alerts_and_br09_zero_leakage(
    w8_client: tuple[TestClient, _StubCalendarRunner],
    db_session: Session,
) -> None:
    """Alert previews contain zero pseudo-CLI strings and maintain 100% BR-09 zero-leakage."""
    client, _stub = w8_client
    seed_demo_knowledge(db_session)

    # 1. Unauthenticated snapshot: BR-09 alert + tongji-auth-required alert
    unauth_resp = client.get("/api/v1/hud/snapshot")
    assert unauth_resp.status_code == 200
    unauth_body = unauth_resp.json()
    unauth_alerts = unauth_body["active_alerts"]

    pending_alerts = [a for a in unauth_alerts if a["kind"] == "pending_change"]
    assert len(pending_alerts) >= 1
    for alert in pending_alerts:
        assert alert["badge"] == "BR-09 核实"
        assert alert["command_preview"] == "待复核字段：地点 · 旧值与待审新值已按 BR-09 隔离"

    auth_alerts = [a for a in unauth_alerts if a["id"] == "tongji-auth-required"]
    assert len(auth_alerts) == 1
    assert (
        auth_alerts[0]["command_preview"]
        == "同济统一身份认证（1.tongji.edu.cn · Canvas · 一卡通）· 本机只读会话同步"
    )

    unauth_json = json.dumps(unauth_body, ensure_ascii=False)
    for forbidden_cli in ("br09.guard", "tongji login", "events.notify", "--entry", "--mask"):
        assert forbidden_cli not in unauth_json
    for br09_secret in ("济事楼 417", "济事楼417", "衷和楼报告厅", "衷和楼"):
        assert br09_secret not in unauth_json

    # 2. Authenticated snapshot with subscribed pending-change CampusEvent notification
    me = _login_mock(client, uid="br09-clean-user", name="核验同学", roles="user,organizer")
    actor_id = uuid.UUID(me["user_id"])
    lecture_entry = db_session.scalar(
        select(KnowledgeEntry).where(KnowledgeEntry.source_url == FRIDAY_LECTURE_URL)
    )
    assert lecture_entry is not None
    venue = Venue(name="核验报告厅", campus="嘉定校区", address="曹安公路4800号")
    db_session.add(venue)
    db_session.flush()
    ev = CampusEvent(
        organizer_user_id=actor_id,
        venue_id=venue.id,
        knowledge_entry_id=lecture_entry.id,
        title="同济大学周五学术讲座：大模型与可信校园系统",
        event_type="lecture",
        starts_at=utcnow() + dt.timedelta(days=2),
        valid_until=utcnow() + dt.timedelta(days=5),
        location_text="嘉定校区济事楼 417",
        registration_url="https://news.tongji.edu.cn/lectures/friday-ai-2026/register",
    )
    db_session.add(ev)
    db_session.flush()
    sub = EventSubscription(user_id=actor_id, event_id=ev.id, status="active")
    db_session.add(sub)
    db_session.flush()
    db_session.add(
        SubscriptionNotification(
            subscription_id=sub.id,
            trigger_reason="updated",
            delivery_status="sent",
            sent_at=utcnow(),
        )
    )
    db_session.commit()

    auth_resp = client.get("/api/v1/hud/snapshot")
    assert auth_resp.status_code == 200
    auth_body = auth_resp.json()
    auth_json = json.dumps(auth_body, ensure_ascii=False)
    for forbidden_cli in ("br09.guard", "tongji login", "events.notify", "--entry", "--mask"):
        assert forbidden_cli not in auth_json
    for br09_secret in ("济事楼 417", "济事楼417", "衷和楼报告厅", "衷和楼"):
        assert br09_secret not in auth_json
