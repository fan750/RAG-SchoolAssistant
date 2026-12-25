"""Pure privacy and PII sanitization utilities enforcing UNF-04."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass

_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_CAMPUS_ID_RE = re.compile(r"(?<!\d)\d{7,12}(?!\d)")


@dataclass(frozen=True, slots=True)
class SanitizedQuestion:
    sanitized_text: str
    pii_sanitized_warning: bool


def sanitize_question(raw_question: str) -> SanitizedQuestion:
    """Strip 11-digit mobile phone numbers and 7-12 digit student/staff IDs."""
    warning = False

    def _replace_phone(_match: re.Match[str]) -> str:
        nonlocal warning
        warning = True
        return "[REDACTED_PHONE]"

    def _replace_id(_match: re.Match[str]) -> str:
        nonlocal warning
        warning = True
        return "[REDACTED_ID]"

    cleaned = _PHONE_RE.sub(_replace_phone, raw_question)
    cleaned = _CAMPUS_ID_RE.sub(_replace_id, cleaned)
    return SanitizedQuestion(sanitized_text=cleaned, pii_sanitized_warning=warning)


def hash_campus_uid(raw_campus_uid: str, salt: str) -> str:
    """Compute a deterministic HMAC-SHA256 digest so raw campus IDs never enter DB or logs."""
    return hmac.new(
        salt.encode("utf-8"),
        raw_campus_uid.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
