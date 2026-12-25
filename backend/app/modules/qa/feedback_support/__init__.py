"""DES-06 Answer feedback, correction reports, and consultation tickets package."""

from app.modules.qa.feedback_support.router import router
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

__all__ = [
    "ConsultationCreateRequest",
    "ConsultationReplyRequest",
    "ConsultationTicketItem",
    "CorrectionCreateRequest",
    "CorrectionHandleRequest",
    "CorrectionReportItem",
    "FeedbackItem",
    "FeedbackUpsertRequest",
    "router",
]
