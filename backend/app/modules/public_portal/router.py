"""DES-04 public entries read-only projection enforcing BR-09 pending_change hiding."""

from __future__ import annotations

import datetime as dt
import threading
import uuid
import weakref
from dataclasses import dataclass, field
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import Connection, Engine, Select, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.knowledge.publish.ram_index import RAM_HYBRID_INDEX, IndexSnapshot
from app.persistence.database import get_db
from app.persistence.models import EntryVersion, KnowledgeEntry, utcnow

router = APIRouter(tags=["DES-04 Public Portal"])

_MAX_PORTAL_PAGE_CACHE_ENTRIES = 128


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


@dataclass(frozen=True, slots=True)
class _CachedPageSlice:
    total: int
    cards: tuple[PublicEntryCard, ...]
    computed_at_utc: dt.datetime
    next_expiry_utc: dt.datetime | None


@dataclass(slots=True)
class _SnapshotPublicProjection:
    snapshot: IndexSnapshot
    snapshot_id: int
    all_cards: tuple[tuple[dt.datetime | None, PublicEntryCard], ...]
    cards_by_scene: dict[str, tuple[tuple[dt.datetime | None, PublicEntryCard], ...]]
    cards_by_id: dict[uuid.UUID, tuple[dt.datetime | None, PublicEntryCard]]
    page_cache: dict[tuple[int, str | None, int, int], _CachedPageSlice] = field(
        default_factory=dict
    )


@dataclass(slots=True)
class _EnginePortalCache:
    lock: threading.RLock = field(default_factory=threading.RLock)
    projection: _SnapshotPublicProjection | None = None


_PORTAL_CACHES_LOCK = threading.Lock()
_PORTAL_CACHES: weakref.WeakKeyDictionary[Engine, _EnginePortalCache] = weakref.WeakKeyDictionary()


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def _resolve_engine(bind: Engine | Connection) -> Engine:
    if isinstance(bind, Connection):
        return bind.engine
    return bind


def _get_portal_cache(engine: Engine) -> _EnginePortalCache:
    with _PORTAL_CACHES_LOCK:
        slot = _PORTAL_CACHES.get(engine)
        if slot is None:
            slot = _EnginePortalCache()
            _PORTAL_CACHES[engine] = slot
        return slot


def clear_public_portal_cache(bind: Engine | Connection | None = None) -> None:
    """Clear cached public portal projections globally or for one SQLAlchemy Engine."""
    if bind is None:
        with _PORTAL_CACHES_LOCK:
            slots = list(_PORTAL_CACHES.values())
        for slot in slots:
            with slot.lock:
                slot.projection = None
        return

    engine = _resolve_engine(bind)
    with _PORTAL_CACHES_LOCK:
        target = _PORTAL_CACHES.get(engine)
    if target is not None:
        with target.lock:
            target.projection = None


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


def _public_rows() -> Select[tuple[KnowledgeEntry, EntryVersion]]:
    return (
        select(KnowledgeEntry, EntryVersion)
        .join(EntryVersion, EntryVersion.id == KnowledgeEntry.current_version_id)
        .where(
            KnowledgeEntry.publish_status == "published",
            KnowledgeEntry.visibility == "public",
            KnowledgeEntry.current_version_id.is_not(None),
            EntryVersion.review_status == "approved",
            EntryVersion.index_status == "indexed",
        )
        .order_by(EntryVersion.source_published_at.desc().nulls_last(), KnowledgeEntry.source_url)
    )


def _build_snapshot_projection(
    db: Session,
    snapshot: IndexSnapshot,
) -> _SnapshotPublicProjection:
    rows = db.execute(_public_rows()).all()

    all_cards: list[tuple[dt.datetime | None, PublicEntryCard]] = []
    scene_buckets: dict[str, list[tuple[dt.datetime | None, PublicEntryCard]]] = {}
    cards_by_id: dict[uuid.UUID, tuple[dt.datetime | None, PublicEntryCard]] = {}

    for entry, version in rows:
        valid_until_utc = _as_utc(entry.valid_until) if entry.valid_until is not None else None
        card = project_public_entry_card(entry, version)
        item = (valid_until_utc, card)
        all_cards.append(item)
        scene_buckets.setdefault(entry.scene, []).append(item)
        cards_by_id[entry.id] = item

    return _SnapshotPublicProjection(
        snapshot=snapshot,
        snapshot_id=id(snapshot),
        all_cards=tuple(all_cards),
        cards_by_scene={scene_name: tuple(items) for scene_name, items in scene_buckets.items()},
        cards_by_id=cards_by_id,
    )


