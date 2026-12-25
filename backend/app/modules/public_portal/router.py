"""DES-04 public entries read-only projection enforcing BR-09 pending_change hiding."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.persistence.database import get_db
from app.persistence.models import EntryVersion, KnowledgeEntry, utcnow

router = APIRouter(tags=["DES-04 Public Portal"])


class PublicEntryCard(BaseModel):
    entry_id: uuid.UUID
    title: str
    scene: str
    display_status: Literal["published", "pending_change"]
    confirmed_time: str | None = None
    confirmed_location: str | None = None
    pending_fields: list[str]
    pending_notice: str | None = None
    source_url: str
    published_at: dt.datetime | None = None
    valid_until: dt.datetime | None = None


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def project_public_entry_card(entry: KnowledgeEntry, version: EntryVersion) -> PublicEntryCard:
    """Project published entry + current version into visitor-safe PublicEntryCard (BR-09)."""
    pending = list(entry.pending_fields or [])
    structured = version.structured_fields or {}
    raw_time = structured.get("time")
    raw_location = structured.get("location")
    confirmed_time = raw_time if isinstance(raw_time, str) else None

    if "location" in pending:
        display_status: Literal["published", "pending_change"] = "pending_change"
        confirmed_location: str | None = None
        pending_notice: str | None = "公告有更新，地点待核实"
    elif pending:
        display_status = "pending_change"
        confirmed_location = raw_location if isinstance(raw_location, str) else None
        pending_notice = "公告有更新，部分信息待核实"
    else:
        display_status = "published"
        confirmed_location = raw_location if isinstance(raw_location, str) else None
        pending_notice = None

    return PublicEntryCard(
        entry_id=entry.id,
        title=version.title,
        scene=entry.scene,
        display_status=display_status,
        confirmed_time=confirmed_time,
        confirmed_location=confirmed_location,
        pending_fields=pending,
        pending_notice=pending_notice,
        source_url=entry.source_url,
        published_at=version.source_published_at,
        valid_until=entry.valid_until,
    )


@router.get("/api/v1/public/entries", response_model=list[PublicEntryCard])
def public_list_entries(
    scene: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[PublicEntryCard]:
    now = utcnow()
    stmt = (
        select(KnowledgeEntry, EntryVersion)
        .join(EntryVersion, EntryVersion.id == KnowledgeEntry.current_version_id)
        .where(
            KnowledgeEntry.publish_status == "published",
            KnowledgeEntry.visibility == "public",
            KnowledgeEntry.current_version_id.is_not(None),
            EntryVersion.review_status == "approved",
            EntryVersion.index_status == "indexed",
            or_(KnowledgeEntry.valid_until.is_(None), KnowledgeEntry.valid_until >= now),
        )
    )
    if scene:
        stmt = stmt.where(KnowledgeEntry.scene == scene)
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    rows = db.execute(stmt).all()
    return [project_public_entry_card(entry, version) for entry, version in rows]


@router.get("/api/v1/public/entries/{entry_id}", response_model=PublicEntryCard)
def public_get_entry_detail(
    entry_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> PublicEntryCard:
    entry = db.get(KnowledgeEntry, entry_id)
    if entry is None:
        raise AppError(404, "ENTRY_NOT_FOUND", "知识条目不存在")
    if entry.visibility != "public":
        raise AppError(403, "FORBIDDEN", "访客无权读取非公开条目")
    if entry.publish_status != "published" or entry.current_version_id is None:
        raise AppError(404, "ENTRY_NOT_PUBLISHED", "知识条目尚未公开或已失效")
    if entry.valid_until is not None and _as_utc(entry.valid_until) < utcnow():
        raise AppError(404, "ENTRY_EXPIRED", "知识条目已过期")

    version = db.get(EntryVersion, entry.current_version_id)
    if version is None or version.review_status != "approved" or version.index_status != "indexed":
        raise AppError(404, "ENTRY_VERSION_UNAVAILABLE", "当前生效版本不可用")
    return project_public_entry_card(entry, version)
