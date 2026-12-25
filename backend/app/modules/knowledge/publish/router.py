"""DES-03 FastAPI routes for pending review queue, version review, retry-index, and withdrawal."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.external_gateways.interfaces import ModelGateway
from app.modules.auth.guard import AuthenticatedActor, require_roles
from app.modules.knowledge.publish.schemas import (
    EntryVersionDetail,
    VersionReviewRequest,
    WithdrawEntryResponse,
)
from app.modules.knowledge.publish.service import (
    get_model_gateway,
    get_version_detail,
    list_pending_reviews,
    retry_version_index,
    review_version,
    withdraw_entry,
)
from app.persistence.database import get_db

router = APIRouter(tags=["DES-03 Knowledge Publish"])
_REQUIRE_KB_ADMIN = require_roles("kb_admin")


@router.get("/api/v1/admin/reviews/pending", response_model=list[EntryVersionDetail])
def admin_list_pending_reviews(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> list[EntryVersionDetail]:
    return list_pending_reviews(db, page=page, page_size=page_size)


@router.get(
    "/api/v1/admin/entries/{entry_id}/versions/{version_id}",
    response_model=EntryVersionDetail,
)
def admin_get_entry_version_detail(
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> EntryVersionDetail:
    return get_version_detail(db, entry_id, version_id)


@router.post(
    "/api/v1/admin/entries/{entry_id}/versions/{version_id}/review",
    response_model=EntryVersionDetail,
)
def admin_review_entry_version(
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
    payload: VersionReviewRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
    gateway: ModelGateway = Depends(get_model_gateway),
) -> EntryVersionDetail:
    return review_version(db, actor.user_id, entry_id, version_id, payload, gateway=gateway)


@router.post(
    "/api/v1/admin/entries/{entry_id}/versions/{version_id}/retry-index",
    response_model=EntryVersionDetail,
)
def admin_retry_version_index(
    entry_id: uuid.UUID,
    version_id: uuid.UUID,
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
    gateway: ModelGateway = Depends(get_model_gateway),
) -> EntryVersionDetail:
    return retry_version_index(db, entry_id, version_id, gateway=gateway)


@router.post(
    "/api/v1/admin/entries/{entry_id}/withdraw",
    response_model=WithdrawEntryResponse,
)
def admin_withdraw_entry(
    entry_id: uuid.UUID,
    actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> WithdrawEntryResponse:
    return withdraw_entry(db, actor.user_id, entry_id)
