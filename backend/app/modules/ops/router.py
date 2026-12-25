"""DES-08 FastAPI routes for quality metrics, 3-mode RAG evaluation, and moderation."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from app.modules.auth.guard import AuthenticatedActor, require_roles
from app.modules.ops.service import (
    DEFAULT_DATASET_VERSION,
    ModerationResolutionStatus,
    RetrievalMode,
    compare_eval_runs,
    compute_quality_metrics,
    execute_eval_run,
    list_eval_datasets,
    list_eval_runs,
    list_moderation_tickets,
    resolve_moderation_ticket,
    seed_eval_dataset,
)
from app.persistence.database import get_db

router = APIRouter(tags=["DES-08 Operations, Eval & Moderation"])
_REQUIRE_ADMIN = require_roles("kb_admin", "sys_admin")

RetrievalModeInput = Literal["keyword", "vector", "hybrid", "keyword_only", "vector_only"]
ModerationStatusInput = Literal[
    "approved",
    "blocked",
    "resolved",
    "approved_release",
    "confirmed_block",
]


def _normalize_retrieval_mode(raw: RetrievalModeInput) -> RetrievalMode:
    if raw in ("keyword", "keyword_only"):
        return "keyword"
    if raw in ("vector", "vector_only"):
        return "vector"
    return "hybrid"


def _normalize_moderation_status(raw: ModerationStatusInput) -> ModerationResolutionStatus:
    if raw in ("approved", "approved_release"):
        return "approved"
    if raw in ("blocked", "confirmed_block"):
        return "blocked"
    return "resolved"


class EvalSeedRequest(BaseModel):
    dataset_version: str = DEFAULT_DATASET_VERSION


class EvalRunCreateRequest(BaseModel):
    dataset_version: str = DEFAULT_DATASET_VERSION
    retrieval_mode: RetrievalModeInput | None = None
    modes: list[RetrievalModeInput] | None = Field(default=None, min_length=1, max_length=3)


class ModerationResolveRequest(BaseModel):
    status: ModerationStatusInput
    resolution: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    ]


@router.get("/api/v1/admin/metrics/quality")
def admin_get_quality_metrics(
    period_type: Literal["daily", "weekly"] | None = Query(default=None),
    period: Literal["daily", "weekly"] | None = Query(default=None),
    scene: str | None = Query(default=None),
    _actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved_period: Literal["daily", "weekly"] = period_type or period or "daily"
    return compute_quality_metrics(db, period_type=resolved_period, scene=scene)


@router.get("/api/v1/admin/eval/datasets")
def admin_list_eval_datasets(
    _actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_eval_datasets(db)


@router.post("/api/v1/admin/eval/datasets/seed")
def admin_seed_eval_dataset(
    payload: EvalSeedRequest | None = None,
    _actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    version = payload.dataset_version if payload is not None else DEFAULT_DATASET_VERSION
    return seed_eval_dataset(db, dataset_version=version)


@router.post("/api/v1/admin/eval/runs")
def admin_execute_eval_runs(
    payload: EvalRunCreateRequest | None = None,
    actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    version = payload.dataset_version if payload is not None else DEFAULT_DATASET_VERSION
    raw_modes: list[RetrievalModeInput]
    if payload is not None and payload.modes:
        raw_modes = list(payload.modes)
    elif payload is not None and payload.retrieval_mode is not None:
        raw_modes = [payload.retrieval_mode]
    else:
        raw_modes = ["hybrid"]

    ordered_modes: list[RetrievalMode] = []
    for item in raw_modes:
        normalized = _normalize_retrieval_mode(item)
        if normalized not in ordered_modes:
            ordered_modes.append(normalized)

    runs = [
        execute_eval_run(
            db,
            actor_user_id=actor.user_id,
            dataset_version=version,
            retrieval_mode=mode,
        )
        for mode in ordered_modes
    ]
    comparison = compare_eval_runs(db, dataset_version=version)
    return {
        "dataset_version": version,
        "runs": runs,
        "comparison": comparison,
    }


@router.get("/api/v1/admin/eval/runs")
def admin_list_eval_runs(
    dataset_version: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    _actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_eval_runs(db, dataset_version=dataset_version, limit=limit)


@router.get("/api/v1/admin/eval/runs/compare")
def admin_compare_eval_runs(
    dataset_version: str = Query(default=DEFAULT_DATASET_VERSION),
    baseline_run_id: uuid.UUID | None = Query(default=None),
    candidate_run_id: uuid.UUID | None = Query(default=None),
    _actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compare_eval_runs(
        db,
        dataset_version=dataset_version,
        baseline_run_id=baseline_run_id,
        candidate_run_id=candidate_run_id,
    )


@router.get("/api/v1/admin/moderation")
def admin_list_moderation_tickets(
    status: str | None = Query(default=None),
    _actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_moderation_tickets(db, status=status)


@router.patch("/api/v1/admin/moderation/{ticket_id}")
def admin_resolve_moderation_ticket(
    ticket_id: uuid.UUID,
    payload: ModerationResolveRequest,
    actor: AuthenticatedActor = Depends(_REQUIRE_ADMIN),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    canonical_status = _normalize_moderation_status(payload.status)
    return resolve_moderation_ticket(
        db,
        ticket_id,
        status=canonical_status,
        resolution=payload.resolution,
        handler_user_id=actor.user_id,
    )
