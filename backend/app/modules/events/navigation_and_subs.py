"""DES-07 campus event detail/update, subscriptions, venue navigation (D-3), and UC-10 expiry."""

from __future__ import annotations

import datetime as dt
import uuid
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.modules.auth.guard import (
    AuthenticatedActor,
    require_authenticated_actor,
    require_roles,
)
from app.modules.events.service import (
    EventRichDetail,
    EventUpdateRequest,
    EventUpdateResult,
    ExpirySweepResult,
    VenueNavigationResult,
    as_utc,
    build_event_rich_detail,
    build_venue_navigation,
    decimal_to_float,
    run_knowledge_expiry_sweep,
    update_campus_event,
)
from app.persistence.database import get_db
from app.persistence.models import (
    AppSession,
    CampusEvent,
    EventSubscription,
    KnowledgeEntry,
    SubscriptionNotification,
    User,
    Venue,
    utcnow,
)

router = APIRouter(tags=["DES-07 Events Subscriptions & Venues"])

_REQUIRE_USER = require_authenticated_actor
_REQUIRE_ORGANIZER = require_roles("organizer", "kb_admin")
_REQUIRE_ADMIN = require_roles("kb_admin", "sys_admin")


class SubscriptionNotificationItem(BaseModel):
    """Single notification record linked to an event subscription."""

    notification_id: uuid.UUID
    trigger_reason: str
    delivery_status: str
    sent_at: dt.datetime | None = None


class MyEventSubscriptionItem(BaseModel):
    """Authenticated user's event subscription with event summary and latest notifications."""

    subscription_id: uuid.UUID
    event_id: uuid.UUID
    title: str
    starts_at: dt.datetime
    location_text: str
    status: str
    notifications: list[SubscriptionNotificationItem]


class EventSubscriptionResponse(BaseModel):
    """Response returned when subscribing to a campus event."""

    subscription_id: uuid.UUID
    event_id: uuid.UUID
    status: str
    created_at: dt.datetime


class EventUnsubscribeResponse(BaseModel):
    """Response returned when cancelling a campus event subscription."""

    subscription_id: uuid.UUID
    event_id: uuid.UUID
    status: str


class VenueCreateRequest(BaseModel):
    """Payload for registering a campus venue."""

    name: str = Field(min_length=1, max_length=128)
    campus: str = Field(min_length=1, max_length=32)
    address: str = Field(min_length=1, max_length=255)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)


class VenueItem(BaseModel):
    """Public campus venue directory item."""

    venue_id: uuid.UUID
    name: str
    campus: str
    address: str
    latitude: float | None = None
    longitude: float | None = None


def _resolve_optional_user_id(
    request: Request,
    db: Session,
    settings: Settings,
) -> uuid.UUID | None:
    """Resolve user_id from session cookie when valid, without raising 401 on public routes."""
    raw_session_id = request.cookies.get(settings.session_cookie_name)
    if not raw_session_id:
        return None
    try:
        session_uuid = uuid.UUID(raw_session_id)
    except ValueError:
        return None

    app_session = db.get(AppSession, session_uuid)
    if (
        app_session is None
        or app_session.revoked_at is not None
        or as_utc(app_session.expires_at) <= utcnow()
    ):
        return None

    user = db.get(User, app_session.user_id)
    if user is None or user.status != "active":
        return None
    return user.id


def _to_venue_item(venue: Venue) -> VenueItem:
    return VenueItem(
        venue_id=venue.id,
        name=venue.name,
        campus=venue.campus,
        address=venue.address,
        latitude=decimal_to_float(venue.latitude),
        longitude=decimal_to_float(venue.longitude),
    )


