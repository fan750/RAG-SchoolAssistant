"""Pure five-outcome classifier enforcing the exact #74 §4.3 / BR-07 truth table."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

ResultType = Literal[
    "complete",
    "partial_missing",
    "partial_pending_change",
    "pending_only",
    "refused",
]


def classify_turn_result(
    asked_keys: Iterable[str],
    confirmed_keys: Iterable[str],
    pending_keys: Iterable[str],
) -> ResultType:
    """Classify a QA turn into one of five mutually exclusive result types (#74 §4.3).

    Pending keys take precedence over confirmed keys for the same item so a pending change
    can never be surfaced as a confirmed fact. An empty asked set falls back to `refused`
    so it is never misclassified as `complete`.
    """
    q_set = frozenset(asked_keys)
    if not q_set:
        return "refused"

    p_set = frozenset(pending_keys) & q_set
    f_set = (frozenset(confirmed_keys) & q_set) - p_set
    u_set = q_set - (f_set | p_set)

    has_f = bool(f_set)
    has_p = bool(p_set)
    has_u = bool(u_set)

    if has_f and not has_p and not has_u:
        return "complete"
    if has_f and not has_p and has_u:
        return "partial_missing"
    if has_f and has_p:
        return "partial_pending_change"
    if not has_f and has_p:
        return "pending_only"
    return "refused"
