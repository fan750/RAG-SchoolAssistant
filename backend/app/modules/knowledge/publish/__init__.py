"""DES-03 Knowledge review, chunking, indexing, and atomic publication package."""

from app.modules.knowledge.publish.chunker import (
    ChunkBuilder,
    IndexingError,
    build_search_tsv,
    tokenize_for_search,
)
from app.modules.knowledge.publish.domain import (
    ChunkDraft,
    Claim,
    EmbeddedChunk,
    EntryView,
    Evidence,
    ReadScope,
    SearchHit,
)
from app.modules.knowledge.publish.read_service import KnowledgeReadService
from app.modules.knowledge.publish.router import router
from app.modules.knowledge.publish.schemas import (
    ChunkPreviewItem,
    EntryVersionDetail,
    VersionDiffSummary,
    VersionReviewRequest,
    WithdrawEntryResponse,
)
from app.modules.knowledge.publish.service import (
    get_model_gateway,
    get_version_detail,
    list_pending_reviews,
    retry_version_index,
    review_version,
    set_model_gateway,
    withdraw_entry,
)

__all__ = [
    "ChunkBuilder",
    "ChunkDraft",
    "ChunkPreviewItem",
    "Claim",
    "EmbeddedChunk",
    "EntryVersionDetail",
    "EntryView",
    "Evidence",
    "IndexingError",
    "KnowledgeReadService",
    "ReadScope",
    "SearchHit",
    "VersionDiffSummary",
    "VersionReviewRequest",
    "WithdrawEntryResponse",
    "build_search_tsv",
    "get_model_gateway",
    "get_version_detail",
    "list_pending_reviews",
    "retry_version_index",
    "review_version",
    "router",
    "set_model_gateway",
    "tokenize_for_search",
    "withdraw_entry",
]
