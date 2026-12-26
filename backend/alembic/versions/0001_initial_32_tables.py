"""Initial 32 normalized tables, pgvector extension, and indexes.

Revision ID: 0001_initial_32_tables
Revises:
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_32_tables"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _is_postgres() -> bool:
    return op.get_context().dialect.name == "postgresql"


def _json_type() -> sa.types.TypeEngine[object]:
    if _is_postgres():
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def _tsv_type() -> sa.types.TypeEngine[object]:
    if _is_postgres():
        return postgresql.TSVECTOR()
    return sa.Text()


def _vector_type() -> sa.types.TypeEngine[object]:
    if _is_postgres():
        return Vector(1536)
    return sa.JSON()


def upgrade() -> None:
    is_pg = _is_postgres()
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # 01 Account & Access Control (DES-01)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("campus_uid_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("display_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "roles",
        sa.Column("code", sa.String(32), primary_key=True, nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("permissions_json", _json_type(), nullable=False),
        sa.CheckConstraint(
            "code IN ('visitor', 'user', 'organizer', 'kb_admin', 'sys_admin')",
            name="ck_roles_fixed_code",
        ),
    )

    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("role_code", sa.String(32), sa.ForeignKey("roles.code"), primary_key=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "app_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redirect_path", sa.Text(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("target_type", sa.String(32), nullable=False),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("summary_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 02 Knowledge Ingest & Publish (DES-02 / DES-03)
    op.create_table(
        "crawl_sources",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("list_url", sa.Text(), nullable=False, unique=True),
        sa.Column("interval_minutes", sa.Integer(), nullable=False),
        sa.Column("request_delay_ms", sa.Integer(), nullable=False),
        sa.Column("last_succeeded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("request_delay_ms >= 1000", name="ck_crawl_sources_delay_ms"),
    )

    op.create_table(
        "crawl_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("crawl_sources.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failure_reason", sa.Text(), nullable=True),
    )

    op.create_table(
        "knowledge_entries",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False, unique=True),
        sa.Column("scene", sa.String(32), nullable=False),
        sa.Column("visibility", sa.String(16), nullable=False, server_default="public"),
        sa.Column("publish_status", sa.String(24), nullable=False, server_default="first_pending"),
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        sa.Column("pending_fields", _json_type(), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "publish_status IN ('first_pending', 'published', 'expired', 'withdrawn')",
            name="ck_knowledge_entries_publish_status",
        ),
        sa.CheckConstraint(
            "visibility IN ('public', 'campus_only', 'internal')",
            name="ck_knowledge_entries_visibility",
        ),
    )

    op.create_table(
        "entry_versions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("entry_id", sa.Uuid(), sa.ForeignKey("knowledge_entries.id"), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("content_fingerprint", sa.CHAR(64), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("publisher_unit", sa.String(128), nullable=True),
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("index_status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("structured_fields", _json_type(), nullable=False),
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

    if is_pg:
        op.create_foreign_key(
            "fk_knowledge_entries_current_version",
            "knowledge_entries",
            "entry_versions",
            ["current_version_id", "id"],
            ["id", "entry_id"],
        )

    op.create_table(
        "crawl_run_versions",
        sa.Column("crawl_run_id", sa.Uuid(), sa.ForeignKey("crawl_runs.id"), primary_key=True),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("entry_versions.id"), primary_key=True),
        sa.Column("outcome", sa.String(16), nullable=False),
    )

    op.create_table(
        "import_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("operator_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("entry_versions.id"), nullable=True),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("content_hash", sa.CHAR(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
    )

    op.create_table(
        "source_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("entry_versions.id"), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(64), nullable=False),
        sa.Column("storage_uri", sa.Text(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "poster_extractions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("entry_versions.id"), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), sa.ForeignKey("source_snapshots.id"), nullable=False),
        sa.Column("extracted_fields", _json_type(), nullable=False),
        sa.Column("field_confidences", _json_type(), nullable=False),
        sa.Column("confirmed_fields", _json_type(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("entry_versions.id"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("locator", sa.String(128), nullable=True),
        sa.Column("table_payload", _json_type(), nullable=True),
        sa.Column("search_tsv", _tsv_type(), nullable=True),
        sa.Column("embedding", _vector_type(), nullable=True),
    )

    op.create_table(
        "review_records",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("entry_versions.id"), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 03 Q&A Orchestration & Support (DES-05 / DES-06)
    op.create_table(
        "qa_conversations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("scene_filter", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "qa_turns",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("qa_conversations.id"), nullable=False
        ),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("sanitized_question", sa.Text(), nullable=False),
        sa.Column("rewritten_query", sa.Text(), nullable=True),
        sa.Column(
            "verification_status", sa.String(24), nullable=False, server_default="processing"
        ),
        sa.Column("repair_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("llm_called_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("llm_responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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

    op.create_table(
        "qa_answers",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("turn_id", sa.Uuid(), sa.ForeignKey("qa_turns.id"), unique=True, nullable=False),
        sa.Column("result_type", sa.String(32), nullable=False),
        sa.Column("confirmed_facts", _json_type(), nullable=False),
        sa.Column("unconfirmed_items", _json_type(), nullable=False),
        sa.Column("pending_notices", _json_type(), nullable=False),
        sa.Column("help_entry_url", sa.Text(), nullable=True),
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

    op.create_table(
        "answer_citations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("answer_id", sa.Uuid(), sa.ForeignKey("qa_answers.id"), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), sa.ForeignKey("document_chunks.id"), nullable=False),
        sa.Column("fact_key", sa.String(64), nullable=False),
        sa.Column("excerpt", sa.String(200), nullable=False),
        sa.Column("source_locator", sa.String(128), nullable=False),
        sa.CheckConstraint("length(excerpt) <= 200", name="ck_answer_citations_excerpt_len"),
    )

    op.create_table(
        "answer_feedbacks",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("answer_id", sa.Uuid(), sa.ForeignKey("qa_answers.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("helpful", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("answer_id", "user_id", name="uq_answer_feedbacks_answer_user"),
    )

    op.create_table(
        "correction_reports",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("answer_id", sa.Uuid(), sa.ForeignKey("qa_answers.id"), nullable=False),
        sa.Column("reporter_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("report_type", sa.String(32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("handler_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "length(trim(description)) > 0",
            name="ck_correction_reports_non_empty_description",
        ),
    )

    op.create_table(
        "correction_report_entries",
        sa.Column(
            "correction_id", sa.Uuid(), sa.ForeignKey("correction_reports.id"), primary_key=True
        ),
        sa.Column("entry_id", sa.Uuid(), sa.ForeignKey("knowledge_entries.id"), primary_key=True),
    )

    op.create_table(
        "consultation_tickets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("turn_id", sa.Uuid(), sa.ForeignKey("qa_turns.id"), nullable=False),
        sa.Column("submitter_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column("related_entry_ids", _json_type(), nullable=True),
        sa.Column("handler_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reply_text", sa.Text(), nullable=True),
    )

    # 04 Campus Events & Venues (DES-07)
    op.create_table(
        "venues",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("campus", sa.String(32), nullable=False),
        sa.Column("address", sa.String(255), nullable=False),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=True),
    )

    op.create_table(
        "campus_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organizer_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("venue_id", sa.Uuid(), sa.ForeignKey("venues.id"), nullable=True),
        sa.Column(
            "knowledge_entry_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_entries.id"),
            unique=True,
            nullable=False,
        ),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("location_text", sa.String(255), nullable=False),
        sa.Column("registration_url", sa.Text(), nullable=True),
        sa.CheckConstraint("valid_until >= starts_at", name="ck_campus_events_valid_until"),
    )

    op.create_table(
        "event_subscriptions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("campus_events.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "event_id", name="uq_event_subscriptions_user_event"),
    )

    op.create_table(
        "subscription_notifications",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "subscription_id", sa.Uuid(), sa.ForeignKey("event_subscriptions.id"), nullable=False
        ),
        sa.Column("trigger_reason", sa.String(16), nullable=False),
        sa.Column("delivery_status", sa.String(16), nullable=False),
        sa.Column("retry_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "retry_count >= 0 AND retry_count <= 3",
            name="ck_subscription_notifications_retry_count",
        ),
    )

    # 05 Operations, Metrics & Evaluation (DES-08)
    op.create_table(
        "daily_quality_metrics",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("period_type", sa.String(16), nullable=False),
        sa.Column("period_date", sa.Date(), nullable=False),
        sa.Column("scene", sa.String(32), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refusal_rate", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("citation_coverage", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("helpful_rate", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("top_unanswered", _json_type(), nullable=False),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "period_type", "period_date", "scene", name="uq_daily_quality_metrics_key"
        ),
    )

    op.create_table(
        "eval_cases",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("dataset_version", sa.String(32), nullable=False),
        sa.Column("case_key", sa.String(64), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected_facts", _json_type(), nullable=False),
        sa.Column("expected_unconfirmed", _json_type(), nullable=False),
        sa.Column("expect_refusal", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("dataset_version", "case_key", name="uq_eval_cases_version_key"),
    )

    op.create_table(
        "eval_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("dataset_version", sa.String(32), nullable=False),
        sa.Column("triggered_by_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("hit_rate", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("citation_accuracy", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("refusal_accuracy", sa.Numeric(5, 4), nullable=False, server_default="0"),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "eval_run_results",
        sa.Column("eval_run_id", sa.Uuid(), sa.ForeignKey("eval_runs.id"), primary_key=True),
        sa.Column("eval_case_id", sa.Uuid(), sa.ForeignKey("eval_cases.id"), primary_key=True),
        sa.Column("turn_id", sa.Uuid(), sa.ForeignKey("qa_turns.id"), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("detail_json", _json_type(), nullable=False),
    )

    op.create_table(
        "moderation_tickets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("turn_id", sa.Uuid(), sa.ForeignKey("qa_turns.id"), nullable=False),
        sa.Column("block_reason", sa.String(64), nullable=False),
        sa.Column("restricted_content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("handler_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("handled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
    )

    # Performance & hybrid retrieval indexes
    op.create_index("idx_chunks_version_id", "document_chunks", ["version_id"])
    if is_pg:
        op.execute(
            "CREATE INDEX idx_entries_active_public ON knowledge_entries (scene, valid_until) "
            "WHERE publish_status = 'published' AND current_version_id IS NOT NULL"
        )
        op.execute("CREATE INDEX idx_chunks_search_tsv ON document_chunks USING gin (search_tsv)")
        op.execute(
            "CREATE INDEX idx_chunks_embedding_hnsw ON document_chunks "
            "USING hnsw (embedding vector_cosine_ops)"
        )
        op.execute(
            "CREATE INDEX idx_conv_owner_active "
            "ON qa_conversations (owner_user_id, created_at DESC) "
            "WHERE deleted_at IS NULL"
        )


def downgrade() -> None:
    is_pg = _is_postgres()
    if is_pg:
        op.execute("DROP INDEX IF EXISTS idx_conv_owner_active")
        op.execute("DROP INDEX IF EXISTS idx_chunks_embedding_hnsw")
        op.execute("DROP INDEX IF EXISTS idx_chunks_search_tsv")
        op.execute("DROP INDEX IF EXISTS idx_entries_active_public")
    op.drop_index("idx_chunks_version_id", table_name="document_chunks")

    if is_pg:
        op.drop_constraint(
            "fk_knowledge_entries_current_version",
            "knowledge_entries",
            type_="foreignkey",
        )

    for table_name in (
        "moderation_tickets",
        "eval_run_results",
        "eval_runs",
        "eval_cases",
        "daily_quality_metrics",
        "subscription_notifications",
        "event_subscriptions",
        "campus_events",
        "venues",
        "consultation_tickets",
        "correction_report_entries",
        "correction_reports",
        "answer_feedbacks",
        "answer_citations",
        "qa_answers",
        "qa_turns",
        "qa_conversations",
        "review_records",
        "document_chunks",
        "poster_extractions",
        "source_snapshots",
        "import_tasks",
        "crawl_run_versions",
        "entry_versions",
        "knowledge_entries",
        "crawl_runs",
        "crawl_sources",
        "audit_logs",
        "app_sessions",
        "user_roles",
        "roles",
        "users",
    ):
        op.drop_table(table_name)