def _get_or_build_portal_projection(
    db: Session,
) -> tuple[_EnginePortalCache, _SnapshotPublicProjection] | None:
    snapshot = RAM_HYBRID_INDEX.get_snapshot(db)
    if snapshot.local_epoch < 0:
        return None

    engine = _resolve_engine(db.get_bind())
    slot = _get_portal_cache(engine)
    with slot.lock:
        proj = slot.projection
        if proj is not None and proj.snapshot is snapshot:
            return slot, proj

    fresh = _build_snapshot_projection(db, snapshot)
    with slot.lock:
        existing = slot.projection
        if existing is not None and existing.snapshot is snapshot:
            return slot, existing
        if existing is None or existing.snapshot.local_epoch <= snapshot.local_epoch:
            slot.projection = fresh
        return slot, fresh


@router.get(
    "/api/v1/public/entries", response_model=list[PublicEntryCard], name="public_list_entries"
)
def get_public_entries(
    response: Response,
    scene: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[PublicEntryCard]:
    return public_list_entries(scene, page, page_size, db, response)


def public_list_entries(
    scene: str | None,
    page: int,
    page_size: int,
    db: Session,
    response: Response | None = None,
) -> list[PublicEntryCard]:
    result = _public_page(db, scene or None, page, page_size)
    if response is not None:
        response.headers["X-Total-Count"] = str(result.total)
    return list(result.cards)


def _public_page(db: Session, scene: str | None, page: int, page_size: int) -> _CachedPageSlice:
    now = utcnow()
    start = (page - 1) * page_size
    resolved = _get_or_build_portal_projection(db)
    if resolved is None:
        stmt = _public_rows().where(
            or_(KnowledgeEntry.valid_until.is_(None), KnowledgeEntry.valid_until >= now)
        )
        if scene:
            stmt = stmt.where(KnowledgeEntry.scene == scene)
        rows = db.execute(stmt).all()
        return _CachedPageSlice(
            total=len(rows),
            cards=tuple(
                project_public_entry_card(entry, version)
                for entry, version in rows[start : start + page_size]
            ),
            computed_at_utc=now,
            next_expiry_utc=None,
        )

    slot, proj = resolved
    cache_key = (proj.snapshot_id, scene, page, page_size)

    with slot.lock:
        cached_slice = proj.page_cache.get(cache_key)
        if (
            cached_slice is not None
            and now >= cached_slice.computed_at_utc
            and (cached_slice.next_expiry_utc is None or now <= cached_slice.next_expiry_utc)
        ):
            return cached_slice

    source_cards = proj.cards_by_scene.get(scene, ()) if scene is not None else proj.all_cards
    total = 0
    cards: list[PublicEntryCard] = []
    next_expiry_utc: dt.datetime | None = None
    for valid_until_utc, card in source_cards:
        if valid_until_utc is not None and valid_until_utc < now:
            continue
        if start <= total < start + page_size:
            cards.append(card)
        total += 1
        if valid_until_utc is not None and (
            next_expiry_utc is None or valid_until_utc < next_expiry_utc
        ):
            next_expiry_utc = valid_until_utc

    page_entry = _CachedPageSlice(
        total=total,
        cards=tuple(cards),
        computed_at_utc=now,
        next_expiry_utc=next_expiry_utc,
    )
    with slot.lock:
        if len(proj.page_cache) >= _MAX_PORTAL_PAGE_CACHE_ENTRIES:
            proj.page_cache.clear()
        proj.page_cache[cache_key] = page_entry

    return page_entry


@router.get("/api/v1/public/entries/{entry_id}", response_model=PublicEntryCard)
def public_get_entry_detail(
    entry_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> PublicEntryCard:
    resolved = _get_or_build_portal_projection(db)
    if resolved is not None:
        _, proj = resolved
        cached = proj.cards_by_id.get(entry_id)
        if cached is not None:
            valid_until_utc, card = cached
            if valid_until_utc is None or valid_until_utc >= utcnow():
                return card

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
