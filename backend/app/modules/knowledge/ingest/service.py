"""DES-02 ingestion service: SHA-256 deduplication, same-URL updates (BR-09), and poster OCR."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.external_gateways.interfaces import ObjectStorageGateway
from app.external_gateways.mocks import InMemoryObjectStorageGateway
from app.modules.knowledge.ingest.schemas import (
    CrawlSourceCreate,
    CrawlSourceItem,
    CrawlSourceUpdate,
    CrawlSyncRequest,
    CrawlSyncResponse,
    ImportBatchRequest,
    ImportDocumentItem,
    ImportStatusCode,
    ImportTaskItem,
    IngestNoticeItem,
    SyncItemOutcome,
)
from app.persistence.models import (
    CrawlRun,
    CrawlRunVersion,
    CrawlSource,
    EntryVersion,
    ImportTask,
    KnowledgeEntry,
    PosterExtraction,
    SourceSnapshot,
    utcnow,
)

LOW_CONFIDENCE_THRESHOLD = 0.85

SUPPORTED_MEDIA_TYPES: frozenset[str] = frozenset(
    {
        "text/html",
        "text/markdown",
        "text/plain",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "image/png",
        "image/jpeg",
        "image/webp",
    }
)

_DEFAULT_OBJECT_STORAGE: ObjectStorageGateway = InMemoryObjectStorageGateway()


def get_object_storage() -> ObjectStorageGateway:
    return _DEFAULT_OBJECT_STORAGE


def set_object_storage(gateway: ObjectStorageGateway) -> None:
    global _DEFAULT_OBJECT_STORAGE
    _DEFAULT_OBJECT_STORAGE = gateway


def extract_public_structured_fields(fields: dict[str, Any] | None) -> dict[str, Any]:
    """Return user-visible structured business fields, excluding internal `_` keys."""
    if not fields:
        return {}
    return {k: v for k, v in fields.items() if not k.startswith("_")}


def compute_low_confidence_fields(
    poster_confidences: dict[str, float] | None,
    confirmed_fields: dict[str, Any] | None = None,
) -> list[str]:
    """Identify extracted poster fields below the 0.85 confidence threshold (UC-24)."""
    if not poster_confidences:
        return []
    confirmed_keys = set(confirmed_fields.keys()) if confirmed_fields else set()
    return sorted(
        key
        for key, score in poster_confidences.items()
        if float(score) < LOW_CONFIDENCE_THRESHOLD and key not in confirmed_keys
    )


def compute_content_fingerprint(
    *,
    title: str,
    body_text: str,
    structured_fields: dict[str, Any],
    publisher_unit: str | None,
    source_published_at: dt.datetime | None,
    poster_fields: dict[str, Any] | None,
    poster_confidences: dict[str, float] | None,
) -> str:
    """Compute a deterministic 64-char SHA-256 content fingerprint (BR-02)."""
    canonical = {
        "title": title.strip(),
        "body_text": body_text.strip(),
        "structured_fields": extract_public_structured_fields(structured_fields),
        "publisher_unit": publisher_unit.strip() if publisher_unit else None,
        "source_published_at": source_published_at.isoformat() if source_published_at else None,
        "poster_fields": poster_fields or {},
        "poster_confidences": poster_confidences or {},
    }
    encoded = json.dumps(
        canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_changed_structured_fields(
    current_fields: dict[str, Any] | None,
    candidate_fields: dict[str, Any] | None,
) -> list[str]:
    """Compute sorted business structured field names that changed between versions (BR-09)."""
    old_map = extract_public_structured_fields(current_fields)
    new_map = extract_public_structured_fields(candidate_fields)
    changed: list[str] = []
    for key in sorted(set(old_map.keys()) | set(new_map.keys())):
        if old_map.get(key) != new_map.get(key):
            changed.append(key)
    return changed


@dataclass(frozen=True, slots=True)
class IngestedVersionResult:
    entry: KnowledgeEntry
    version: EntryVersion
    outcome: Literal["created", "updated", "duplicate"]
    low_confidence_fields: list[str]


def ingest_notice_item(
    db: Session,
    item: IngestNoticeItem,
    storage: ObjectStorageGateway | None = None,
) -> IngestedVersionResult:
    """Upsert a KnowledgeEntry by source_url and create or reuse an EntryVersion via SHA-256."""
    obj_store = storage or get_object_storage()
    public_structured = extract_public_structured_fields(item.structured_fields)
    if item.poster_fields:
        for key, value in item.poster_fields.items():
            if not key.startswith("_") and key not in public_structured:
                public_structured[key] = value

    fingerprint = compute_content_fingerprint(
        title=item.title,
        body_text=item.body_text,
        structured_fields=public_structured,
        publisher_unit=item.publisher_unit,
        source_published_at=item.source_published_at,
        poster_fields=item.poster_fields,
        poster_confidences=item.poster_confidences,
    )

    entry = db.scalar(select(KnowledgeEntry).where(KnowledgeEntry.source_url == item.source_url))
    is_new_entry = entry is None
    if entry is None:
        entry = KnowledgeEntry(
            source_url=item.source_url,
            scene=item.scene,
            visibility=item.visibility,
            publish_status="first_pending",
            current_version_id=None,
            pending_fields=[],
            valid_until=item.valid_until,
        )
        db.add(entry)
        db.flush()

    existing_version = db.scalar(
        select(EntryVersion).where(
            EntryVersion.entry_id == entry.id,
            EntryVersion.content_fingerprint == fingerprint,
        )
    )
    if existing_version is not None:
        poster = db.scalar(
            select(PosterExtraction).where(PosterExtraction.version_id == existing_version.id)
        )
        low_conf = (
            compute_low_confidence_fields(poster.field_confidences, poster.confirmed_fields)
            if poster is not None
            else []
        )
        return IngestedVersionResult(
            entry=entry,
            version=existing_version,
            outcome="duplicate",
            low_confidence_fields=low_conf,
        )

    max_version_no = db.scalar(
        select(func.coalesce(func.max(EntryVersion.version_no), 0)).where(
            EntryVersion.entry_id == entry.id
        )
    )
    next_version_no = int(max_version_no or 0) + 1

    stored_structured: dict[str, Any] = dict(public_structured)
    stored_structured["_raw_text"] = item.body_text
    stored_structured["_media_type"] = item.media_type

    version = EntryVersion(
        entry_id=entry.id,
        version_no=next_version_no,
        content_fingerprint=fingerprint,
        title=item.title,
        publisher_unit=item.publisher_unit,
        source_published_at=item.source_published_at,
        review_status="pending",
        index_status="pending",
        structured_fields=stored_structured,
    )
    db.add(version)
    db.flush()

    snapshot_key = f"snapshots/{entry.id}/v{next_version_no}/{fingerprint[:16]}.txt"
    storage_uri = obj_store.put_bytes(
        snapshot_key,
        item.body_text.encode("utf-8"),
        item.media_type,
    )
    snapshot = SourceSnapshot(
        version_id=version.id,
        source_url=item.source_url,
        media_type=item.media_type,
        storage_uri=storage_uri,
        captured_at=utcnow(),
    )
    db.add(snapshot)
    db.flush()

    new_low_conf: list[str] = []
    if item.poster_confidences:
        poster_snapshot = snapshot
        if item.poster_image_uri:
            poster_snapshot = SourceSnapshot(
                version_id=version.id,
                source_url=item.source_url,
                media_type="image/png",
                storage_uri=item.poster_image_uri,
                captured_at=utcnow(),
            )
            db.add(poster_snapshot)
            db.flush()
        extracted_poster_fields = (
            dict(item.poster_fields) if item.poster_fields is not None else dict(public_structured)
        )
        new_low_conf = compute_low_confidence_fields(item.poster_confidences)
        extraction = PosterExtraction(
            version_id=version.id,
            snapshot_id=poster_snapshot.id,
            extracted_fields=extracted_poster_fields,
            field_confidences={k: float(v) for k, v in item.poster_confidences.items()},
            confirmed_fields=None,
            status="needs_confirm" if new_low_conf else "extracted",
        )
        db.add(extraction)

    if entry.publish_status == "published" and entry.current_version_id is not None:
        current_version = db.get(EntryVersion, entry.current_version_id)
        if current_version is not None:
            changed = compute_changed_structured_fields(
                current_version.structured_fields,
                public_structured,
            )
            merged_pending = sorted(set(entry.pending_fields or []) | set(changed))
            entry.pending_fields = merged_pending

    outcome: Literal["created", "updated"] = "created" if is_new_entry else "updated"
    return IngestedVersionResult(
        entry=entry,
        version=version,
        outcome=outcome,
        low_confidence_fields=new_low_conf,
    )


def _to_source_item(source: CrawlSource) -> CrawlSourceItem:
    return CrawlSourceItem(
        id=source.id,
        name=source.name,
        list_url=source.list_url,
        interval_minutes=source.interval_minutes,
        request_delay_ms=source.request_delay_ms,
        last_succeeded_at=source.last_succeeded_at,
        consecutive_failures=source.consecutive_failures,
    )


def list_crawl_sources(db: Session) -> list[CrawlSourceItem]:
    rows = db.scalars(select(CrawlSource).order_by(CrawlSource.name.asc())).all()
    return [_to_source_item(row) for row in rows]


def create_crawl_source(db: Session, payload: CrawlSourceCreate) -> CrawlSourceItem:
    existing = db.scalar(select(CrawlSource).where(CrawlSource.list_url == payload.list_url))
    if existing is not None:
        raise AppError(409, "SOURCE_ALREADY_EXISTS", "该抓取来源 URL 已存在")

    source = CrawlSource(
        name=payload.name,
        list_url=payload.list_url,
        interval_minutes=payload.interval_minutes,
        request_delay_ms=payload.request_delay_ms,
        consecutive_failures=0,
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return _to_source_item(source)


def update_crawl_source(
    db: Session,
    source_id: uuid.UUID,
    payload: CrawlSourceUpdate,
) -> CrawlSourceItem:
    source = db.get(CrawlSource, source_id)
    if source is None:
        raise AppError(404, "SOURCE_NOT_FOUND", "抓取来源不存在")

    if payload.list_url is not None and payload.list_url != source.list_url:
        conflict = db.scalar(select(CrawlSource).where(CrawlSource.list_url == payload.list_url))
        if conflict is not None:
            raise AppError(409, "SOURCE_ALREADY_EXISTS", "目标抓取来源 URL 已被占用")
        source.list_url = payload.list_url
    if payload.name is not None:
        source.name = payload.name
    if payload.interval_minutes is not None:
        source.interval_minutes = payload.interval_minutes
    if payload.request_delay_ms is not None:
        source.request_delay_ms = payload.request_delay_ms

    db.commit()
    db.refresh(source)
    return _to_source_item(source)


def sync_crawl_source(
    db: Session,
    source_id: uuid.UUID,
    payload: CrawlSyncRequest | None,
    storage: ObjectStorageGateway | None = None,
) -> CrawlSyncResponse:
    source = db.get(CrawlSource, source_id)
    if source is None:
        raise AppError(404, "SOURCE_NOT_FOUND", "抓取来源不存在")

    run = CrawlRun(
        source_id=source.id,
        status="processing",
        started_at=utcnow(),
        retry_count=0,
    )
    db.add(run)
    db.flush()

    sync_items = payload.items if payload is not None else []
    outcomes: list[SyncItemOutcome] = []
    seen_version_ids: set[uuid.UUID] = set()
    created_count = 0
    updated_count = 0
    duplicate_count = 0

    for item in sync_items:
        ingested = ingest_notice_item(db, item, storage=storage)
        if ingested.outcome == "created":
            created_count += 1
        elif ingested.outcome == "updated":
            updated_count += 1
        else:
            duplicate_count += 1

        if ingested.version.id not in seen_version_ids:
            seen_version_ids.add(ingested.version.id)
            db.add(
                CrawlRunVersion(
                    crawl_run_id=run.id,
                    version_id=ingested.version.id,
                    outcome=ingested.outcome,
                )
            )
        outcomes.append(
            SyncItemOutcome(
                entry_id=ingested.entry.id,
                version_id=ingested.version.id,
                version_no=ingested.version.version_no,
                outcome=ingested.outcome,
                pending_fields=list(ingested.entry.pending_fields or []),
                low_confidence_fields=ingested.low_confidence_fields,
            )
        )

    now = utcnow()
    run.status = "succeeded"
    run.finished_at = now
    source.last_succeeded_at = now
    source.consecutive_failures = 0
    db.commit()

    return CrawlSyncResponse(
        crawl_run_id=run.id,
        status="succeeded",
        created_count=created_count,
        updated_count=updated_count,
        duplicate_count=duplicate_count,
        items=outcomes,
    )


def _derive_import_title(item: ImportDocumentItem) -> str:
    if item.title and item.title.strip():
        return item.title.strip()
    base = item.file_name.rsplit(".", 1)[0].strip()
    return base or item.file_name


def _derive_import_source_url(item: ImportDocumentItem) -> str:
    if item.source_url and item.source_url.strip():
        return item.source_url.strip()
    slug = hashlib.sha256(item.file_name.encode("utf-8")).hexdigest()[:16]
    return f"https://import.tongji.local/docs/{slug}"


def _build_import_task_item(
    db: Session,
    task: ImportTask,
    low_confidence_fields: list[str] | None = None,
) -> ImportTaskItem:
    entry_id: uuid.UUID | None = None
    low_conf = list(low_confidence_fields) if low_confidence_fields is not None else []
    if task.version_id is not None:
        version = db.get(EntryVersion, task.version_id)
        if version is not None:
            entry_id = version.entry_id
        if low_confidence_fields is None:
            poster = db.scalar(
                select(PosterExtraction).where(PosterExtraction.version_id == task.version_id)
            )
            if poster is not None:
                low_conf = compute_low_confidence_fields(
                    poster.field_confidences,
                    poster.confirmed_fields,
                )

    status_val: ImportStatusCode = (
        task.status  # type: ignore[assignment]
        if task.status in ("pending", "parsed", "duplicate", "needs_manual", "failed")
        else "failed"
    )
    return ImportTaskItem(
        id=task.id,
        file_name=task.file_name,
        content_hash=task.content_hash,
        status=status_val,
        version_id=task.version_id,
        entry_id=entry_id,
        failure_reason=task.failure_reason,
        low_confidence_fields=low_conf,
    )


def batch_import_documents(
    db: Session,
    operator_user_id: uuid.UUID,
    payload: ImportBatchRequest,
    storage: ObjectStorageGateway | None = None,
) -> list[ImportTaskItem]:
    results: list[ImportTaskItem] = []

    for item in payload.items:
        title = _derive_import_title(item)
        source_url = _derive_import_source_url(item)
        content_hash = compute_content_fingerprint(
            title=title,
            body_text=item.body_text or item.file_name,
            structured_fields=item.structured_fields,
            publisher_unit=item.publisher_unit,
            source_published_at=item.source_published_at,
            poster_fields=item.poster_fields,
            poster_confidences=item.poster_confidences,
        )

        if not item.has_text_layer:
            task = ImportTask(
                operator_user_id=operator_user_id,
                version_id=None,
                file_name=item.file_name,
                content_hash=content_hash,
                status="needs_manual",
                failure_reason="扫描件缺少文本层，已标记为需人工补录，未创建任何切片",
            )
            db.add(task)
            db.flush()
            results.append(_build_import_task_item(db, task, low_confidence_fields=[]))
            continue

        if item.media_type not in SUPPORTED_MEDIA_TYPES:
            task = ImportTask(
                operator_user_id=operator_user_id,
                version_id=None,
                file_name=item.file_name,
                content_hash=content_hash,
                status="failed",
                failure_reason=f"不支持的文档媒体类型: {item.media_type}",
            )
            db.add(task)
            db.flush()
            results.append(_build_import_task_item(db, task, low_confidence_fields=[]))
            continue

        notice = IngestNoticeItem(
            source_url=source_url,
            title=title,
            scene=item.scene,
            visibility=item.visibility,
            body_text=item.body_text,
            publisher_unit=item.publisher_unit,
            source_published_at=item.source_published_at,
            valid_until=item.valid_until,
            structured_fields=item.structured_fields,
            media_type=item.media_type,
            poster_fields=item.poster_fields,
            poster_confidences=item.poster_confidences,
            poster_image_uri=item.poster_image_uri,
        )
        ingested = ingest_notice_item(db, notice, storage=storage)
        task_status = "duplicate" if ingested.outcome == "duplicate" else "parsed"
        task = ImportTask(
            operator_user_id=operator_user_id,
            version_id=ingested.version.id,
            file_name=item.file_name,
            content_hash=ingested.version.content_fingerprint,
            status=task_status,
            failure_reason=None,
        )
        db.add(task)
        db.flush()
        results.append(
            _build_import_task_item(db, task, low_confidence_fields=ingested.low_confidence_fields)
        )

    db.commit()
    return results


def get_import_task(db: Session, import_id: uuid.UUID) -> ImportTaskItem:
    task = db.get(ImportTask, import_id)
    if task is None:
        raise AppError(404, "IMPORT_TASK_NOT_FOUND", "导入任务不存在")
    return _build_import_task_item(db, task)
