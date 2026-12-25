"""DES-02 FastAPI routes for crawl sources, deterministic sync, and batch imports."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.modules.auth.guard import AuthenticatedActor, require_roles
from app.modules.knowledge.ingest.schemas import (
    CrawlSourceCreate,
    CrawlSourceItem,
    CrawlSourceUpdate,
    CrawlSyncRequest,
    CrawlSyncResponse,
    ImportBatchRequest,
    ImportTaskItem,
)
from app.modules.knowledge.ingest.service import (
    batch_import_documents,
    create_crawl_source,
    get_import_task,
    list_crawl_sources,
    sync_crawl_source,
    update_crawl_source,
)
from app.persistence.database import get_db

router = APIRouter(tags=["DES-02 Knowledge Ingest"])
_REQUIRE_KB_ADMIN = require_roles("kb_admin")


@router.get("/api/v1/admin/sources", response_model=list[CrawlSourceItem])
def admin_list_crawl_sources(
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> list[CrawlSourceItem]:
    return list_crawl_sources(db)


@router.post("/api/v1/admin/sources", response_model=CrawlSourceItem, status_code=201)
def admin_create_crawl_source(
    payload: CrawlSourceCreate,
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> CrawlSourceItem:
    return create_crawl_source(db, payload)


@router.patch("/api/v1/admin/sources/{source_id}", response_model=CrawlSourceItem)
def admin_update_crawl_source(
    source_id: uuid.UUID,
    payload: CrawlSourceUpdate,
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> CrawlSourceItem:
    return update_crawl_source(db, source_id, payload)


@router.post(
    "/api/v1/admin/sources/{source_id}/sync",
    response_model=CrawlSyncResponse,
    status_code=202,
)
def admin_trigger_crawl_sync(
    source_id: uuid.UUID,
    payload: CrawlSyncRequest | None = None,
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> CrawlSyncResponse:
    return sync_crawl_source(db, source_id, payload)


@router.post("/api/v1/admin/imports", response_model=list[ImportTaskItem], status_code=202)
def admin_upload_import_batch(
    payload: ImportBatchRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> list[ImportTaskItem]:
    return batch_import_documents(db, actor.user_id, payload)


@router.get("/api/v1/admin/imports/{import_id}", response_model=ImportTaskItem)
def admin_get_import_task(
    import_id: uuid.UUID,
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> ImportTaskItem:
    return get_import_task(db, import_id)
