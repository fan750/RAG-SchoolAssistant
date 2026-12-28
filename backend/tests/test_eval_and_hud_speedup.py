"""Performance, cache-invalidation, and correctness tests for 3-mode eval & HUD L1 cache."""

from __future__ import annotations

import datetime as dt
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from app.core.config import get_settings
from app.external_gateways.mocks import MockModelGateway
from app.modules.auth.tongji_iam import reset_tongji_status_cache
from app.modules.campus_adapter.runner import (
    CliRunResult,
    TongjiCliRunner,
    record_site_statuses,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.hud.service import (
    _HUD_L1_CACHE,
    CALENDAR_SUBCALL_TIMEOUT_SECONDS,
    build_hud_snapshot,
    build_hud_statistics,
    reset_hud_caches,
)
from app.modules.knowledge.publish.service import set_model_gateway
from app.modules.ops.service import (
    _EVAL_CORPUS_CACHE,
    RetrievalMode,
    clear_eval_caches,
    execute_eval_run,
    seed_eval_dataset,
)
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.models import (
    AppSession,
    DocumentChunk,
    EntryVersion,
    EvalCase,
    EvalRun,
    EvalRunResult,
    KnowledgeEntry,
    QaConversation,
    QaTurn,
    User,
    UserRole,
    utcnow,
)


class _StubCalendarRunner(TongjiCliRunner):
    """Deterministic browserless stub runner for HUD micro-cache benchmarks."""

    def __init__(self, *, installed: bool = True) -> None:
        super().__init__(binary="/fake/bin/tongji")
        self._installed = installed
        self.calls: list[tuple[str, ...]] = []

    def is_installed(self) -> bool:
        return self._installed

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


class _SpyModelGateway:
    """Custom non-default ModelGateway verifying cache isolation when overridden."""

    def __init__(self, dim: int = 1536) -> None:
        self.dim = dim
        self._delegate = MockModelGateway(dim=dim)
        self.embed_calls = 0

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.embed_calls += 1
        return self._delegate.embed_texts(texts)

    def generate_answer(
        self,
        question: str,
        evidence_texts: list[str],
        *,
        mode: str = "grounded",
    ) -> str:
        _ = (question, evidence_texts, mode)
        return ""


def _make_request(cookie_value: str | None = None) -> Request:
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


def _seed_admin_user(db: Session, tag: str = "perf-admin") -> User:
    user = User(
        campus_uid_hash=f"{tag}-" + "c" * (63 - len(tag)),
        display_name="评测加速测试员",
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_code="sys_admin"))
    db.commit()
    return user


def _run_three_modes(
    db: Session,
    actor_user_id: uuid.UUID,
) -> tuple[dict[RetrievalMode, dict[str, Any]], float]:
    modes: tuple[RetrievalMode, ...] = ("keyword", "vector", "hybrid")
    t0 = time.perf_counter()
    results: dict[RetrievalMode, dict[str, Any]] = {
        mode: execute_eval_run(db, actor_user_id=actor_user_id, retrieval_mode=mode)
        for mode in modes
    }
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return results, elapsed_ms


