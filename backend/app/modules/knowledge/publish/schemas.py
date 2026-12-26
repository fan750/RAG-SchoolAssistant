"""Pydantic API schemas for DES-03 knowledge review, retry-index, and withdrawal."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChunkPreviewItem(BaseModel):
    chunk_index: int = Field(ge=0)
    chunk_text: str
    locator: str | None = None
    table_payload: dict[str, Any] | None = None


class VersionDiffSummary(BaseModel):
    current_version_id: uuid.UUID | None = None
    changed_fields: list[str] = Field(default_factory=list)
    added_chunks_count: int = Field(default=0, ge=0)
    removed_chunks_count: int = Field(default=0, ge=0)


class EntryVersionDetail(BaseModel):
    version_id: uuid.UUID
    entry_id: uuid.UUID
    version_no: int
    title: str
    publisher_unit: str | None = None
    review_status: Literal["pending", "approved", "rejected"]
    index_status: Literal["pending", "indexed", "failed"]
    source_url: str
    structured_fields: dict[str, Any] = Field(default_factory=dict)
    low_confidence_fields: list[str] = Field(default_factory=list)
    snapshot_uris: list[str] = Field(default_factory=list)
    source_published_at: dt.datetime | None = None
    chunk_previews: list[ChunkPreviewItem] = Field(default_factory=list)
    diff_summary: VersionDiffSummary | None = None


class VersionReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = None
    confirmed_fields: dict[str, Any] | None = None


class WithdrawEntryResponse(BaseModel):
    entry_id: uuid.UUID
    publish_status: Literal["withdrawn"]
