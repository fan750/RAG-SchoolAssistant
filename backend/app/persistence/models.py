"""SQLAlchemy 2.0 ORM definitions for all 32 normalized tables from DatabaseER.puml."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.persistence.types import EmbeddingVector, JsonbType, TsVectorType

FIXED_ROLE_CODES: tuple[str, ...] = (
    "visitor",
    "user",
    "organizer",
    "kb_admin",
    "sys_admin",
)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# 01 Account & Access Control (DES-01): 5 tables
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    campus_uid_hash: Mapped[str] = mapped_column(sa.String(128), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False, default="active")
    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (
        sa.CheckConstraint(
            "code IN ('visitor', 'user', 'organizer', 'kb_admin', 'sys_admin')",
            name="ck_roles_fixed_code",
        ),
    )

    code: Mapped[str] = mapped_column(sa.String(32), primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    permissions_json: Mapped[dict[str, Any]] = mapped_column(
        JsonbType, nullable=False, default=dict
    )


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, sa.ForeignKey("users.id"), primary_key=True)
    role_code: Mapped[str] = mapped_column(
        sa.String(32), sa.ForeignKey("roles.code"), primary_key=True
    )
    assigned_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class AppSession(Base):
    __tablename__ = "app_sessions"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, sa.ForeignKey("users.id"), nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    redirect_path: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    target_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    target_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    action: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JsonbType, nullable=False, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


# ---------------------------------------------------------------------------
# 02 Knowledge Ingest & Publish (DES-02 / DES-03): 10 tables
# ---------------------------------------------------------------------------


class CrawlSource(Base):
    __tablename__ = "crawl_sources"
    __table_args__ = (
        sa.CheckConstraint("request_delay_ms >= 1000", name="ck_crawl_sources_delay_ms"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    list_url: Mapped[str] = mapped_column(sa.Text, unique=True, nullable=False)
    interval_minutes: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=60)
    request_delay_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=1000)
    last_succeeded_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    consecutive_failures: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)


class CrawlRun(Base):
    __tablename__ = "crawl_runs"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("crawl_sources.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    started_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )
    finished_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    retry_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    failure_reason: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


class KnowledgeEntry(Base):
    __tablename__ = "knowledge_entries"
    __table_args__ = (
        sa.CheckConstraint(
            "publish_status IN ('first_pending', 'published', 'expired', 'withdrawn')",
            name="ck_knowledge_entries_publish_status",
        ),
        sa.CheckConstraint(
            "visibility IN ('public', 'campus_only', 'internal')",
            name="ck_knowledge_entries_visibility",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    source_url: Mapped[str] = mapped_column(sa.Text, unique=True, nullable=False)
    scene: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    visibility: Mapped[str] = mapped_column(sa.String(16), nullable=False, default="public")
    publish_status: Mapped[str] = mapped_column(
        sa.String(24), nullable=False, default="first_pending"
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid,
        sa.ForeignKey(
            "entry_versions.id",
            name="fk_knowledge_entries_current_version_id",
            use_alter=True,
        ),
        nullable=True,
    )
    pending_fields: Mapped[list[str]] = mapped_column(JsonbType, nullable=False, default=list)
    valid_until: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class EntryVersion(Base):
    __tablename__ = "entry_versions"
    __table_args__ = (
        sa.UniqueConstraint("entry_id", "version_no", name="uq_entry_versions_entry_version_no"),
        sa.UniqueConstraint(
            "entry_id", "content_fingerprint", name="uq_entry_versions_entry_fingerprint"
        ),
        sa.UniqueConstraint("id", "entry_id", name="uq_entry_versions_id_entry_id"),
        sa.CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="ck_entry_versions_review_status",
        ),
        sa.CheckConstraint(
            "index_status IN ('pending', 'indexed', 'failed')",
            name="ck_entry_versions_index_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("knowledge_entries.id"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    content_fingerprint: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    title: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    publisher_unit: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    source_published_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    review_status: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="pending")
    index_status: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="pending")
    structured_fields: Mapped[dict[str, Any]] = mapped_column(
        JsonbType, nullable=False, default=dict
    )


class CrawlRunVersion(Base):
    __tablename__ = "crawl_run_versions"

    crawl_run_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("crawl_runs.id"), primary_key=True
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("entry_versions.id"), primary_key=True
    )
    outcome: Mapped[str] = mapped_column(sa.String(16), nullable=False)


class ImportTask(Base):
    __tablename__ = "import_tasks"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    operator_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("entry_versions.id"), nullable=True
    )
    file_name: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.CHAR(64), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


class SourceSnapshot(Base):
    __tablename__ = "source_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("entry_versions.id"), nullable=False
    )
    source_url: Mapped[str] = mapped_column(sa.Text, nullable=False)
    media_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    storage_uri: Mapped[str] = mapped_column(sa.Text, nullable=False)
    captured_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class PosterExtraction(Base):
    __tablename__ = "poster_extractions"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("entry_versions.id"), nullable=False
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("source_snapshots.id"), nullable=False
    )
    extracted_fields: Mapped[dict[str, Any]] = mapped_column(
        JsonbType, nullable=False, default=dict
    )
    field_confidences: Mapped[dict[str, Any]] = mapped_column(
        JsonbType, nullable=False, default=dict
    )
    confirmed_fields: Mapped[dict[str, Any] | None] = mapped_column(JsonbType, nullable=True)
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("entry_versions.id"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    chunk_text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    locator: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    table_payload: Mapped[dict[str, Any] | None] = mapped_column(JsonbType, nullable=True)
    search_tsv: Mapped[str | None] = mapped_column(TsVectorType, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(1536), nullable=True)


class ReviewRecord(Base):
    __tablename__ = "review_records"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("entry_versions.id"), nullable=False
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    decision: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    comment: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    reviewed_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


# ---------------------------------------------------------------------------
# 03 Q&A Orchestration & Support (DES-05 / DES-06): 8 tables
# ---------------------------------------------------------------------------


class QaConversation(Base):
    __tablename__ = "qa_conversations"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    scene_filter: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )
    deleted_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class QaTurn(Base):
    __tablename__ = "qa_turns"
    __table_args__ = (
        sa.UniqueConstraint("conversation_id", "turn_index", name="uq_qa_turns_conv_index"),
        sa.CheckConstraint(
            "verification_status IN "
            "('processing', 'completed', 'pending_moderation', 'failed', 'cancelled')",
            name="ck_qa_turns_verification_status",
        ),
        sa.CheckConstraint(
            "repair_count >= 0 AND repair_count <= 1",
            name="ck_qa_turns_repair_count",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_conversations.id"), nullable=False
    )
    turn_index: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    sanitized_question: Mapped[str] = mapped_column(sa.Text, nullable=False)
    rewritten_query: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        sa.String(24), nullable=False, default="processing"
    )
    repair_count: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, default=0)
    received_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )
    llm_called_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    llm_responded_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class QaAnswer(Base):
    __tablename__ = "qa_answers"
    __table_args__ = (
        sa.CheckConstraint(
            "result_type IN "
            "('complete', 'partial_missing', 'partial_pending_change', 'pending_only', 'refused')",
            name="ck_qa_answers_result_type",
        ),
        sa.CheckConstraint(
            "result_type <> 'refused' OR "
            "(help_entry_url IS NOT NULL AND length(help_entry_url) > 0)",
            name="ck_qa_answers_refusal_has_help",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    turn_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_turns.id"), unique=True, nullable=False
    )
    result_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    confirmed_facts: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonbType, nullable=False, default=list
    )
    unconfirmed_items: Mapped[list[str]] = mapped_column(JsonbType, nullable=False, default=list)
    pending_notices: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonbType, nullable=False, default=list
    )
    help_entry_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


class AnswerCitation(Base):
    __tablename__ = "answer_citations"
    __table_args__ = (
        sa.CheckConstraint("length(excerpt) <= 200", name="ck_answer_citations_excerpt_len"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    answer_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_answers.id"), nullable=False
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("document_chunks.id"), nullable=False
    )
    fact_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    excerpt: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    source_locator: Mapped[str] = mapped_column(sa.String(128), nullable=False)


class AnswerFeedback(Base):
    __tablename__ = "answer_feedbacks"
    __table_args__ = (
        sa.UniqueConstraint("answer_id", "user_id", name="uq_answer_feedbacks_answer_user"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    answer_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_answers.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, sa.ForeignKey("users.id"), nullable=False)
    helpful: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class CorrectionReport(Base):
    __tablename__ = "correction_reports"
    __table_args__ = (
        sa.CheckConstraint(
            "length(trim(description)) > 0",
            name="ck_correction_reports_non_empty_description",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    answer_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_answers.id"), nullable=False
    )
    reporter_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    report_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    description: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="pending")
    handler_user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=True
    )
    resolution: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


class CorrectionReportEntry(Base):
    __tablename__ = "correction_report_entries"

    correction_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("correction_reports.id"), primary_key=True
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("knowledge_entries.id"), primary_key=True
    )


class ConsultationTicket(Base):
    __tablename__ = "consultation_tickets"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    turn_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_turns.id"), nullable=False
    )
    submitter_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="open")
    related_entry_ids: Mapped[list[str] | None] = mapped_column(JsonbType, nullable=True)
    handler_user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=True
    )
    reply_text: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


# ---------------------------------------------------------------------------
# 04 Campus Events & Venues (DES-07): 4 tables
# ---------------------------------------------------------------------------


class Venue(Base):
    __tablename__ = "venues"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    campus: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    address: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    latitude: Mapped[Decimal | None] = mapped_column(sa.Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(sa.Numeric(9, 6), nullable=True)


class CampusEvent(Base):
    __tablename__ = "campus_events"
    __table_args__ = (
        sa.CheckConstraint("valid_until >= starts_at", name="ck_campus_events_valid_until"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    organizer_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("venues.id"), nullable=True
    )
    knowledge_entry_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("knowledge_entries.id"), unique=True, nullable=False
    )
    title: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    event_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    starts_at: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    valid_until: Mapped[dt.datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    location_text: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    registration_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


class EventSubscription(Base):
    __tablename__ = "event_subscriptions"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "event_id", name="uq_event_subscriptions_user_event"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, sa.ForeignKey("users.id"), nullable=False)
    event_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("campus_events.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False, default="active")
    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class SubscriptionNotification(Base):
    __tablename__ = "subscription_notifications"
    __table_args__ = (
        sa.CheckConstraint(
            "retry_count >= 0 AND retry_count <= 3",
            name="ck_subscription_notifications_retry_count",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("event_subscriptions.id"), nullable=False
    )
    trigger_reason: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    delivery_status: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    retry_count: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, default=0)
    sent_at: Mapped[dt.datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# 05 Operations, Metrics & Evaluation (DES-08): 5 tables
# ---------------------------------------------------------------------------


class DailyQualityMetric(Base):
    __tablename__ = "daily_quality_metrics"
    __table_args__ = (
        sa.UniqueConstraint(
            "period_type", "period_date", "scene", name="uq_daily_quality_metrics_key"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    period_type: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    period_date: Mapped[dt.date] = mapped_column(sa.Date, nullable=False)
    scene: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    question_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    refusal_rate: Mapped[Decimal] = mapped_column(sa.Numeric(5, 4), nullable=False, default=0)
    citation_coverage: Mapped[Decimal] = mapped_column(sa.Numeric(5, 4), nullable=False, default=0)
    helpful_rate: Mapped[Decimal] = mapped_column(sa.Numeric(5, 4), nullable=False, default=0)
    top_unanswered: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonbType, nullable=False, default=list
    )
    refreshed_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class EvalCase(Base):
    __tablename__ = "eval_cases"
    __table_args__ = (
        sa.UniqueConstraint("dataset_version", "case_key", name="uq_eval_cases_version_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    dataset_version: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    case_key: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    question: Mapped[str] = mapped_column(sa.Text, nullable=False)
    expected_facts: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonbType, nullable=False, default=list
    )
    expected_unconfirmed: Mapped[list[str]] = mapped_column(JsonbType, nullable=False, default=list)
    expect_refusal: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, default=False)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    dataset_version: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    triggered_by_user_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=False
    )
    hit_rate: Mapped[Decimal] = mapped_column(sa.Numeric(5, 4), nullable=False, default=0)
    citation_accuracy: Mapped[Decimal] = mapped_column(sa.Numeric(5, 4), nullable=False, default=0)
    refusal_accuracy: Mapped[Decimal] = mapped_column(sa.Numeric(5, 4), nullable=False, default=0)
    executed_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )


class EvalRunResult(Base):
    __tablename__ = "eval_run_results"

    eval_run_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("eval_runs.id"), primary_key=True
    )
    eval_case_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("eval_cases.id"), primary_key=True
    )
    turn_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_turns.id"), nullable=True
    )
    passed: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
    detail_json: Mapped[dict[str, Any]] = mapped_column(JsonbType, nullable=False, default=dict)


class ModerationTicket(Base):
    __tablename__ = "moderation_tickets"

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)
    turn_id: Mapped[uuid.UUID] = mapped_column(
        sa.Uuid, sa.ForeignKey("qa_turns.id"), nullable=False
    )
    block_reason: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    restricted_content: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str] = mapped_column(sa.String(24), nullable=False, default="pending")
    handler_user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.Uuid, sa.ForeignKey("users.id"), nullable=True
    )
    handled_at: Mapped[dt.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    resolution: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
