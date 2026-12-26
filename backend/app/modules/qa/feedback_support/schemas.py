"""Pydantic schemas for DES-06 answer feedback, correction reports, and consultation tickets."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

ReportType = Literal["time_error", "location_error", "expired", "missing_citation", "other"]
NonBlankDescription = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
NonBlankReply = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class FeedbackUpsertRequest(BaseModel):
    helpful: bool


class FeedbackItem(BaseModel):
    id: uuid.UUID
    answer_id: uuid.UUID
    user_id: uuid.UUID
    helpful: bool
    updated_at: dt.datetime


class CorrectionCreateRequest(BaseModel):
    report_type: ReportType
    description: NonBlankDescription
    entry_ids: list[uuid.UUID] = Field(default_factory=list)


class CorrectionHandleRequest(BaseModel):
    status: Literal["accepted", "rejected"]
    resolution: NonBlankReply


class CorrectionReportItem(BaseModel):
    id: uuid.UUID
    answer_id: uuid.UUID
    reporter_user_id: uuid.UUID
    report_type: str
    description: str
    status: str
    entry_ids: list[uuid.UUID] = Field(default_factory=list)
    handler_user_id: uuid.UUID | None = None
    resolution: str | None = None


class ConsultationCreateRequest(BaseModel):
    note: NonBlankDescription | None = None
    question_summary: str | None = Field(default=None, max_length=1000)


class ConsultationReplyRequest(BaseModel):
    reply_text: NonBlankReply


class ConsultationTicketItem(BaseModel):
    id: uuid.UUID
    turn_id: uuid.UUID
    submitter_user_id: uuid.UUID
    status: str
    question_summary: str
    related_entry_ids: list[str] = Field(default_factory=list)
    handler_user_id: uuid.UUID | None = None
    reply_text: str | None = None
