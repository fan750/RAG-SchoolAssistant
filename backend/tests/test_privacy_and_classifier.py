"""Pure unit tests for UNF-04 PII sanitization and #74 §4.3 five-outcome classifier."""

from __future__ import annotations

import pytest

from app.core.privacy import hash_campus_uid, sanitize_question
from app.modules.qa.orchestrator.classifier import ResultType, classify_turn_result


def test_sanitize_question_redacts_phone_and_student_id() -> None:
    res = sanitize_question("我学号 22512345 手机 13812345678，请问周五讲座几点？")
    assert res.pii_sanitized_warning is True
    assert "22512345" not in res.sanitized_text
    assert "13812345678" not in res.sanitized_text
    assert "[REDACTED_ID]" in res.sanitized_text
    assert "[REDACTED_PHONE]" in res.sanitized_text


def test_sanitize_question_keeps_clean_question_untouched() -> None:
    res = sanitize_question("周五下午 14:00 的学术讲座在哪栋楼？")
    assert res.pii_sanitized_warning is False
    assert res.sanitized_text == "周五下午 14:00 的学术讲座在哪栋楼？"


def test_hash_campus_uid_is_deterministic_and_non_plaintext() -> None:
    digest = hash_campus_uid("22512345", "salt-value")
    assert digest == hash_campus_uid(" 22512345 ", "salt-value")
    assert "22512345" not in digest
    assert len(digest) == 64


@pytest.mark.parametrize(
    ("asked", "confirmed", "pending", "expected"),
    [
        (["time", "location"], ["time", "location"], [], "complete"),
        (["time", "location"], ["time"], [], "partial_missing"),
        (["time", "location"], ["time"], ["location"], "partial_pending_change"),
        (["time", "location"], ["time", "location"], ["location"], "partial_pending_change"),
        (["location"], [], ["location"], "pending_only"),
        (["time", "location"], [], ["location"], "pending_only"),
        (["time", "location"], [], [], "refused"),
        ([], [], [], "refused"),
    ],
)
def test_classify_turn_result_truth_table(
    asked: list[str],
    confirmed: list[str],
    pending: list[str],
    expected: ResultType,
) -> None:
    assert classify_turn_result(asked, confirmed, pending) == expected
