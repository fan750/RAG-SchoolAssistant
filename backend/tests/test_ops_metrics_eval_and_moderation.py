"""Tests for DES-08 quality metrics, 50-case 3-mode RAG evaluation, and moderation."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.main import create_app
from app.modules.ops.router import router as ops_router
from app.modules.ops.service import DATASET_V1_PATH, seed_eval_dataset
from app.persistence.demo_seed import FRIDAY_LECTURE_URL, seed_demo_knowledge
from app.persistence.models import (
    AnswerCitation,
    AnswerFeedback,
    AuditLog,
    DailyQualityMetric,
    DocumentChunk,
    EntryVersion,
    EvalCase,
    EvalRun,
    EvalRunResult,
    KnowledgeEntry,
    ModerationTicket,
    QaAnswer,
    QaConversation,
    QaTurn,
    User,
    utcnow,
)


@pytest.fixture()
def ops_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    app = create_app(enable_campus_tools=False)
    app.include_router(ops_router)
    with TestClient(app) as test_client:
        yield test_client


def _login(client: TestClient, uid: str, display_name: str, roles: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{display_name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302


def test_eval_dataset_json_schema_and_coverage() -> None:
    """Verify bundled eval_dataset_v1.json covers all 6 scenes, 5 outcomes, and 50 unique keys."""
    payload = json.loads(Path(DATASET_V1_PATH).read_text(encoding="utf-8"))
    assert payload["dataset_version"] == "tongji-eval-v1"
    cases = payload["cases"]
    assert len(cases) == 50

    case_keys = [c["case_key"] for c in cases]
    assert case_keys == [f"TJ-{i:02d}" for i in range(1, 51)]

    scenes = {c["scene"] for c in cases}
    assert scenes == {"lecture", "competition", "venue", "daily", "guide", "notice"}

    outcomes = {c["expected_outcome"] for c in cases}
    assert outcomes == {
        "complete",
        "partial_missing",
        "partial_pending_change",
        "pending_only",
        "refused",
    }

    difficulties = {c["difficulty"] for c in cases}
    assert difficulties == {
        "basic",
        "semantic_paraphrase",
        "exact_code",
        "pending_change",
        "out_of_scope",
    }

    for case in cases:
        assert isinstance(case["question"], str) and case["question"].strip()
        assert isinstance(case["expected_facts"], list)
        assert isinstance(case["expected_unconfirmed"], list)
        assert isinstance(case["expect_refusal"], bool)
        if case["expected_outcome"] == "refused":
            assert case["expect_refusal"] is True
        else:
            assert case["expect_refusal"] is False


def test_eval_seed_idempotency_and_demo_preservation(
    ops_client: TestClient,
    db_session: Session,
) -> None:
    """Seeding 50 cases is idempotent and never mutates existing demo knowledge entries."""
    seed_demo_knowledge(db_session)
    demo_before = db_session.scalar(
        select(KnowledgeEntry).where(KnowledgeEntry.source_url == FRIDAY_LECTURE_URL)
    )
    assert demo_before is not None
    orig_version_id = demo_before.current_version_id
    orig_pending = list(demo_before.pending_fields)

    _login(ops_client, "kb-admin-seed", "知识管理员", "kb_admin")

    first = ops_client.post("/api/v1/admin/eval/datasets/seed")
    assert first.status_code == 200
    body1 = first.json()
    assert body1["dataset_version"] == "tongji-eval-v1"
    assert body1["cases_created"] == 50
    assert body1["cases_updated"] == 0
    assert body1["total_cases"] == 50
    assert body1["kb_entries_created"] >= 28

    second = ops_client.post(
        "/api/v1/admin/eval/datasets/seed",
        json={"dataset_version": "tongji-eval-v1"},
    )
    assert second.status_code == 200
    body2 = second.json()
    assert body2["cases_created"] == 0
    assert body2["cases_updated"] == 0
    assert body2["total_cases"] == 50
    assert body2["kb_entries_created"] == 0
    assert body2["kb_chunks_created"] == 0

    # Verify dataset list endpoint
    datasets_resp = ops_client.get("/api/v1/admin/eval/datasets")
    assert datasets_resp.status_code == 200
    datasets = datasets_resp.json()
    assert len(datasets) == 1
    assert datasets[0]["dataset_version"] == "tongji-eval-v1"
    assert datasets[0]["case_count"] == 50
    assert set(datasets[0]["scenes"].keys()) == {
        "lecture",
        "competition",
        "venue",
        "daily",
        "guide",
        "notice",
    }

    # Verify demo entry was untouched
    db_session.expire_all()
    demo_after = db_session.scalar(
        select(KnowledgeEntry).where(KnowledgeEntry.source_url == FRIDAY_LECTURE_URL)
    )
    assert demo_after is not None
    assert demo_after.current_version_id == orig_version_id
    assert list(demo_after.pending_fields) == orig_pending

    total_db_cases = len(
        db_session.scalars(
            select(EvalCase.id).where(EvalCase.dataset_version == "tongji-eval-v1")
        ).all()
    )
    assert total_db_cases == 50


def test_three_mode_eval_benchmark_and_compare(
    ops_client: TestClient,
    db_session: Session,
) -> None:
    """Run keyword, vector, and hybrid on all 50 cases and verify ADR-003 differentiation."""
    seed_demo_knowledge(db_session)
    _login(ops_client, "sys-admin-eval", "系统管理员", "sys_admin")

    seed_resp = ops_client.post("/api/v1/admin/eval/datasets/seed")
    assert seed_resp.status_code == 200

    run_resp = ops_client.post(
        "/api/v1/admin/eval/runs",
        json={
            "dataset_version": "tongji-eval-v1",
            "modes": ["keyword", "vector", "hybrid"],
        },
    )
    assert run_resp.status_code == 200
    payload = run_resp.json()
    assert payload["dataset_version"] == "tongji-eval-v1"
    runs = payload["runs"]
    assert len(runs) == 3

    by_mode = {item["retrieval_mode"]: item for item in runs}
    assert set(by_mode.keys()) == {"keyword", "vector", "hybrid"}

    kw = by_mode["keyword"]
    vec = by_mode["vector"]
    hyb = by_mode["hybrid"]

    for summary in (kw, vec, hyb):
        assert summary["total_cases"] == 50
        assert 0.0 <= summary["hit_rate"] <= 1.0
        assert 0.0 <= summary["citation_accuracy"] <= 1.0
        assert 0.0 <= summary["refusal_accuracy"] <= 1.0
        assert summary["avg_latency_ms"] >= 0.0
        assert summary["p95_latency_ms"] >= 0.0

    # ADR-003 core assertions: hybrid combines strengths of keyword + vector
    assert hyb["hit_rate"] >= kw["hit_rate"]
    assert hyb["hit_rate"] >= vec["hit_rate"]
    assert hyb["hit_rate"] > kw["hit_rate"]
    assert hyb["hit_rate"] > vec["hit_rate"]
    assert hyb["refusal_accuracy"] >= 0.95
    assert hyb["citation_accuracy"] >= 0.95

    # Verify EvalRun and EvalRunResult rows persisted with detail_json fields
    db_runs = db_session.scalars(select(EvalRun)).all()
    assert len(db_runs) == 3
    hyb_results = db_session.scalars(
        select(EvalRunResult).where(EvalRunResult.eval_run_id == uuid.UUID(hyb["run_id"]))
    ).all()
    assert len(hyb_results) == 50
    for row in hyb_results:
        detail = row.detail_json
        assert detail["retrieval_mode"] == "hybrid"
        assert isinstance(detail["latency_ms"], (int, float))
        assert detail["predicted_outcome"] in {
            "complete",
            "partial_missing",
            "partial_pending_change",
            "pending_only",
            "refused",
        }
        assert isinstance(detail["top_chunk_ids"], list)
        assert isinstance(detail["reason"], str) and detail["reason"]

    # Verify GET /api/v1/admin/eval/runs lists all 3 runs
    list_resp = ops_client.get(
        "/api/v1/admin/eval/runs",
        params={"dataset_version": "tongji-eval-v1"},
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 3

    # Verify GET /api/v1/admin/eval/runs/compare reports positive deltas and difficulty splits
    cmp_resp = ops_client.get(
        "/api/v1/admin/eval/runs/compare",
        params={"dataset_version": "tongji-eval-v1"},
    )
    assert cmp_resp.status_code == 200
    cmp = cmp_resp.json()
    assert cmp["dataset_version"] == "tongji-eval-v1"
    assert cmp["hybrid_vs_keyword_hit_delta"] == pytest.approx(
        round(hyb["hit_rate"] - kw["hit_rate"], 4)
    )
    assert cmp["hybrid_vs_vector_hit_delta"] == pytest.approx(
        round(hyb["hit_rate"] - vec["hit_rate"], 4)
    )
    assert cmp["hybrid_vs_keyword_hit_delta"] > 0
    assert cmp["hybrid_vs_vector_hit_delta"] > 0

    # Keyword excels on exact_code; vector excels on semantic_paraphrase; hybrid excels on both
    by_diff = cmp["by_difficulty"]
    assert by_diff["exact_code"]["keyword"] > by_diff["exact_code"]["vector"]
    assert by_diff["semantic_paraphrase"]["vector"] > by_diff["semantic_paraphrase"]["keyword"]
    assert by_diff["exact_code"]["hybrid"] >= by_diff["exact_code"]["keyword"]
    assert by_diff["semantic_paraphrase"]["hybrid"] >= by_diff["semantic_paraphrase"]["vector"]
    assert len(cmp["case_diffs"]) > 0

    # Verify all 8 BR-09 pending_change cases pass with exact outcome and zero leakage
    pending_details = {
        r.detail_json["case_key"]: r.detail_json
        for r in hyb_results
        if r.detail_json["difficulty"] == "pending_change"
    }
    assert len(pending_details) == 8
    for ck, detail in pending_details.items():
        assert detail["predicted_outcome"] == detail["expected_outcome"], ck
        assert "泄漏" not in detail["reason"], ck

    # Verify single-mode alias normalization (`keyword_only` -> `keyword`)
    alias_resp = ops_client.post(
        "/api/v1/admin/eval/runs",
        json={"dataset_version": "tongji-eval-v1", "retrieval_mode": "keyword_only"},
    )
    assert alias_resp.status_code == 200
    assert len(alias_resp.json()["runs"]) == 1
    assert alias_resp.json()["runs"][0]["retrieval_mode"] == "keyword"

    # Also test explicit baseline_run_id vs candidate_run_id pairwise compare
    pair_resp = ops_client.get(
        "/api/v1/admin/eval/runs/compare",
        params={"baseline_run_id": kw["run_id"], "candidate_run_id": hyb["run_id"]},
    )
    assert pair_resp.status_code == 200
    pair_data = pair_resp.json()
    assert pair_data["deltas"]["hit_rate_delta"] == pytest.approx(
        round(hyb["hit_rate"] - kw["hit_rate"], 4)
    )
    assert len(pair_data["case_diffs"]) > 0


def test_quality_metrics_aggregation_and_persistence(
    ops_client: TestClient,
    db_session: Session,
) -> None:
    """Verify /api/v1/admin/metrics/quality aggregates turns, citations, feedback, and scenes."""
    seed_eval_dataset(db_session)
    _login(ops_client, "kb-admin-metrics", "指标管理员", "kb_admin")

    student = User(
        campus_uid_hash="metric-student-" + "a" * 49,
        display_name="指标测试同学",
    )
    db_session.add(student)
    db_session.flush()

    lecture_chunk = db_session.scalar(
        select(DocumentChunk)
        .join(EntryVersion, EntryVersion.id == DocumentChunk.version_id)
        .join(KnowledgeEntry, KnowledgeEntry.id == EntryVersion.entry_id)
        .where(KnowledgeEntry.scene == "lecture")
    )
    assert lecture_chunk is not None

    # Seed 2 conversations: lecture (1 cited complete + 1 refused), daily (1 uncited complete)
    conv_lec = QaConversation(owner_user_id=student.id, scene_filter="lecture")
    conv_daily = QaConversation(owner_user_id=student.id, scene_filter="daily")
    db_session.add_all([conv_lec, conv_daily])
    db_session.flush()

    now = utcnow()
    t1 = QaTurn(
        conversation_id=conv_lec.id,
        turn_index=1,
        sanitized_question="高等讲堂第128期几点开始？",
        verification_status="completed",
        received_at=now,
        completed_at=now,
    )
    t2 = QaTurn(
        conversation_id=conv_lec.id,
        turn_index=2,
        sanitized_question="同济有没有火星基地讲座？",
        verification_status="completed",
        received_at=now,
        completed_at=now,
    )
    t3 = QaTurn(
        conversation_id=conv_daily.id,
        turn_index=1,
        sanitized_question="嘉定班车末班车几点？",
        verification_status="completed",
        received_at=now - dt.timedelta(days=3),
        completed_at=now - dt.timedelta(days=3),
    )
    db_session.add_all([t1, t2, t3])
    db_session.flush()

    a1 = QaAnswer(
        turn_id=t1.id,
        result_type="complete",
        confirmed_facts=[{"fact_key": "time", "statement": "周四 15:00-17:00"}],
        unconfirmed_items=[],
        pending_notices=[],
    )
    a2 = QaAnswer(
        turn_id=t2.id,
        result_type="refused",
        confirmed_facts=[],
        unconfirmed_items=[],
        pending_notices=[],
        help_entry_url="https://all.tongji.edu.cn/help",
    )
    a3 = QaAnswer(
        turn_id=t3.id,
        result_type="complete",
        confirmed_facts=[{"fact_key": "time", "statement": "20:30"}],
        unconfirmed_items=[],
        pending_notices=[],
    )
    db_session.add_all([a1, a2, a3])
    db_session.flush()

    db_session.add(
        AnswerCitation(
            answer_id=a1.id,
            chunk_id=lecture_chunk.id,
            fact_key="time",
            excerpt="举办时间为周四 15:00-17:00",
            source_locator="正文第 1 段",
        )
    )
    db_session.add_all(
        [
            AnswerFeedback(answer_id=a1.id, user_id=student.id, helpful=True, updated_at=now),
            AnswerFeedback(answer_id=a2.id, user_id=student.id, helpful=False, updated_at=now),
            AnswerFeedback(answer_id=a3.id, user_id=student.id, helpful=True, updated_at=now),
        ]
    )
    db_session.commit()

    # Daily metrics should include t1 and t2 (t3 is 3 days ago)
    daily_resp = ops_client.get("/api/v1/admin/metrics/quality", params={"period": "daily"})
    assert daily_resp.status_code == 200
    daily = daily_resp.json()
    assert daily["period_type"] == "daily"
    assert daily["total_questions"] == 2
    assert daily["refusal_rate"] == pytest.approx(0.5)
    assert daily["citation_coverage"] == pytest.approx(1.0)
    assert daily["helpful_rate"] == pytest.approx(0.5)
    assert len(daily["by_scene"]) == 1
    assert daily["by_scene"][0]["scene"] == "lecture"
    assert len(daily["top_unanswered"]) == 1
    assert daily["top_unanswered"][0]["question"] == "同济有没有火星基地讲座？"

    # Weekly metrics should include all 3 turns across lecture + daily
    weekly_resp = ops_client.get("/api/v1/admin/metrics/quality", params={"period_type": "weekly"})
    assert weekly_resp.status_code == 200
    weekly = weekly_resp.json()
    assert weekly["period_type"] == "weekly"
    assert weekly["total_questions"] == 3
    assert weekly["refusal_rate"] == pytest.approx(round(1 / 3, 4))
    assert weekly["citation_coverage"] == pytest.approx(0.5)
    assert weekly["helpful_rate"] == pytest.approx(round(2 / 3, 4))
    assert {row["scene"] for row in weekly["by_scene"]} == {"lecture", "daily"}

    # Scene filter works cleanly and does not trigger duplicate DailyQualityMetric upsert
    scene_resp = ops_client.get(
        "/api/v1/admin/metrics/quality",
        params={"period": "weekly", "scene": "lecture"},
    )
    assert scene_resp.status_code == 200
    assert scene_resp.json()["total_questions"] == 2

    persisted_rows = db_session.scalars(select(DailyQualityMetric)).all()
    assert len(persisted_rows) >= 3


def test_moderation_queue_resolution_and_rbac_403(
    ops_client: TestClient,
    db_session: Session,
) -> None:
    """Verify moderation listing, PATCH resolution with audit log, and strict admin RBAC."""
    # Seed a pending moderation ticket in DB
    student = User(
        campus_uid_hash="mod-student-" + "b" * 52,
        display_name="测试学生",
    )
    db_session.add(student)
    db_session.flush()

    conv = QaConversation(owner_user_id=student.id, scene_filter="notice")
    db_session.add(conv)
    db_session.flush()

    turn = QaTurn(
        conversation_id=conv.id,
        turn_index=1,
        sanitized_question="触发敏感复核测试词",
        verification_status="pending_moderation",
    )
    db_session.add(turn)
    db_session.flush()

    ticket = ModerationTicket(
        turn_id=turn.id,
        block_reason="sensitive_keyword_matched",
        restricted_content="包含受限测试内容片段",
        status="pending",
    )
    db_session.add(ticket)
    db_session.commit()

    # 1. Anonymous user receives 401 on all DES-08 endpoints
    for method, path in (
        ("GET", "/api/v1/admin/metrics/quality"),
        ("GET", "/api/v1/admin/eval/datasets"),
        ("POST", "/api/v1/admin/eval/datasets/seed"),
        ("POST", "/api/v1/admin/eval/runs"),
        ("GET", "/api/v1/admin/eval/runs"),
        ("GET", "/api/v1/admin/eval/runs/compare"),
        ("GET", "/api/v1/admin/moderation"),
        ("PATCH", f"/api/v1/admin/moderation/{ticket.id}"),
    ):
        resp = ops_client.request(method, path)
        assert resp.status_code == 401

    # 2. Normal student (`user`) and `organizer` receive 403 on all DES-08 endpoints
    for uid, role in (("normal-u", "user"), ("org-u", "organizer")):
        _login(ops_client, uid, f"角色-{role}", role)
        assert ops_client.get("/api/v1/admin/metrics/quality").status_code == 403
        assert ops_client.get("/api/v1/admin/eval/datasets").status_code == 403
        assert ops_client.post("/api/v1/admin/eval/datasets/seed").status_code == 403
        assert (
            ops_client.post("/api/v1/admin/eval/runs", json={"modes": ["hybrid"]}).status_code
            == 403
        )
        assert ops_client.get("/api/v1/admin/eval/runs").status_code == 403
        assert ops_client.get("/api/v1/admin/eval/runs/compare").status_code == 403
        assert ops_client.get("/api/v1/admin/moderation").status_code == 403
        assert (
            ops_client.patch(
                f"/api/v1/admin/moderation/{ticket.id}",
                json={"status": "blocked", "resolution": "越权尝试"},
            ).status_code
            == 403
        )

    # 3. kb_admin lists pending moderation tickets and resolves one
    _login(ops_client, "kb-admin-mod", "审核管理员", "kb_admin")
    list_resp = ops_client.get("/api/v1/admin/moderation", params={"status": "pending"})
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["id"] == str(ticket.id)
    assert items[0]["status"] == "pending"
    assert items[0]["question_preview"] == "触发敏感复核测试词"

    patch_resp = ops_client.patch(
        f"/api/v1/admin/moderation/{ticket.id}",
        json={"status": "blocked", "resolution": "确认命中校园安全规则，维持拦截"},
    )
    assert patch_resp.status_code == 200
    resolved = patch_resp.json()
    assert resolved["status"] == "blocked"
    assert resolved["resolution"] == "确认命中校园安全规则，维持拦截"
    assert resolved["handler_user_id"] is not None
    assert resolved["handled_at"] is not None

    # Confirm empty pending queue and persisted AuditLog
    pending_after = ops_client.get("/api/v1/admin/moderation", params={"status": "pending"})
    assert pending_after.status_code == 200
    assert pending_after.json() == []

    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.target_type == "moderation_ticket",
            AuditLog.target_id == str(ticket.id),
        )
    )
    assert audit is not None
    assert audit.action == "resolve_moderation"

    # Blank resolution rejected with 422
    blank_resp = ops_client.patch(
        f"/api/v1/admin/moderation/{ticket.id}",
        json={"status": "approved", "resolution": "   "},
    )
    assert blank_resp.status_code == 422

    # Missing ticket returns 404
    missing_resp = ops_client.patch(
        f"/api/v1/admin/moderation/{uuid.uuid4()}",
        json={"status": "resolved", "resolution": "不存在"},
    )
    assert missing_resp.status_code == 404
