"""DES-07 transactional services for event updates, D-3 venue navigation, and UC-10 expiry sweep."""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.auth.guard import AuthenticatedActor
from app.modules.knowledge.publish.chunker import ChunkBuilder
from app.modules.knowledge.publish.service import get_model_gateway
from app.persistence.models import (
    AuditLog,
    CampusEvent,
    DocumentChunk,
    EntryVersion,
    EventSubscription,
    KnowledgeEntry,
    SubscriptionNotification,
    Venue,
    utcnow,
)

EventTypeCode = Literal["lecture", "competition", "club", "notice", "other"]


class EventUpdateRequest(BaseModel):
    """Payload for updating an existing campus event (PUT /api/v1/events/{event_id})."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    event_type: EventTypeCode | None = None
    starts_at: dt.datetime | None = None
    valid_until: dt.datetime | None = None
    location_text: str | None = Field(default=None, min_length=1, max_length=255)
    body_text: str | None = Field(default=None, min_length=1, max_length=10000)
    registration_url: str | None = None
    venue_id: uuid.UUID | None = None


class EventRichDetail(BaseModel):
    """Detailed campus event view including body text and subscription state."""

    event_id: uuid.UUID
    knowledge_entry_id: uuid.UUID
    organizer_user_id: uuid.UUID
    venue_id: uuid.UUID | None = None
    title: str
    event_type: str
    starts_at: dt.datetime
    valid_until: dt.datetime
    location_text: str
    body_text: str
    registration_url: str | None = None
    source_url: str
    subscriber_count: int
    subscribed_by_me: bool


class EventUpdateResult(EventRichDetail):
    """Result returned after updating a campus event and notifying active subscribers."""

    version_no: int
    notified_subscribers: int


class VenueNavigationResult(BaseModel):
    """D-3 venue navigation response with graceful degradation when coordinates/map unavailable."""

    venue_id: uuid.UUID
    name: str
    campus: str
    address: str
    latitude: float | None = None
    longitude: float | None = None
    map_status: Literal["ok", "degraded"]
    map_url: str | None = None
    fallback_directions: str


class ExpirySweepResult(BaseModel):
    """Summary of a UC-10 knowledge expiry sweep execution."""

    scanned_count: int
    expired_count: int
    expired_entry_ids: list[uuid.UUID]


def as_utc(value: dt.datetime) -> dt.datetime:
    """Normalize naive or offset datetimes into timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def decimal_to_float(value: Decimal | None) -> float | None:
    """Convert optional ORM Decimal coordinate to JSON-friendly float."""
    if value is None:
        return None
    return float(value)