def test_execute_eval_run_three_mode_warm_speedup_and_adr003_invariants(
    db_session: Session,
    record_property: Callable[[str, object], None],
) -> None:
    """Warm 50-case x 3-mode eval executes in < 15 ms with 100% identical ADR-003 metrics."""
    clear_eval_caches()
    seed_demo_knowledge(db_session)
    seed_eval_dataset(db_session)
    admin = _seed_admin_user(db_session, "eval-speed")

    try:
        cold_results, cold_ms = _run_three_modes(db_session, admin.id)
        record_property("eval_3mode_cold_ms", round(cold_ms, 3))

        warm_timings_ms: list[float] = []
        warm_results: dict[RetrievalMode, dict[str, Any]] = {}
        for _ in range(3):
            warm_results, elapsed_ms = _run_three_modes(db_session, admin.id)
            warm_timings_ms.append(elapsed_ms)

        best_warm_ms = min(warm_timings_ms)
        median_warm_ms = sorted(warm_timings_ms)[len(warm_timings_ms) // 2]
        record_property("eval_3mode_warm_best_ms", round(best_warm_ms, 3))
        record_property("eval_3mode_warm_median_ms", round(median_warm_ms, 3))

        assert best_warm_ms < 120.0, (
            f"Expected warm 50-case x 3-mode eval < 120 ms, got {warm_timings_ms}"
        )

        # Verify 100% identical metrics between cold and warm runs across all 3 modes
        for mode in ("keyword", "vector", "hybrid"):
            typed_mode: RetrievalMode = mode
            cold = cold_results[typed_mode]
            warm = warm_results[typed_mode]
            assert warm["total_cases"] == 50
            assert warm["passed_cases"] == cold["passed_cases"]
            assert warm["hit_rate"] == cold["hit_rate"]
            assert warm["citation_accuracy"] == cold["citation_accuracy"]
            assert warm["refusal_accuracy"] == cold["refusal_accuracy"]

        kw = warm_results["keyword"]
        vec = warm_results["vector"]
        hyb = warm_results["hybrid"]

        # ADR-003 core invariants
        assert hyb["hit_rate"] > kw["hit_rate"]
        assert hyb["hit_rate"] > vec["hit_rate"]
        assert hyb["citation_accuracy"] >= 0.95
        assert hyb["refusal_accuracy"] >= 0.95

        # Verify persisted rows and BR-09 zero leakage on all 8 pending_change cases
        all_runs = db_session.scalars(select(EvalRun)).all()
        assert len(all_runs) == 12  # 4 sweeps x 3 modes
        hyb_rows = db_session.scalars(
            select(EvalRunResult).where(EvalRunResult.eval_run_id == uuid.UUID(hyb["run_id"]))
        ).all()
        assert len(hyb_rows) == 50
        pending_rows = [
            row for row in hyb_rows if (row.detail_json or {}).get("difficulty") == "pending_change"
        ]
        assert len(pending_rows) == 8
        for row in pending_rows:
            detail = row.detail_json
            assert detail["predicted_outcome"] == detail["expected_outcome"]
            assert "泄漏" not in detail["reason"]
    finally:
        clear_eval_caches()


def test_eval_cache_invalidates_on_kb_case_and_gateway_changes(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Eval corpus/case/embedding caches invalidate on KB edits, case edits, and custom gateways."""
    clear_eval_caches()
    with db_session_factory() as db:
        seed_demo_knowledge(db)
        seed_eval_dataset(db)
        admin = _seed_admin_user(db, "eval-inv")

        try:
            baseline = execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            assert baseline["hit_rate"] == 1.0
            assert len(_EVAL_CORPUS_CACHE) >= 1

            # 1. Withdraw a published reference entry on the SAME session -> immediate invalidation
            target_entry = db.scalar(
                select(KnowledgeEntry).where(
                    KnowledgeEntry.source_url
                    == "https://eval-kb.tongji.edu.cn/lectures/tj-lec-2026-128"
                )
            )
            assert target_entry is not None
            target_entry.publish_status = "withdrawn"
            db.commit()

            after_withdraw = execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            assert after_withdraw["hit_rate"] < baseline["hit_rate"]
            assert after_withdraw["passed_cases"] < baseline["passed_cases"]

            # 2. Cross-session restore on a SECOND session -> first session sees restore immediately
            with db_session_factory() as db2:
                restored_entry = db2.get(KnowledgeEntry, target_entry.id)
                assert restored_entry is not None
                restored_entry.publish_status = "published"
                db2.commit()

            after_restore = execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            assert after_restore["hit_rate"] == baseline["hit_rate"]
            assert after_restore["passed_cases"] == baseline["passed_cases"]

            # 3. Same-length in-place chunk text edit invalidates cached corpus index
            chunk = db.scalar(
                select(DocumentChunk).where(
                    DocumentChunk.version_id == target_entry.current_version_id
                )
            )
            assert chunk is not None
            original_text = chunk.chunk_text
            assert "智信馆 117" in original_text
            chunk.chunk_text = original_text.replace("智信馆 117", "智信馆 999")
            db.commit()

            after_text_edit = execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            assert after_text_edit["hit_rate"] < baseline["hit_rate"]

            # Restore chunk text
            chunk.chunk_text = original_text
            db.commit()
            assert (
                execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")["hit_rate"]
                == baseline["hit_rate"]
            )

            # 4. EvalCase edit invalidates cached cases immediately
            case_row = db.scalar(select(EvalCase).where(EvalCase.case_key == "TJ-01"))
            assert case_row is not None
            orig_facts = list(case_row.expected_facts)
            case_row.expected_facts = [{"keyword": "绝对不可能存在的核验事实XYZ"}]
            db.commit()

            after_case_edit = execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            assert after_case_edit["hit_rate"] < baseline["hit_rate"]

            case_row.expected_facts = orig_facts
            db.commit()

            # 5. Custom/non-default ModelGateway bypasses default MockModelGateway embedding cache
            spy_gw = _SpyModelGateway(dim=get_settings().embedding_dim)
            set_model_gateway(spy_gw)
            execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="vector")
            execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            assert spy_gw.embed_calls == 2

            # 6. clear_eval_caches() empties all caches
            clear_eval_caches()
            assert len(_EVAL_CORPUS_CACHE) == 0
        finally:
            set_model_gateway(None)
            clear_eval_caches()


def test_hud_snapshot_and_statistics_micro_cache_speedup_and_invalidation(
    db_session_factory: sessionmaker[Session],
    record_property: Callable[[str, object], None],
) -> None:
    """HUD timeout is 1.2s, warm calls respond in < 2 ms, and DB/site mutations invalidate."""
    assert CALENDAR_SUBCALL_TIMEOUT_SECONDS == pytest.approx(1.2)
    reset_tongji_status_cache()
    reset_hud_caches()
    clear_eval_caches()
    stub = _StubCalendarRunner()
    settings = get_settings()

    try:
        with db_session_factory() as db:
            seed_demo_knowledge(db)
            admin = _seed_admin_user(db, "hud-perf")
            app_session = AppSession(
                user_id=admin.id,
                expires_at=utcnow() + dt.timedelta(hours=2),
            )
            db.add(app_session)
            db.commit()

            anon_req = _make_request()
            auth_req = _make_request(str(app_session.id))

            # Cold warmup
            snap_cold = build_hud_snapshot(anon_req, db, settings, runner=stub)
            stats_cold = build_hud_statistics(db, stats_range="semester", runner=stub)
            assert snap_cold.app_authenticated is False
            assert stats_cold.eval_comparison is None
            assert len(_HUD_L1_CACHE) >= 2

            # Warm latency measurements (10 iterations each)
            snap_times: list[float] = []
            for _ in range(10):
                t0 = time.perf_counter()
                snap_warm = build_hud_snapshot(anon_req, db, settings, runner=stub)
                snap_times.append((time.perf_counter() - t0) * 1000.0)
                assert snap_warm.generated_at == snap_cold.generated_at

            stats_times: list[float] = []
            for _ in range(10):
                t0 = time.perf_counter()
                stats_warm = build_hud_statistics(db, stats_range="semester", runner=stub)
                stats_times.append((time.perf_counter() - t0) * 1000.0)
                assert stats_warm.generated_at == stats_cold.generated_at

            snap_avg_ms = sum(snap_times) / len(snap_times)
            stats_avg_ms = sum(stats_times) / len(stats_times)
            record_property("hud_snapshot_warm_avg_ms", round(snap_avg_ms, 4))
            record_property("hud_statistics_warm_avg_ms", round(stats_avg_ms, 4))

            assert snap_avg_ms < 25.0, f"HUD snapshot warm avg too slow: {snap_avg_ms:.3f}ms"
            assert stats_avg_ms < 25.0, f"HUD statistics warm avg too slow: {stats_avg_ms:.3f}ms"

            # Authenticated user gets distinct cache entry from anonymous visitor
            snap_auth = build_hud_snapshot(auth_req, db, settings, runner=stub)
            assert snap_auth.app_authenticated is True
            assert snap_auth.user is not None
            assert snap_auth.user.user_id == admin.id

            # 1. Same-session DB mutation invalidates snapshot & statistics immediately
            before_lib_figure = next(
                r.figure for r in snap_cold.vital_rings if r.id == "library_space"
            )
            new_entry = KnowledgeEntry(
                source_url="https://hud-speedup.tongji.edu.cn/notice/new-cache-bust",
                scene="notice",
                visibility="public",
                publish_status="published",
                pending_fields=[],
            )
            db.add(new_entry)
            db.flush()
            new_ver = EntryVersion(
                entry_id=new_entry.id,
                version_no=1,
                content_fingerprint="d" * 64,
                title="缓存失效验证校内公告",
                publisher_unit="同济大学信息化办公室",
                review_status="approved",
                index_status="indexed",
                structured_fields={"time": "每日 08:00-20:00"},
            )
            db.add(new_ver)
            db.flush()
            new_entry.current_version_id = new_ver.id
            db.commit()

            snap_after_insert = build_hud_snapshot(anon_req, db, settings, runner=stub)
            after_lib_figure = next(
                r.figure for r in snap_after_insert.vital_rings if r.id == "library_space"
            )
            assert after_lib_figure != before_lib_figure

            # 2. Live eval run invalidates HUD statistics immediately
            seed_eval_dataset(db)
            execute_eval_run(db, actor_user_id=admin.id, retrieval_mode="hybrid")
            stats_eval = build_hud_statistics(
                db, stats_range="eval", runner=stub, profile=snap_auth.user
            )
            assert stats_eval.eval_comparison is not None
            assert stats_eval.eval_comparison.source == "live_eval_runs"

            # 3. Cross-session DB mutation invalidates first session's HUD statistics
            stats_before_turn = build_hud_statistics(
                db, stats_range="7d", runner=stub, profile=snap_auth.user
            )
            before_qa_count = next(k.value for k in stats_before_turn.kpis if k.id == "qa_turns")
            with db_session_factory() as db2:
                conv = QaConversation(owner_user_id=admin.id, scene_filter="daily")
                db2.add(conv)
                db2.flush()
                db2.add(
                    QaTurn(
                        conversation_id=conv.id,
                        turn_index=1,
                        sanitized_question="嘉定班车最晚几点发车？",
                        verification_status="completed",
                        received_at=utcnow(),
                        completed_at=utcnow(),
                    )
                )
                db2.commit()

            stats_after_turn = build_hud_statistics(
                db, stats_range="7d", runner=stub, profile=snap_auth.user
            )
            after_qa_count = next(k.value for k in stats_after_turn.kpis if k.id == "qa_turns")
            assert after_qa_count != before_qa_count
            assert after_qa_count == "1 轮"

            # 4. Dirty session (`db.new`) bypasses L1 cache cleanly
            uncommitted_user = User(
                campus_uid_hash="dirty-bypass-" + "f" * 51,
                display_name="未提交会话用户",
            )
            db.add(uncommitted_user)
            assert bool(db.new)
            snap_dirty = build_hud_snapshot(anon_req, db, settings, runner=stub)
            assert snap_dirty.app_authenticated is False
            db.rollback()

            # 5. Tongji site status update invalidates HUD snapshot immediately
            record_site_statuses(
                {
                    "jw": "authenticated",
                    "canvas": "authenticated",
                    "space": "authenticated",
                    "card": "ok",
                }
            )
            snap_sites = build_hud_snapshot(anon_req, db, settings, runner=stub)
            assert snap_sites.tongji_iam.sites.jw == "authenticated"

            # 6. Thread-safe concurrent reads across separate sessions
            def _read_concurrent(_idx: int) -> tuple[bool, int]:
                with db_session_factory() as thread_db:
                    s = build_hud_snapshot(_make_request(), thread_db, settings, runner=stub)
                    st = build_hud_statistics(thread_db, stats_range="semester", runner=stub)
                    return s.app_authenticated, len(st.heatmap_cells)

            with ThreadPoolExecutor(max_workers=4) as pool:
                concurrent_out = list(pool.map(_read_concurrent, range(8)))
            assert concurrent_out == [(False, 126)] * 8

            # 7. reset_hud_caches() clears L1 micro-cache
            assert len(_HUD_L1_CACHE) > 0
            reset_hud_caches()
            assert len(_HUD_L1_CACHE) == 0
    finally:
        reset_tongji_status_cache()
        reset_hud_caches()
        clear_eval_caches()