def _to_coordinate_decimal(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(f"{value:.6f}")


# IMPORTANT: Static path MUST be registered BEFORE /api/v1/events/{event_id}.
@router.get("/api/v1/events/subscriptions/me", response_model=list[MyEventSubscriptionItem])
def list_my_event_subscriptions(
    actor: AuthenticatedActor = Depends(_REQUIRE_USER),
    db: Session = Depends(get_db),
) -> list[MyEventSubscriptionItem]:
    rows = db.execute(
        select(EventSubscription, CampusEvent)
        .join(CampusEvent, CampusEvent.id == EventSubscription.event_id)
        .where(EventSubscription.user_id == actor.user_id)
        .order_by(EventSubscription.created_at.desc(), EventSubscription.id.desc())
    ).all()
    if not rows:
        return []

    subscription_ids = [sub.id for sub, _ev in rows]
    notif_rows = db.scalars(
        select(SubscriptionNotification)
        .where(SubscriptionNotification.subscription_id.in_(subscription_ids))
        .order_by(
            SubscriptionNotification.sent_at.desc(),
            SubscriptionNotification.id.desc(),
        )
    ).all()

    notifs_by_sub: dict[uuid.UUID, list[SubscriptionNotificationItem]] = defaultdict(list)
    for notif in notif_rows:
        bucket = notifs_by_sub[notif.subscription_id]
        if len(bucket) < 20:
            bucket.append(
                SubscriptionNotificationItem(
                    notification_id=notif.id,
                    trigger_reason=notif.trigger_reason,
                    delivery_status=notif.delivery_status,
                    sent_at=notif.sent_at,
                )
            )

    return [
        MyEventSubscriptionItem(
            subscription_id=sub.id,
            event_id=ev.id,
            title=ev.title,
            starts_at=ev.starts_at,
            location_text=ev.location_text,
            status=sub.status,
            notifications=notifs_by_sub.get(sub.id, []),
        )
        for sub, ev in rows
    ]


@router.get("/api/v1/events/{event_id}", response_model=EventRichDetail)
def get_campus_event_detail(
    event_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EventRichDetail:
    event = db.get(CampusEvent, event_id)
    if event is None:
        raise AppError(404, "EVENT_NOT_FOUND", "活动不存在")
    entry = db.get(KnowledgeEntry, event.knowledge_entry_id)
    if entry is None:
        raise AppError(404, "EVENT_ENTRY_NOT_FOUND", "活动关联的知识条目不存在")

    viewer_user_id = _resolve_optional_user_id(request, db, settings)
    return build_event_rich_detail(db, event, entry, viewer_user_id=viewer_user_id)


@router.put("/api/v1/events/{event_id}", response_model=EventUpdateResult)
def put_campus_event(
    event_id: uuid.UUID,
    payload: EventUpdateRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_ORGANIZER),
    db: Session = Depends(get_db),
) -> EventUpdateResult:
    return update_campus_event(db, actor, event_id, payload)


@router.post(
    "/api/v1/events/{event_id}/subscriptions",
    response_model=EventSubscriptionResponse,
    status_code=201,
)
def subscribe_campus_event(
    event_id: uuid.UUID,
    actor: AuthenticatedActor = Depends(_REQUIRE_USER),
    db: Session = Depends(get_db),
) -> EventSubscriptionResponse:
    event = db.get(CampusEvent, event_id)
    if event is None:
        raise AppError(404, "EVENT_NOT_FOUND", "活动不存在")

    existing = db.scalar(
        select(EventSubscription).where(
            EventSubscription.user_id == actor.user_id,
            EventSubscription.event_id == event.id,
        )
    )
    if existing is not None:
        if existing.status != "active":
            existing.status = "active"
            db.commit()
        return EventSubscriptionResponse(
            subscription_id=existing.id,
            event_id=existing.event_id,
            status=existing.status,
            created_at=existing.created_at,
        )

    sub = EventSubscription(
        user_id=actor.user_id,
        event_id=event.id,
        status="active",
        created_at=utcnow(),
    )
    db.add(sub)
    db.commit()
    return EventSubscriptionResponse(
        subscription_id=sub.id,
        event_id=sub.event_id,
        status=sub.status,
        created_at=sub.created_at,
    )


@router.delete(
    "/api/v1/events/{event_id}/subscriptions",
    response_model=EventUnsubscribeResponse,
    status_code=200,
)
def unsubscribe_campus_event(
    event_id: uuid.UUID,
    actor: AuthenticatedActor = Depends(_REQUIRE_USER),
    db: Session = Depends(get_db),
) -> EventUnsubscribeResponse:
    event = db.get(CampusEvent, event_id)
    if event is None:
        raise AppError(404, "EVENT_NOT_FOUND", "活动不存在")

    existing = db.scalar(
        select(EventSubscription).where(
            EventSubscription.user_id == actor.user_id,
            EventSubscription.event_id == event.id,
        )
    )
    if existing is None:
        raise AppError(404, "SUBSCRIPTION_NOT_FOUND", "尚未订阅该活动")

    if existing.status != "cancelled":
        existing.status = "cancelled"
        db.commit()

    return EventUnsubscribeResponse(
        subscription_id=existing.id,
        event_id=existing.event_id,
        status=existing.status,
    )


@router.get("/api/v1/venues", response_model=list[VenueItem])
def list_venues(
    campus: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[VenueItem]:
    stmt = select(Venue).order_by(Venue.campus.asc(), Venue.name.asc())
    if campus is not None and campus.strip():
        stmt = stmt.where(Venue.campus == campus.strip())
    venues = db.scalars(stmt).all()
    return [_to_venue_item(v) for v in venues]


@router.post("/api/v1/venues", response_model=VenueItem, status_code=201)
def create_venue(
    payload: VenueCreateRequest,
    _actor: AuthenticatedActor = Depends(_REQUIRE_ORGANIZER),
    db: Session = Depends(get_db),
) -> VenueItem:
    name = payload.name.strip()
    campus = payload.campus.strip()
    address = payload.address.strip()
    if not name or not campus or not address:
        raise AppError(422, "INVALID_VENUE_FIELD", "场地名称、校区与地址不能为空白字符")

    venue = Venue(
        name=name,
        campus=campus,
        address=address,
        latitude=_to_coordinate_decimal(payload.latitude),
        longitude=_to_coordinate_decimal(payload.longitude),
    )
    db.add(venue)
    db.commit()
    return _to_venue_item(venue)


@router.get("/api/v1/venues/{venue_id}/navigation", response_model=VenueNavigationResult)
def get_venue_navigation(
    venue_id: uuid.UUID,
    simulate_map_outage: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> VenueNavigationResult:
    venue = db.get(Venue, venue_id)
    if venue is None:
        raise AppError(404, "VENUE_NOT_FOUND", "场地不存在")
    return build_venue_navigation(venue, simulate_map_outage=simulate_map_outage)


@router.post("/api/v1/admin/entries/run-expiry", response_model=ExpirySweepResult)
def admin_run_knowledge_expiry(
    actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> ExpirySweepResult:
    return run_knowledge_expiry_sweep(db, actor_user_id=actor.user_id)
