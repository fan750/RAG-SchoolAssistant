"""DES-06 FastAPI routes for answer feedback, correction reports, and consultation tickets."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.guard import AuthenticatedActor, require_authenticated_actor, require_roles
from app.modules.knowledge.publish.domain import ReadScope
from app.modules.knowledge.publish.read_service import KnowledgeReadService
from app.modules.qa.feedback_support.schemas import (
    ConsultationCreateRequest,
    ConsultationReplyRequest,
    ConsultationTicketItem,
    CorrectionCreateRequest,
    CorrectionHandleRequest,
    CorrectionReportItem,
    FeedbackItem,
    FeedbackUpsertRequest,
)
from app.persistence.database import get_db
from app.persistence.models import (
    AnswerCitation,
    AnswerFeedback,
    AuditLog,
    ConsultationTicket,
    CorrectionReport,
    CorrectionReportEntry,
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    QaAnswer,
    QaConversation,
    QaTurn,
    utcnow,
)

router = APIRouter(tags=["DES-06 Feedback & Support"])
_REQUIRE_KB_ADMIN = require_roles("kb_admin")


def _load_owned_answer(
    db: Session,
    answer_id: uuid.UUID,
    owner_user_id: uuid.UUID,
) -> QaAnswer:
    answer = db.scalar(
        select(QaAnswer)
        .join(QaTurn, QaTurn.id == QaAnswer.turn_id)
        .join(QaConversation, QaConversation.id == QaTurn.conversation_id)
        .where(
            QaAnswer.id == answer_id,
            QaConversation.owner_user_id == owner_user_id,
            QaConversation.deleted_at.is_(None),
        )
    )
    if answer is None:
        raise AppError(404, "ANSWER_NOT_FOUND", "目标回答不存在")
    return answer


def _load_owned_turn(
    db: Session,
    turn_id: uuid.UUID,
    owner_user_id: uuid.UUID,
) -> tuple[QaTurn, QaConversation]:
    row = db.execute(
        select(QaTurn, QaConversation)
        .join(QaConversation, QaConversation.id == QaTurn.conversation_id)
        .where(
            QaTurn.id == turn_id,
            QaConversation.owner_user_id == owner_user_id,
            QaConversation.deleted_at.is_(None),
        )
    ).first()
    if row is None:
        raise AppError(404, "TURN_NOT_FOUND", "目标问答轮次不存在")
    return row[0], row[1]


def _to_correction_item(db: Session, report: CorrectionReport) -> CorrectionReportItem:
    entry_ids = list(
        db.scalars(
            select(CorrectionReportEntry.entry_id).where(
                CorrectionReportEntry.correction_id == report.id
            )
        ).all()
    )
    return CorrectionReportItem(
        id=report.id,
        answer_id=report.answer_id,
        reporter_user_id=report.reporter_user_id,
        report_type=report.report_type,
        description=report.description,
        status=report.status,
        entry_ids=entry_ids,
        handler_user_id=report.handler_user_id,
        resolution=report.resolution,
    )


def _to_consultation_item(db: Session, ticket: ConsultationTicket) -> ConsultationTicketItem:
    turn = db.get(QaTurn, ticket.turn_id)
    summary = turn.sanitized_question if turn is not None else ""
    return ConsultationTicketItem(
        id=ticket.id,
        turn_id=ticket.turn_id,
        submitter_user_id=ticket.submitter_user_id,
        status=ticket.status,
        question_summary=summary,
        related_entry_ids=list(ticket.related_entry_ids or []),
        handler_user_id=ticket.handler_user_id,
        reply_text=ticket.reply_text,
    )


@router.put("/api/v1/answers/{answer_id}/feedback", response_model=FeedbackItem)
def upsert_answer_feedback(
    answer_id: uuid.UUID,
    payload: FeedbackUpsertRequest,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> FeedbackItem:
    _load_owned_answer(db, answer_id, actor.user_id)
    existing = db.scalar(
        select(AnswerFeedback).where(
            AnswerFeedback.answer_id == answer_id,
            AnswerFeedback.user_id == actor.user_id,
        )
    )
    now = utcnow()
    if existing is not None:
        existing.helpful = payload.helpful
        existing.updated_at = now
        feedback = existing
    else:
        feedback = AnswerFeedback(
            answer_id=answer_id,
            user_id=actor.user_id,
            helpful=payload.helpful,
            updated_at=now,
        )
        db.add(feedback)

    db.commit()
    db.refresh(feedback)
    return FeedbackItem(
        id=feedback.id,
        answer_id=feedback.answer_id,
        user_id=feedback.user_id,
        helpful=feedback.helpful,
        updated_at=feedback.updated_at,
    )


@router.post(
    "/api/v1/answers/{answer_id}/corrections",
    response_model=CorrectionReportItem,
    status_code=201,
)
def create_correction_report(
    answer_id: uuid.UUID,
    payload: CorrectionCreateRequest,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> CorrectionReportItem:
    _load_owned_answer(db, answer_id, actor.user_id)

    report = CorrectionReport(
        answer_id=answer_id,
        reporter_user_id=actor.user_id,
        report_type=payload.report_type,
        description=payload.description,
        status="pending",
    )
    db.add(report)
    db.flush()

    candidate_entry_ids: set[uuid.UUID] = set(payload.entry_ids)
    if not candidate_entry_ids:
        cited_entries = db.scalars(
            select(EntryVersion.entry_id)
            .join(DocumentChunk, DocumentChunk.version_id == EntryVersion.id)
            .join(AnswerCitation, AnswerCitation.chunk_id == DocumentChunk.id)
            .where(AnswerCitation.answer_id == answer_id)
        ).all()
        candidate_entry_ids.update(cited_entries)

    for eid in sorted(candidate_entry_ids, key=str):
        if db.get(KnowledgeEntry, eid) is not None:
            db.add(CorrectionReportEntry(correction_id=report.id, entry_id=eid))

    db.commit()
    return _to_correction_item(db, report)


@router.get("/api/v1/admin/corrections", response_model=list[CorrectionReportItem])
def admin_list_correction_reports(
    status: str | None = Query(default=None),
    _actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> list[CorrectionReportItem]:
    stmt = select(CorrectionReport)
    if status:
        stmt = stmt.where(CorrectionReport.status == status)
    rows = db.scalars(stmt).all()
    return [_to_correction_item(db, row) for row in rows]


@router.patch(
    "/api/v1/admin/corrections/{correction_id}",
    response_model=CorrectionReportItem,
)
def admin_handle_correction_report(
    correction_id: uuid.UUID,
    payload: CorrectionHandleRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> CorrectionReportItem:
    report = db.get(CorrectionReport, correction_id)
    if report is None:
        raise AppError(404, "CORRECTION_NOT_FOUND", "纠错单不存在")

    report.status = payload.status
    report.resolution = payload.resolution
    report.handler_user_id = actor.user_id
    db.add(
        AuditLog(
            actor_user_id=actor.user_id,
            target_type="correction_report",
            target_id=str(report.id),
            action="handle_correction",
            summary_json={"status": payload.status},
            created_at=utcnow(),
        )
    )
    db.commit()
    return _to_correction_item(db, report)


@router.post(
    "/api/v1/turns/{turn_id}/consultations",
    response_model=ConsultationTicketItem,
    status_code=201,
)
def create_consultation_ticket(
    turn_id: uuid.UUID,
    payload: ConsultationCreateRequest | None = None,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> ConsultationTicketItem:
    turn, conv = _load_owned_turn(db, turn_id, actor.user_id)

    allowed_vis = (
        frozenset({"public", "campus_only", "internal"})
        if actor.roles.intersection({"kb_admin", "sys_admin"})
        else frozenset({"public", "campus_only"})
    )
    read_service = KnowledgeReadService(db)
    query_text = (
        (payload.note or payload.question_summary or turn.sanitized_question)
        if payload is not None
        else turn.sanitized_question
    )
    matched = read_service.find_matching_entries(
        query_text,
        ReadScope(
            actor_user_id=actor.user_id,
            allowed_visibility=allowed_vis,
            scene_filter=conv.scene_filter,
        ),
        limit=3,
    )
    related_ids = [str(view.entry_id) for view, _ in matched]

    ticket = ConsultationTicket(
        turn_id=turn.id,
        submitter_user_id=actor.user_id,
        status="open",
        related_entry_ids=related_ids,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return _to_consultation_item(db, ticket)


@router.get("/api/v1/consultations", response_model=list[ConsultationTicketItem])
def list_my_consultations(
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> list[ConsultationTicketItem]:
    rows = db.scalars(
        select(ConsultationTicket).where(ConsultationTicket.submitter_user_id == actor.user_id)
    ).all()
    return [_to_consultation_item(db, row) for row in rows]


@router.patch(
    "/api/v1/admin/consultations/{ticket_id}",
    response_model=ConsultationTicketItem,
)
def admin_reply_consultation_ticket(
    ticket_id: uuid.UUID,
    payload: ConsultationReplyRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_KB_ADMIN),
    db: Session = Depends(get_db),
) -> ConsultationTicketItem:
    ticket = db.get(ConsultationTicket, ticket_id)
    if ticket is None:
        raise AppError(404, "CONSULTATION_NOT_FOUND", "咨询工单不存在")

    ticket.reply_text = payload.reply_text
    ticket.handler_user_id = actor.user_id
    ticket.status = "replied"
    db.add(
        AuditLog(
            actor_user_id=actor.user_id,
            target_type="consultation_ticket",
            target_id=str(ticket.id),
            action="reply_consultation",
            summary_json={"status": "replied"},
            created_at=utcnow(),
        )
    )
    db.commit()
    return _to_consultation_item(db, ticket)
