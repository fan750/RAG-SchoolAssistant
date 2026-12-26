"""Health check, 32-table ER parity, role seeding, and DB CHECK constraint tests."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.persistence.models import (
    Base,
    EntryVersion,
    KnowledgeEntry,
    QaAnswer,
    QaConversation,
    QaTurn,
    Role,
    User,
)
from app.persistence.seed import seed_fixed_roles

EXPECTED_32_TABLES = {
    "users",
    "roles",
    "user_roles",
    "app_sessions",
    "audit_logs",
    "crawl_sources",
    "crawl_runs",
    "crawl_run_versions",
    "import_tasks",
    "knowledge_entries",
    "entry_versions",
    "source_snapshots",
    "poster_extractions",
    "document_chunks",
    "review_records",
    "qa_conversations",
    "qa_turns",
    "qa_answers",
    "answer_citations",
    "answer_feedbacks",
    "correction_reports",
    "correction_report_entries",
    "consultation_tickets",
    "venues",
    "campus_events",
    "event_subscriptions",
    "subscription_notifications",
    "daily_quality_metrics",
    "eval_cases",
    "eval_runs",
    "eval_run_results",
    "moderation_tickets",
}


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "app_version": "0.1.0",
        "database": "ok",
    }
    assert "X-Request-ID" in resp.headers


def test_orm_metadata_matches_exact_32_tables() -> None:
    assert set(Base.metadata.tables.keys()) == EXPECTED_32_TABLES


def test_seed_fixed_roles_is_idempotent(db_session: Session) -> None:
    inserted_again = seed_fixed_roles(db_session)
    assert inserted_again == 0
    role_codes = set(db_session.scalars(select(Role.code)).all())
    assert role_codes == {"visitor", "user", "organizer", "kb_admin", "sys_admin"}


def test_qa_turns_accepts_failed_and_cancelled_and_enforces_repair_limit(
    db_session: Session,
) -> None:
    user = User(campus_uid_hash="hash-turn-test", display_name="测试同学")
    db_session.add(user)
    db_session.flush()
    conv = QaConversation(owner_user_id=user.id)
    db_session.add(conv)
    db_session.flush()

    turn_failed = QaTurn(
        conversation_id=conv.id,
        turn_index=1,
        sanitized_question="讲座几点开始？",
        verification_status="failed",
        repair_count=0,
    )
    turn_cancelled = QaTurn(
        conversation_id=conv.id,
        turn_index=2,
        sanitized_question="图书馆开放吗？",
        verification_status="cancelled",
        repair_count=1,
    )
    db_session.add_all([turn_failed, turn_cancelled])
    db_session.commit()

    bad_status_turn = QaTurn(
        conversation_id=conv.id,
        turn_index=3,
        sanitized_question="非法状态测试",
        verification_status="unknown_state",
        repair_count=0,
    )
    db_session.add(bad_status_turn)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    bad_repair_turn = QaTurn(
        conversation_id=conv.id,
        turn_index=4,
        sanitized_question="超次补正测试",
        verification_status="completed",
        repair_count=2,
    )
    db_session.add(bad_repair_turn)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_refused_answer_requires_help_entry_url_and_source_published_at_nullable(
    db_session: Session,
) -> None:
    entry = KnowledgeEntry(
        source_url=f"https://example.edu/notice/{uuid.uuid4()}",
        scene="lecture",
        visibility="public",
        publish_status="first_pending",
        pending_fields=[],
    )
    db_session.add(entry)
    db_session.flush()
    version = EntryVersion(
        entry_id=entry.id,
        version_no=1,
        content_fingerprint="a" * 64,
        title="无发布时间标注的讲座公告",
        source_published_at=None,
        review_status="pending",
        index_status="pending",
        structured_fields={"time": "周五 14:00"},
    )
    db_session.add(version)
    db_session.commit()
    assert version.source_published_at is None

    user = User(campus_uid_hash="hash-refusal-test", display_name="拒答测试")
    db_session.add(user)
    db_session.flush()
    conv = QaConversation(owner_user_id=user.id)
    db_session.add(conv)
    db_session.flush()
    turn = QaTurn(
        conversation_id=conv.id,
        turn_index=1,
        sanitized_question="未收录的问题",
        verification_status="completed",
        repair_count=0,
    )
    db_session.add(turn)
    db_session.flush()

    bad_refusal = QaAnswer(
        turn_id=turn.id,
        result_type="refused",
        confirmed_facts=[],
        unconfirmed_items=["question"],
        pending_notices=[],
        help_entry_url=None,
    )
    db_session.add(bad_refusal)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
