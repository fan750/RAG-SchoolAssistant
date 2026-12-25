"""Typed internal domain value objects for DES-03 and DES-05 collaboration (#74 §2.1)."""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ReadScope:
    actor_user_id: uuid.UUID | None
    allowed_visibility: frozenset[str]
    scene_filter: str | None = None


@dataclass(frozen=True, slots=True)
class EntryView:
    entry_id: uuid.UUID
    current_version_id: uuid.UUID
    scene: str
    valid_until: dt.datetime | None
    pending_fields: frozenset[str]
    source_url: str


@dataclass(frozen=True, slots=True)
class Evidence:
    entry_id: uuid.UUID
    version_id: uuid.UUID
    chunk_id: uuid.UUID
    chunk_text: str
    locator: str | None
    table_payload: dict[str, Any] | None
    source_title: str
    publisher_unit: str | None
    source_published_at: dt.datetime | None
    valid_until: dt.datetime | None
    source_url: str


@dataclass(frozen=True, slots=True)
class Claim:
    fact_key: str
    statement: str
    candidate_chunk_ids: tuple[uuid.UUID, ...]
