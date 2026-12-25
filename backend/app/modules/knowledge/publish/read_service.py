"""DES-03 read-only query, RRF hybrid search, and BR-09 pending-field isolation service."""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.external_gateways.interfaces import ModelGateway
from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.ingest.service import extract_public_structured_fields
from app.modules.knowledge.publish.domain import EntryView, Evidence, ReadScope, SearchHit
from app.modules.knowledge.publish.ram_index import (
    _BOILERPLATE_WEIGHT,
    _LEXICAL_ANCHOR_MIN_SCORE,
    RAM_HYBRID_INDEX,
    RRF_K0,
    RAMHybridIndex,
    _as_utc,
    _compute_idf_map,
    _contains_forbidden_value,
    _cosine_similarity,
    _expand_query_tokens,
    _has_specific_query_tokens,
    _is_boilerplate_token,
    _keyword_relevance,
    _meaningful_tokens,
    _raw_meaningful_tokens,
    _sanitize_table_payload,
    _score_keyword_components,
    _strip_pending_fields_from_text,
)
from app.persistence.models import EntryVersion, KnowledgeEntry, utcnow

__all__ = [
    "KnowledgeReadService",
    "RRF_K0",
    "_BOILERPLATE_WEIGHT",
    "_LEXICAL_ANCHOR_MIN_SCORE",
    "_as_utc",
    "_compute_idf_map",
    "_contains_forbidden_value",
    "_cosine_similarity",
    "_expand_query_tokens",
    "_has_specific_query_tokens",
    "_is_boilerplate_token",
    "_keyword_relevance",
    "_meaningful_tokens",
    "_raw_meaningful_tokens",
    "_sanitize_table_payload",
    "_score_keyword_components",
    "_strip_pending_fields_from_text",
]


class KnowledgeReadService:
    """DES-03 read-only query interface enforcing #74 §2.2 visibility & BR-09 isolation."""

    def __init__(
        self,
        db: Session,
        model_gateway: ModelGateway | None = None,
        embedding_dim: int = 1536,
        ram_index: RAMHybridIndex | None = None,
    ) -> None:
        self._db = db
        self._model_gateway: ModelGateway = model_gateway or MockModelGateway(embedding_dim)
        self._ram_index: RAMHybridIndex = ram_index or RAM_HYBRID_INDEX

    def _collect_forbidden_values(
        self,
        entry: KnowledgeEntry,
        current_version: EntryVersion,
    ) -> tuple[list[str], list[str]]:
        pending_set = frozenset(entry.pending_fields or [])
        if not pending_set:
            return [], []

        forbidden: list[str] = []
        confirmed_other: list[str] = []

        current_public = extract_public_structured_fields(current_version.structured_fields)
        for key, value in current_public.items():
            if not isinstance(value, str) or not value.strip():
                continue
            if key in pending_set:
                forbidden.append(value.strip())
            else:
                confirmed_other.append(value.strip())

        pending_versions = self._db.scalars(
            select(EntryVersion).where(
                EntryVersion.entry_id == entry.id,
                EntryVersion.id != current_version.id,
                EntryVersion.review_status == "pending",
            )
        ).all()
        for pending_ver in pending_versions:
            pending_public = extract_public_structured_fields(pending_ver.structured_fields)
            for key in pending_set:
                val = pending_public.get(key)
                if isinstance(val, str) and val.strip() and val.strip() not in forbidden:
                    forbidden.append(val.strip())

        return forbidden, confirmed_other

    def current(self, entry_id: uuid.UUID, scope: ReadScope) -> EntryView | None:
        """Return current published EntryView if visible and non-expired under ReadScope."""
        return self._ram_index.current(self._db, entry_id, scope, now=utcnow())

    def search(
        self,
        query: str,
        scope: ReadScope,
        k: int = 20,
        mode: Literal["hybrid", "keyword_only", "vector_only"] = "hybrid",
    ) -> list[SearchHit]:
        """Hybrid RRF search (1 / (60 + rank)) strictly over published current versions."""
        return self._ram_index.search(
            self._db,
            query,
            scope,
            model_gateway=self._model_gateway,
            k=k,
            mode=mode,
            now=utcnow(),
        )

    def read(self, chunk_ids: list[uuid.UUID], scope: ReadScope) -> list[Evidence]:
        """Re-validate chunk visibility/status and return BR-09-filtered Evidence objects."""
        return self._ram_index.read(self._db, chunk_ids, scope, now=utcnow())

    def find_matching_entries(
        self,
        query: str,
        scope: ReadScope,
        limit: int = 5,
    ) -> list[tuple[EntryView, EntryVersion]]:
        """Locate published entries matching query tokens (including pending_fields entries)."""
        return self._ram_index.find_matching_entries(
            self._db,
            query,
            scope,
            limit=limit,
            now=utcnow(),
        )

    def find_expired_entries(
        self,
        query: str,
        scope: ReadScope,
        limit: int = 3,
    ) -> list[tuple[KnowledgeEntry, EntryVersion]]:
        """Locate expired entries visible to scope solely for archived expired_notices."""
        return self._ram_index.find_expired_entries(
            self._db,
            query,
            scope,
            limit=limit,
            now=utcnow(),
        )

    def lookup_help_channel(self, scope: ReadScope) -> str | None:
        """Look up a published official help-channel URL; return None if unconfigured."""
        return self._ram_index.lookup_help_channel(self._db, scope, now=utcnow())

    @staticmethod
    def resolve_source_status(
        entry: KnowledgeEntry,
    ) -> Literal["published", "pending_change", "expired", "withdrawn"]:
        if entry.publish_status == "withdrawn":
            return "withdrawn"
        if entry.publish_status == "expired" or (
            entry.valid_until is not None and _as_utc(entry.valid_until) < utcnow()
        ):
            return "expired"
        if entry.pending_fields:
            return "pending_change"
        return "published"
