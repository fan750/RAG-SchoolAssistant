"""Pydantic schemas for DES-02 knowledge source sync and batch imports."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, Field, StringConstraints

SceneCode = Literal["lecture", "competition", "venue", "daily", "guide", "notice"]
VisibilityCode = Literal["public", "campus_only", "internal"]
ImportStatusCode = Literal["pending", "parsed", "duplicate", "needs_manual", "failed"]

NonBlankStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NonBlankName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]
NonBlankTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]


class CrawlSourceCreate(BaseModel):
    name: NonBlankName
    list_url: NonBlankStr
    interval_minutes: int = Field(default=60, ge=15)
    request_delay_ms: int = Field(default=1000, ge=1000)


class CrawlSourceUpdate(BaseModel):
    name: NonBlankName | None = None
    list_url: NonBlankStr | None = None
    interval_minutes: int | None = Field(default=None, ge=15)
    request_delay_ms: int | None = Field(default=None, ge=1000)


class CrawlSourceItem(BaseModel):
    id: uuid.UUID
    name: str
    list_url: str
    interval_minutes: int
    request_delay_ms: int
    last_succeeded_at: dt.datetime | None = None
    consecutive_failures: int = 0


class IngestNoticeItem(BaseModel):
    source_url: NonBlankStr
    title: NonBlankTitle
    scene: SceneCode = "notice"
    visibility: VisibilityCode = "public"
    body_text: str = Field(
        default="",
        validation_alias=AliasChoices("body_text", "raw_text", "content"),
    )
    publisher_unit: str | None = Field(default=None, max_length=128)
    source_published_at: dt.datetime | None = None
    valid_until: dt.datetime | None = None
    structured_fields: dict[str, Any] = Field(default_factory=dict)
    media_type: str = "text/html"
    poster_fields: dict[str, Any] | None = None
    poster_confidences: dict[str, float] | None = None
    poster_image_uri: str | None = None


class CrawlSyncRequest(BaseModel):
    items: list[IngestNoticeItem] = Field(default_factory=list)


class SyncItemOutcome(BaseModel):
    entry_id: uuid.UUID
    version_id: uuid.UUID
    version_no: int
    outcome: Literal["created", "updated", "duplicate"]
    pending_fields: list[str] = Field(default_factory=list)
    low_confidence_fields: list[str] = Field(default_factory=list)


class CrawlSyncResponse(BaseModel):
    crawl_run_id: uuid.UUID
    status: Literal["processing", "succeeded", "failed"]
    created_count: int = 0
    updated_count: int = 0
    duplicate_count: int = 0
    items: list[SyncItemOutcome] = Field(default_factory=list)


class ImportDocumentItem(BaseModel):
    file_name: NonBlankTitle
    source_url: str | None = None
    title: str | None = Field(default=None, max_length=255)
    scene: SceneCode = "notice"
    visibility: VisibilityCode = "public"
    media_type: str = "text/markdown"
    body_text: str = Field(
        default="",
        validation_alias=AliasChoices("body_text", "raw_text", "content"),
    )
    has_text_layer: bool = True
    publisher_unit: str | None = Field(default=None, max_length=128)
    source_published_at: dt.datetime | None = None
    valid_until: dt.datetime | None = None
    structured_fields: dict[str, Any] = Field(default_factory=dict)
    poster_fields: dict[str, Any] | None = None
    poster_confidences: dict[str, float] | None = None
    poster_image_uri: str | None = None


class ImportBatchRequest(BaseModel):
    items: list[ImportDocumentItem] = Field(min_length=1)


class ImportTaskItem(BaseModel):
    id: uuid.UUID
    file_name: str
    content_hash: str
    status: ImportStatusCode
    version_id: uuid.UUID | None = None
    entry_id: uuid.UUID | None = None
    failure_reason: str | None = None
    low_confidence_fields: list[str] = Field(default_factory=list)
