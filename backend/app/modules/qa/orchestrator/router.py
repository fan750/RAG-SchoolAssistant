"""DES-05 conversation CRUD enforcing BR-08 / AC-04b 404 ownership isolation."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.guard import AuthenticatedActor, require_authenticated_actor
from app.persistence.database import get_db
from app.persistence.models import AuditLog, QaConversation, QaTurn, utcnow

router = APIRouter(tags=["DES-05 QA Orchestrator"])

SceneCode = Literal["lecture", "competition", "venue", "daily", "guide", "notice"]


class ConversationCreateRequest(BaseModel):
    scene_filter: SceneCode | None = None


class ConversationPatchRequest(BaseModel):
    scene_filter: SceneCode | None = None


class ConversationSummary(BaseModel):
    id: uuid.UUID
    scene_filter: SceneCode | None = None
    created_at: dt.datetime
    title: str | None = None


def _load_owned_conversation(
    db: Session,
    conversation_id: uuid.UUID,
    owner_user_id: uuid.UUID,
) -> QaConversation:
    conv = db.scalar(
        select(QaConversation).where(
            QaConversation.id == conversation_id,
            QaConversation.owner_user_id == owner_user_id,
            QaConversation.deleted_at.is_(None),
        )
    )
    if conv is None:
        raise AppError(404, "CONVERSATION_NOT_FOUND", "问答会话不存在")
    return conv


def _to_summary(conv: QaConversation, title: str | None = None) -> ConversationSummary:
    scene: SceneCode | None = (
        conv.scene_filter  # type: ignore[assignment]
        if conv.scene_filter in ("lecture", "competition", "venue", "daily", "guide", "notice")
        else None
    )
    created_at = conv.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=dt.UTC)
    return ConversationSummary(
        id=conv.id,
        scene_filter=scene,
        created_at=created_at,
        title=title,
    )


@router.get("/api/v1/conversations", response_model=list[ConversationSummary])
def list_conversations(
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> list[ConversationSummary]:
    rows = db.execute(
        select(QaConversation, func.substr(QaTurn.sanitized_question, 1, 60))
        .outerjoin(
            QaTurn,
            and_(QaTurn.conversation_id == QaConversation.id, QaTurn.turn_index == 1),
        )
        .where(
            QaConversation.owner_user_id == actor.user_id,
            QaConversation.deleted_at.is_(None),
        )
        .order_by(QaConversation.created_at.desc())
    ).all()
    return [_to_summary(conv, title) for conv, title in rows]


@router.post("/api/v1/conversations", response_model=ConversationSummary, status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conv = QaConversation(
        owner_user_id=actor.user_id,
        scene_filter=payload.scene_filter,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return _to_summary(conv)


@router.get("/api/v1/conversations/{conversation_id}", response_model=ConversationSummary)
def get_conversation(
    conversation_id: uuid.UUID,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conv = _load_owned_conversation(db, conversation_id, actor.user_id)
    return _to_summary(conv)


@router.patch("/api/v1/conversations/{conversation_id}", response_model=ConversationSummary)
def update_conversation_filter(
    conversation_id: uuid.UUID,
    payload: ConversationPatchRequest,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conv = _load_owned_conversation(db, conversation_id, actor.user_id)
    conv.scene_filter = payload.scene_filter
    db.commit()
    db.refresh(conv)
    return _to_summary(conv)


@router.delete("/api/v1/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> Response:
    conv = _load_owned_conversation(db, conversation_id, actor.user_id)
    conv.deleted_at = utcnow()
    db.add(
        AuditLog(
            actor_user_id=actor.user_id,
            target_type="qa_conversation",
            target_id=str(conv.id),
            action="delete_conversation",
            summary_json={"soft_deleted": True},
        )
    )
    db.commit()
    return Response(status_code=204)
