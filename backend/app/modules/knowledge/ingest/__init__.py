"""DES-02 Knowledge ingestion, deduplication, and poster extraction package."""

from app.modules.knowledge.ingest.router import router
from app.modules.knowledge.ingest.schemas import (
    CrawlSourceCreate,
    CrawlSourceItem,
    CrawlSourceUpdate,
    CrawlSyncRequest,
    CrawlSyncResponse,
    ImportBatchRequest,
    ImportDocumentItem,
    ImportTaskItem,
    IngestNoticeItem,
)
from app.modules.knowledge.ingest.service import (
    LOW_CONFIDENCE_THRESHOLD,
    compute_changed_structured_fields,
    compute_content_fingerprint,
    compute_low_confidence_fields,
    extract_public_structured_fields,
    get_object_storage,
    ingest_notice_item,
    set_object_storage,
)

__all__ = [
    "CrawlSourceCreate",
    "CrawlSourceItem",
    "CrawlSourceUpdate",
    "CrawlSyncRequest",
    "CrawlSyncResponse",
    "ImportBatchRequest",
    "ImportDocumentItem",
    "ImportTaskItem",
    "IngestNoticeItem",
    "LOW_CONFIDENCE_THRESHOLD",
    "compute_changed_structured_fields",
    "compute_content_fingerprint",
    "compute_low_confidence_fields",
    "extract_public_structured_fields",
    "get_object_storage",
    "ingest_notice_item",
    "router",
    "set_object_storage",
]
