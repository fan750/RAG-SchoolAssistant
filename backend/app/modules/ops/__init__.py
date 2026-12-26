"""DES-08 Quality metrics dashboard, evaluation datasets/runs, and moderation package."""

from app.modules.ops.router import router
from app.modules.ops.service import (
    compare_eval_runs,
    compute_quality_metrics,
    execute_eval_run,
    list_eval_datasets,
    list_eval_runs,
    list_moderation_tickets,
    resolve_moderation_ticket,
    seed_eval_dataset,
)

__all__ = [
    "compare_eval_runs",
    "compute_quality_metrics",
    "execute_eval_run",
    "list_eval_datasets",
    "list_eval_runs",
    "list_moderation_tickets",
    "resolve_moderation_ticket",
    "router",
    "seed_eval_dataset",
]
