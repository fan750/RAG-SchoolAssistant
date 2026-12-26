"""DES-03 review workflow, indexing retry, and atomic publication switching (#74 §3)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.external_gateways.interfaces import ModelGateway
from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.ingest.service import (
    compute_changed_structured_fields,
    compute_low_confidence_fields,
    extract_public_structured_fields,
)
from app.modules.knowledge.publish.chunker import ChunkBuilder, IndexingError
from app.modules.knowledge.publish.ram_index import invalidate_ram_hybrid_index
from app.modules.knowledge.publish.schemas import (
    ChunkPreviewItem,
    EntryVersionDetail,
    VersionDiffSummary,
    VersionReviewRequest,
    WithdrawEntryResponse,
)
from app.persistence.models import (
    AuditLog,
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    PosterExtraction,
    ReviewRecord,
    SourceSnapshot,
    utcnow,
)

_CUSTOM_MODEL_GATEWAY: ModelGateway | None = None


def get_model_gateway() -> ModelGateway:
    if _CUSTOM_MODEL_GATEWAY is not None:
        return _CUSTOM_MODEL_GATEWAY
    return MockModelGateway(dim=get_settings().embedding_dim)


def set_model_gateway(gateway: ModelGateway | None) -> None:
    global _CUSTOM_MODEL_GATEWAY
    _CUSTOM_MODEL_GATEWAY = gateway


def _build_chunk_builder() -> ChunkBuilder:
    return ChunkBuilder(embedding_dim=get_settings().embedding_dim)


def _merge_structured_fields(
    existing: dict[str, Any] | None,
    confirmed: dict[str, Any] | None,
) -> dict[str, Any]:
    merged = dict(existing or {})
    if confirmed:
        for key, value in confirmed.items():
            if not key.startswith("_"):
                merged[key] = value
    return merged


def _load_entry_and_version(
    db: Session,
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
) -> tuple[KnowledgeEntry, EntryVersion]:
    entry = db.get(KnowledgeEntry, entry_id)
    version = db.get(EntryVersion, version_id)
    if entry is None or version is None or version.entry_id != entry.id:
        raise AppError(404, "VERSION_NOT_FOUND", "知识条目或指定版本不存在")
    return entry, version


def _build_version_detail(
    db: Session,
    entry: KnowledgeEntry,
    version: EntryVersion,
) -> EntryVersionDetail:
    snapshots = db.scalars(
        select(SourceSnapshot)
        .where(SourceSnapshot.version_id == version.id)
        .order_by(SourceSnapshot.captured_at.asc())
    ).all()
    snapshot_uris = [snap.storage_uri for snap in snapshots]

    poster = db.scalar(select(PosterExtraction).where(PosterExtraction.version_id == version.id))
    low_confidence = (
        compute_low_confidence_fields(poster.field_confidences, poster.confirmed_fields)
        if poster is not None
        else []
    )

    persisted_chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.version_id == version.id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    builder = _build_chunk_builder()
    if persisted_chunks:
        chunk_previews = [
            ChunkPreviewItem(
                chunk_index=c.chunk_index,
                chunk_text=c.chunk_text,
                locator=c.locator,
                table_payload=c.table_payload,
            )
            for c in persisted_chunks
        ]
    else:
        drafts = builder.preview(version, snapshot_uris=snapshot_uris)
        chunk_previews = [
            ChunkPreviewItem(
                chunk_index=d.chunk_index,
                chunk_text=d.chunk_text,
                locator=d.locator,
                table_payload=d.table_payload,
            )
            for d in drafts
        ]

    public_fields = extract_public_structured_fields(version.structured_fields)
    diff_summary: VersionDiffSummary | None = None
    if entry.current_version_id is None:
        diff_summary = VersionDiffSummary(
            current_version_id=None,
            changed_fields=sorted(public_fields.keys()),
            added_chunks_count=len(chunk_previews),
            removed_chunks_count=0,
        )
    elif entry.current_version_id != version.id:
        current_ver = db.get(EntryVersion, entry.current_version_id)
        if current_ver is not None:
            changed = compute_changed_structured_fields(
                current_ver.structured_fields,
                public_fields,
            )
            if current_ver.title != version.title and "title" not in changed:
                changed = sorted([*changed, "title"])
            current_chunks = db.scalars(
                select(DocumentChunk).where(DocumentChunk.version_id == current_ver.id)
            ).all()
            old_texts = {c.chunk_text for c in current_chunks}
            new_texts = {c.chunk_text for c in chunk_previews}
            diff_summary = VersionDiffSummary(
                current_version_id=current_ver.id,
                changed_fields=changed,
                added_chunks_count=len(new_texts - old_texts),
                removed_chunks_count=len(old_texts - new_texts),
            )

    review_status: Literal["pending", "approved", "rejected"] = (
        version.review_status  # type: ignore[assignment]
        if version.review_status in ("pending", "approved", "rejected")
        else "pending"
    )
    index_status: Literal["pending", "indexed", "failed"] = (
        version.index_status  # type: ignore[assignment]
        if version.index_status in ("pending", "indexed", "failed")
        else "pending"
    )

    return EntryVersionDetail(
        version_id=version.id,
        entry_id=entry.id,
        version_no=version.version_no,
        title=version.title,
        publisher_unit=version.publisher_unit,
        review_status=review_status,
        index_status=index_status,
        source_url=entry.source_url,
        structured_fields=public_fields,
        low_confidence_fields=low_confidence,
        snapshot_uris=snapshot_uris,
        source_published_at=version.source_published_at,
        chunk_previews=chunk_previews,
        diff_summary=diff_summary,
    )


def list_pending_reviews(
    db: Session,
    page: int = 1,
    page_size: int = 20,
) -> list[EntryVersionDetail]:
    stmt = (
        select(KnowledgeEntry, EntryVersion)
        .join(EntryVersion, EntryVersion.entry_id == KnowledgeEntry.id)
        .where(
            or_(
                EntryVersion.review_status == "pending",
                (EntryVersion.review_status != "rejected")
                & (EntryVersion.index_status == "failed"),
            )
        )
        .order_by(EntryVersion.version_no.desc(), EntryVersion.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.execute(stmt).all()
    return [_build_version_detail(db, entry, version) for entry, version in rows]


def get_version_detail(
    db: Session,
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
) -> EntryVersionDetail:
    entry, version = _load_entry_and_version(db, entry_id, version_id)
    return _build_version_detail(db, entry, version)


def _has_matching_staged_chunks(
    db: Session,
    version: EntryVersion,
    builder: ChunkBuilder,
    confirmed_fields: dict[str, Any] | None,
    snapshot_uris: list[str],
) -> bool:
    if version.index_status != "indexed":
        return False
    staged = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.version_id == version.id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    if not staged:
        return False

    expected = builder.preview(
        version,
        confirmed_fields=confirmed_fields,
        snapshot_uris=snapshot_uris,
    )
    if len(staged) != len(expected):
        return False

    for chunk, draft in zip(staged, expected, strict=True):
        if (
            chunk.chunk_index != draft.chunk_index
            or chunk.chunk_text != draft.chunk_text
            or chunk.locator != draft.locator
            or chunk.table_payload != draft.table_payload
            or chunk.embedding is None
            or len(chunk.embedding) != builder.embedding_dim
        ):
            return False
    return True


def _assert_version_reviewable(
    db: Session,
    entry: KnowledgeEntry,
    version: EntryVersion,
) -> None:
    if entry.publish_status in ("withdrawn", "expired"):
        raise AppError(409, "ENTRY_NOT_REVIEWABLE", "知识条目已下架或已过期，不可审核发布")
    if version.review_status != "pending":
        raise AppError(409, "VERSION_ALREADY_DECIDED", "该版本已审结，不可重复审核")

    newer_exists = db.scalar(
        select(EntryVersion.id).where(
            EntryVersion.entry_id == entry.id,
            EntryVersion.version_no > version.version_no,
            EntryVersion.review_status != "rejected",
        )
    )
    if newer_exists is not None:
        raise AppError(409, "VERSION_SUPERSEDED", "存在更新的待审或生效版本，请重新比较最新版本")


def review_version(
    db: Session,
    actor_user_id: uuid.UUID,
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: VersionReviewRequest,
    gateway: ModelGateway | None = None,
) -> EntryVersionDetail:
    entry, version = _load_entry_and_version(db, entry_id, version_id)
    _assert_version_reviewable(db, entry, version)

    if payload.decision == "reject":
        version.review_status = "rejected"
        db.add(
            ReviewRecord(
                version_id=version.id,
                reviewer_user_id=actor_user_id,
                decision="reject",
                comment=payload.comment,
                reviewed_at=utcnow(),
            )
        )
        # Per #74 §7.1: rejecting v2 MUST NOT restore old location A (pending_fields stays intact).
        db.commit()
        invalidate_ram_hybrid_index(db.get_bind())
        return _build_version_detail(db, entry, version)

    # Approve path: verify UC-24 low-confidence poster fields are confirmed before indexing
    poster = db.scalar(select(PosterExtraction).where(PosterExtraction.version_id == version.id))
    if poster is not None:
        merged_confirmed: dict[str, Any] = dict(poster.confirmed_fields or {})
        if payload.confirmed_fields:
            merged_confirmed.update(
                {k: v for k, v in payload.confirmed_fields.items() if not k.startswith("_")}
            )
        remaining_low_conf = compute_low_confidence_fields(
            poster.field_confidences,
            merged_confirmed,
        )
        if remaining_low_conf:
            raise AppError(
                422,
                "LOW_CONFIDENCE_FIELDS_UNCONFIRMED",
                "存在未人工确认的低置信海报字段，请补录或确认后再批准发布",
                detail={"low_confidence_fields": remaining_low_conf},
            )

    snapshots = db.scalars(
        select(SourceSnapshot)
        .where(SourceSnapshot.version_id == version.id)
        .order_by(SourceSnapshot.captured_at.asc())
    ).all()
    snapshot_uris = [snap.storage_uri for snap in snapshots]
    builder = _build_chunk_builder()
    model_gateway = gateway or get_model_gateway()
    updated_structured = _merge_structured_fields(
        version.structured_fields,
        payload.confirmed_fields,
    )

    reuse_staged = _has_matching_staged_chunks(
        db,
        version,
        builder,
        payload.confirmed_fields,
        snapshot_uris,
    )

    if not reuse_staged:
        try:
            embedded_chunks = builder.build_with_embeddings(
                version,
                model_gateway,
                confirmed_fields=payload.confirmed_fields,
                snapshot_uris=snapshot_uris,
            )
        except IndexingError as exc:
            # Record indexing failure cleanly without switching current_version_id or pending_fields
            version.index_status = "failed"
            version.structured_fields = updated_structured
            if poster is not None and payload.confirmed_fields:
                poster_confirmed = dict(poster.confirmed_fields or {})
                poster_confirmed.update(payload.confirmed_fields)
                poster.confirmed_fields = poster_confirmed
            failure_comment = (
                f"{payload.comment} | 索引失败: {exc}" if payload.comment else f"索引失败: {exc}"
            )
            db.add(
                ReviewRecord(
                    version_id=version.id,
                    reviewer_user_id=actor_user_id,
                    decision="index_failed",
                    comment=failure_comment,
                    reviewed_at=utcnow(),
                )
            )
            db.commit()
            invalidate_ram_hybrid_index(db.get_bind())
            return _build_version_detail(db, entry, version)

        # Stage complete chunks only for this unpublished version
        db.execute(delete(DocumentChunk).where(DocumentChunk.version_id == version.id))
        for item in embedded_chunks:
            db.add(
                DocumentChunk(
                    version_id=version.id,
                    chunk_index=item.chunk_index,
                    chunk_text=item.chunk_text,
                    locator=item.locator,
                    table_payload=item.table_payload,
                    search_tsv=item.search_tsv,
                    embedding=item.embedding,
                )
            )
        db.flush()

    # Final atomic switch verification and commit (BR-05)
    _assert_version_reviewable(db, entry, version)
    staged_chunks = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.version_id == version.id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    if not staged_chunks or any(
        not c.chunk_text.strip() or not c.locator or c.embedding is None or len(c.embedding) == 0
        for c in staged_chunks
    ):
        raise AppError(409, "STAGED_CHUNKS_INVALID", "暂存切片校验失败，已中止切版")

    version.structured_fields = updated_structured
    if poster is not None:
        poster_confirmed = dict(poster.confirmed_fields or {})
        if payload.confirmed_fields:
            poster_confirmed.update(payload.confirmed_fields)
        poster.confirmed_fields = poster_confirmed
        poster.status = "confirmed"

    version.review_status = "approved"
    version.index_status = "indexed"
    db.add(
        ReviewRecord(
            version_id=version.id,
            reviewer_user_id=actor_user_id,
            decision="approve",
            comment=payload.comment,
            reviewed_at=utcnow(),
        )
    )
    entry.current_version_id = version.id
    entry.publish_status = "published"
    entry.pending_fields = []
    db.commit()
    invalidate_ram_hybrid_index(db.get_bind())

    return _build_version_detail(db, entry, version)


def retry_version_index(
    db: Session,
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
    gateway: ModelGateway | None = None,
) -> EntryVersionDetail:
    """Rebuild chunks & embeddings to pending/indexed without forging human approval (#74 §7.1)."""
    entry, version = _load_entry_and_version(db, entry_id, version_id)
    if entry.publish_status in ("withdrawn", "expired") or version.review_status == "rejected":
        raise AppError(409, "VERSION_NOT_RETRYABLE", "已下架、已过期或已驳回的版本不可重试索引")

    if version.review_status == "approved" and version.index_status == "indexed":
        return _build_version_detail(db, entry, version)

    snapshots = db.scalars(
        select(SourceSnapshot)
        .where(SourceSnapshot.version_id == version.id)
        .order_by(SourceSnapshot.captured_at.asc())
    ).all()
    snapshot_uris = [snap.storage_uri for snap in snapshots]
    builder = _build_chunk_builder()
    model_gateway = gateway or get_model_gateway()

    try:
        embedded_chunks = builder.build_with_embeddings(
            version,
            model_gateway,
            snapshot_uris=snapshot_uris,
        )
    except IndexingError:
        version.index_status = "failed"
        db.commit()
        invalidate_ram_hybrid_index(db.get_bind())
        return _build_version_detail(db, entry, version)

    db.execute(delete(DocumentChunk).where(DocumentChunk.version_id == version.id))
    for item in embedded_chunks:
        db.add(
            DocumentChunk(
                version_id=version.id,
                chunk_index=item.chunk_index,
                chunk_text=item.chunk_text,
                locator=item.locator,
                table_payload=item.table_payload,
                search_tsv=item.search_tsv,
                embedding=item.embedding,
            )
        )
    version.review_status = "pending"
    version.index_status = "indexed"
    db.commit()
    invalidate_ram_hybrid_index(db.get_bind())
    return _build_version_detail(db, entry, version)


def withdraw_entry(
    db: Session,
    actor_user_id: uuid.UUID,
    entry_id: uuid.UUID,
) -> WithdrawEntryResponse:
    """Mark entry withdrawn while retaining versions and chunks for historical citations (UC-10)."""
    entry = db.get(KnowledgeEntry, entry_id)
    if entry is None:
        raise AppError(404, "ENTRY_NOT_FOUND", "知识条目不存在")

    prev_status = entry.publish_status
    entry.publish_status = "withdrawn"
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            target_type="knowledge_entry",
            target_id=str(entry.id),
            action="withdraw_entry",
            summary_json={"previous_status": prev_status, "new_status": "withdrawn"},
            created_at=utcnow(),
        )
    )
    db.commit()
    invalidate_ram_hybrid_index(db.get_bind())
    return WithdrawEntryResponse(entry_id=entry.id, publish_status="withdrawn")
