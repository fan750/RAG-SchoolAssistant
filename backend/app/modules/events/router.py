"""DES-07 Campus events publication and query endpoints (UC-05 / UC-17 / BR-10)."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.guard import AuthenticatedActor, require_roles
from app.modules.knowledge.publish.chunker import ChunkBuilder
from app.modules.knowledge.publish.service import get_model_gateway
from app.persistence.database import get_db
from app.persistence.models import (
    CampusEvent,
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    utcnow,
)

router = APIRouter(tags=["DES-07 Campus Events"])
_REQUIRE_ORGANIZER = require_roles("organizer", "kb_admin")

EventTypeCode = Literal["lecture", "competition", "club", "notice"]


class EventCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    event_type: EventTypeCode = "lecture"
    starts_at: dt.datetime
    valid_until: dt.datetime
    location_text: str = Field(min_length=1, max_length=255)
    body_text: str = Field(min_length=1, max_length=10000)
    source_url: str | None = None
    registration_url: str | None = None


class EventDetailItem(BaseModel):
    event_id: uuid.UUID
    knowledge_entry_id: uuid.UUID
    organizer_user_id: uuid.UUID
    title: str
    event_type: str
    starts_at: dt.datetime
    valid_until: dt.datetime
    location_text: str
    registration_url: str | None = None
    source_url: str


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


@router.get("/api/v1/events", response_model=list[EventDetailItem])
def list_campus_events(
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[EventDetailItem]:
    rows = db.execute(
        select(CampusEvent, KnowledgeEntry)
        .join(KnowledgeEntry, KnowledgeEntry.id == CampusEvent.knowledge_entry_id)
        .where(KnowledgeEntry.publish_status == "published")
        .order_by(CampusEvent.starts_at.desc())
        .limit(limit)
    ).all()
    return [
        EventDetailItem(
            event_id=ev.id,
            knowledge_entry_id=ev.knowledge_entry_id,
            organizer_user_id=ev.organizer_user_id,
            title=ev.title,
            event_type=ev.event_type,
            starts_at=ev.starts_at,
            valid_until=ev.valid_until,
            location_text=ev.location_text,
            registration_url=ev.registration_url,
            source_url=entry.source_url,
        )
        for ev, entry in rows
    ]


@router.post("/api/v1/events", response_model=EventDetailItem, status_code=201)
def create_campus_event(
    payload: EventCreateRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_ORGANIZER),
    db: Session = Depends(get_db),
) -> EventDetailItem:
    starts_at = _as_utc(payload.starts_at)
    valid_until = _as_utc(payload.valid_until)
    if valid_until < starts_at:
        raise AppError(
            422,
            "INVALID_VALIDITY_WINDOW",
            "活动有效期截止时间不能早于开始时间",
        )

    event_uuid = uuid.uuid4()
    source_url = (
        payload.source_url.strip()
        if payload.source_url and payload.source_url.strip()
        else f"https://events.tongji.edu.cn/events/{event_uuid}"
    )
    scene = "competition" if payload.event_type == "competition" else "lecture"
    time_label = starts_at.strftime("%Y-%m-%d %H:%M")
    structured_fields: dict[str, object] = {
        "time": time_label,
        "location": payload.location_text.strip(),
        "_raw_text": payload.body_text.strip(),
    }
    if payload.registration_url:
        structured_fields["registration"] = payload.registration_url.strip()

    fingerprint = hashlib.sha256(
        f"{source_url}|{payload.title.strip()}|{payload.body_text.strip()}".encode()
    ).hexdigest()

    now = utcnow()
    entry = KnowledgeEntry(
        source_url=source_url,
        scene=scene,
        visibility="public",
        publish_status="published",
        pending_fields=[],
        valid_until=valid_until,
    )
    db.add(entry)
    db.flush()

    version = EntryVersion(
        entry_id=entry.id,
        version_no=1,
        content_fingerprint=fingerprint,
        title=payload.title.strip(),
        publisher_unit=actor.display_name,
        source_published_at=now,
        review_status="approved",
        index_status="indexed",
        structured_fields=structured_fields,
    )
    db.add(version)
    db.flush()

    builder = ChunkBuilder()
    embedded_chunks = builder.build_with_embeddings(
        version,
        get_model_gateway(),
        raw_text=payload.body_text.strip(),
    )

    for chunk in embedded_chunks:
        db.add(
            DocumentChunk(
                version_id=version.id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.chunk_text,
                locator=chunk.locator,
                table_payload=chunk.table_payload,
                search_tsv=chunk.search_tsv,
                embedding=chunk.embedding,
            )
        )

    entry.current_version_id = version.id
    campus_event = CampusEvent(
        id=event_uuid,
        organizer_user_id=actor.user_id,
        knowledge_entry_id=entry.id,
        title=payload.title.strip(),
        event_type=payload.event_type,
        starts_at=starts_at,
        valid_until=valid_until,
        location_text=payload.location_text.strip(),
        registration_url=payload.registration_url,
    )
    db.add(campus_event)
    db.commit()

    return EventDetailItem(
        event_id=campus_event.id,
        knowledge_entry_id=entry.id,
        organizer_user_id=actor.user_id,
        title=campus_event.title,
        event_type=campus_event.event_type,
        starts_at=campus_event.starts_at,
        valid_until=campus_event.valid_until,
        location_text=campus_event.location_text,
        registration_url=campus_event.registration_url,
        source_url=entry.source_url,
    )