def resolve_event_body_text(db: Session, entry: KnowledgeEntry) -> str:
    """Read the current published body text from structured_fields._raw_text or chunks."""
    if entry.current_version_id is None:
        return ""
    current_version = db.get(EntryVersion, entry.current_version_id)
    if current_version is None:
        return ""
    raw_text = (current_version.structured_fields or {}).get("_raw_text")
    if isinstance(raw_text, str) and raw_text.strip():
        return raw_text.strip()
    chunks = db.scalars(
        select(DocumentChunk.chunk_text)
        .where(DocumentChunk.version_id == current_version.id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    return "\n\n".join(text.strip() for text in chunks if text.strip())


def build_event_rich_detail(
    db: Session,
    event: CampusEvent,
    entry: KnowledgeEntry,
    *,
    viewer_user_id: uuid.UUID | None = None,
    body_text: str | None = None,
) -> EventRichDetail:
    """Assemble EventRichDetail with active subscriber count and viewer subscription flag."""
    active_count = db.scalar(
        select(func.count(EventSubscription.id)).where(
            EventSubscription.event_id == event.id,
            EventSubscription.status == "active",
        )
    )
    subscriber_count = int(active_count or 0)

    subscribed_by_me = False
    if viewer_user_id is not None:
        existing_sub_id = db.scalar(
            select(EventSubscription.id).where(
                EventSubscription.event_id == event.id,
                EventSubscription.user_id == viewer_user_id,
                EventSubscription.status == "active",
            )
        )
        subscribed_by_me = existing_sub_id is not None

    resolved_body = body_text if body_text is not None else resolve_event_body_text(db, entry)
    return EventRichDetail(
        event_id=event.id,
        knowledge_entry_id=event.knowledge_entry_id,
        organizer_user_id=event.organizer_user_id,
        venue_id=event.venue_id,
        title=event.title,
        event_type=event.event_type,
        starts_at=event.starts_at,
        valid_until=event.valid_until,
        location_text=event.location_text,
        body_text=resolved_body,
        registration_url=event.registration_url,
        source_url=entry.source_url,
        subscriber_count=subscriber_count,
        subscribed_by_me=subscribed_by_me,
    )


def _require_non_blank(raw: str, field_name: str) -> str:
    stripped = raw.strip()
    if not stripped:
        raise AppError(422, "INVALID_EVENT_FIELD", f"字段 {field_name} 不能为空白字符")
    return stripped


def update_campus_event(
    db: Session,
    actor: AuthenticatedActor,
    event_id: uuid.UUID,
    payload: EventUpdateRequest,
) -> EventUpdateResult:
    """Update campus event under BR-10, create new EntryVersion + chunks, and notify subscribers."""
    event = db.get(CampusEvent, event_id)
    if event is None:
        raise AppError(404, "EVENT_NOT_FOUND", "活动不存在")

    # BR-10: only the event organizer or a kb_admin may edit this event.
    if "kb_admin" not in actor.roles and event.organizer_user_id != actor.user_id:
        raise AppError(403, "EVENT_FORBIDDEN", "无权修改其他组织者创建的活动")

    entry = db.get(KnowledgeEntry, event.knowledge_entry_id)
    if entry is None:
        raise AppError(404, "EVENT_ENTRY_NOT_FOUND", "活动关联的知识条目不存在")
    if entry.publish_status == "withdrawn":
        raise AppError(409, "EVENT_WITHDRAWN", "该活动已下架，无法修改")

    fields_set = payload.model_fields_set

    new_title = (
        _require_non_blank(payload.title, "title") if payload.title is not None else event.title
    )
    new_event_type = payload.event_type if payload.event_type is not None else event.event_type
    new_starts_at = (
        as_utc(payload.starts_at) if payload.starts_at is not None else as_utc(event.starts_at)
    )
    new_valid_until = (
        as_utc(payload.valid_until)
        if payload.valid_until is not None
        else as_utc(event.valid_until)
    )
    if new_valid_until < new_starts_at:
        raise AppError(
            422,
            "INVALID_VALIDITY_WINDOW",
            "活动有效期截止时间不能早于开始时间",
        )

    new_location_text = (
        _require_non_blank(payload.location_text, "location_text")
        if payload.location_text is not None
        else event.location_text
    )

    existing_body = resolve_event_body_text(db, entry)
    new_body_text = (
        _require_non_blank(payload.body_text, "body_text")
        if payload.body_text is not None
        else (existing_body or new_title)
    )

    if "registration_url" in fields_set:
        cleaned_reg = (
            payload.registration_url.strip()
            if payload.registration_url is not None and payload.registration_url.strip()
            else None
        )
        new_registration_url: str | None = cleaned_reg
    else:
        new_registration_url = event.registration_url

    if "venue_id" in fields_set:
        if payload.venue_id is not None and db.get(Venue, payload.venue_id) is None:
            raise AppError(404, "VENUE_NOT_FOUND", "指定的场地不存在")
        new_venue_id: uuid.UUID | None = payload.venue_id
    else:
        new_venue_id = event.venue_id

    max_version_no = db.scalar(
        select(func.max(EntryVersion.version_no)).where(EntryVersion.entry_id == entry.id)
    )
    next_version_no = int(max_version_no or 0) + 1

    now = utcnow()
    time_label = new_starts_at.strftime("%Y-%m-%d %H:%M")
    structured_fields: dict[str, Any] = {
        "time": time_label,
        "location": new_location_text,
        "_raw_text": new_body_text,
    }
    if new_registration_url:
        structured_fields["registration"] = new_registration_url

    # Include version_no and all editable event metadata so updates never collide on
    # uq_entry_versions_entry_fingerprint even when only time/location/venue changes.
    fingerprint_source = "|".join(
        [
            entry.source_url,
            f"v{next_version_no}",
            new_title,
            new_event_type,
            new_starts_at.isoformat(),
            new_valid_until.isoformat(),
            new_location_text,
            new_registration_url or "",
            str(new_venue_id) if new_venue_id is not None else "",
            new_body_text,
        ]
    )
    fingerprint = hashlib.sha256(fingerprint_source.encode("utf-8")).hexdigest()

    new_version = EntryVersion(
        entry_id=entry.id,
        version_no=next_version_no,
        content_fingerprint=fingerprint,
        title=new_title,
        publisher_unit=actor.display_name,
        source_published_at=now,
        review_status="approved",
        index_status="indexed",
        structured_fields=structured_fields,
    )
    db.add(new_version)
    db.flush()

    builder = ChunkBuilder(embedding_dim=get_settings().embedding_dim)
    embedded_chunks = builder.build_with_embeddings(
        new_version,
        get_model_gateway(),
        raw_text=new_body_text,
    )
    for chunk in embedded_chunks:
        db.add(
            DocumentChunk(
                version_id=new_version.id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.chunk_text,
                locator=chunk.locator,
                table_payload=chunk.table_payload,
                search_tsv=chunk.search_tsv,
                embedding=chunk.embedding,
            )
        )

    event.title = new_title
    event.event_type = new_event_type
    event.starts_at = new_starts_at
    event.valid_until = new_valid_until
    event.location_text = new_location_text
    event.registration_url = new_registration_url
    event.venue_id = new_venue_id

    entry.scene = "competition" if new_event_type == "competition" else "lecture"
    entry.valid_until = new_valid_until
    entry.current_version_id = new_version.id
    entry.pending_fields = []
    if entry.publish_status == "expired" and new_valid_until >= now:
        entry.publish_status = "published"

    active_subscriptions = db.scalars(
        select(EventSubscription).where(
            EventSubscription.event_id == event.id,
            EventSubscription.status == "active",
        )
    ).all()
    for sub in active_subscriptions:
        db.add(
            SubscriptionNotification(
                subscription_id=sub.id,
                trigger_reason="event_updated",
                delivery_status="sent",
                retry_count=0,
                sent_at=now,
            )
        )

    db.commit()

    detail = build_event_rich_detail(
        db,
        event,
        entry,
        viewer_user_id=actor.user_id,
        body_text=new_body_text,
    )
    return EventUpdateResult(
        **detail.model_dump(),
        version_no=next_version_no,
        notified_subscribers=len(active_subscriptions),
    )


def build_venue_navigation(
    venue: Venue,
    simulate_map_outage: bool = False,
) -> VenueNavigationResult:
    """Build D-3 venue navigation payload with graceful text fallback when map/coords missing."""
    lat = decimal_to_float(venue.latitude)
    lng = decimal_to_float(venue.longitude)

    if lat is not None and lng is not None and not simulate_map_outage:
        map_url = (
            f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lng:.6f}"
            f"#map=17/{lat:.6f}/{lng:.6f}"
        )
        fallback_directions = (
            f"同济大学{venue.campus}「{venue.name}」，详细地址：{venue.address}。"
            "可点击地图链接进行定位导航，或沿校内路牌步行前往。"
        )
        return VenueNavigationResult(
            venue_id=venue.id,
            name=venue.name,
            campus=venue.campus,
            address=venue.address,
            latitude=lat,
            longitude=lng,
            map_status="ok",
            map_url=map_url,
            fallback_directions=fallback_directions,
        )

    if simulate_map_outage:
        fallback_directions = (
            f"地图导航服务暂时不可用，已自动降级为文本指引：请前往同济大学{venue.campus}"
            f"「{venue.name}」，详细地址：{venue.address}。"
            "建议结合校内指示牌或向校区门卫、志愿服务台问询路线。"
        )
    else:
        fallback_directions = (
            f"该场地暂未录入经纬度坐标，已自动降级为文本指引：请前往同济大学{venue.campus}"
            f"「{venue.name}」，详细地址：{venue.address}。"
            "建议结合校内指示牌或向校区门卫、志愿服务台问询路线。"
        )

    return VenueNavigationResult(
        venue_id=venue.id,
        name=venue.name,
        campus=venue.campus,
        address=venue.address,
        latitude=lat,
        longitude=lng,
        map_status="degraded",
        map_url=None,
        fallback_directions=fallback_directions,
    )


def run_knowledge_expiry_sweep(
    db: Session,
    *,
    actor_user_id: uuid.UUID | None = None,
) -> ExpirySweepResult:
    """Execute UC-10 expiry sweep transitioning past-due published entries to expired."""
    now = utcnow()
    candidates = db.scalars(
        select(KnowledgeEntry)
        .where(
            KnowledgeEntry.publish_status == "published",
            KnowledgeEntry.valid_until.is_not(None),
        )
        .order_by(KnowledgeEntry.valid_until.asc(), KnowledgeEntry.id.asc())
    ).all()

    expired_entry_ids: list[uuid.UUID] = []
    for entry in candidates:
        if entry.valid_until is not None and as_utc(entry.valid_until) < now:
            entry.publish_status = "expired"
            expired_entry_ids.append(entry.id)

    if actor_user_id is not None:
        db.add(
            AuditLog(
                actor_user_id=actor_user_id,
                target_type="knowledge_entry",
                target_id="expiry_sweep",
                action="run_expiry_sweep",
                summary_json={
                    "scanned_count": len(candidates),
                    "expired_count": len(expired_entry_ids),
                    "expired_entry_ids": [str(eid) for eid in expired_entry_ids],
                },
                created_at=now,
            )
        )

    db.commit()
    return ExpirySweepResult(
        scanned_count=len(candidates),
        expired_count=len(expired_entry_ids),
        expired_entry_ids=expired_entry_ids,
    )
