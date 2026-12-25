"""Idempotent seed data for the 5 fixed SRS §2.2 roles."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.persistence.models import Role

FIXED_ROLES: tuple[tuple[str, str, dict[str, list[str]]], ...] = (
    ("visitor", "访客", {"scopes": ["public:read"]}),
    (
        "user",
        "普通用户",
        {"scopes": ["public:read", "qa:ask", "qa:history", "feedback:write", "events:subscribe"]},
    ),
    (
        "organizer",
        "活动组织者",
        {"scopes": ["public:read", "qa:ask", "events:publish", "events:manage_own"]},
    ),
    (
        "kb_admin",
        "知识库管理员",
        {
            "scopes": [
                "public:read",
                "knowledge:ingest",
                "knowledge:review",
                "knowledge:withdraw",
                "support:handle",
                "ops:read",
            ]
        },
    ),
    (
        "sys_admin",
        "系统管理员",
        {"scopes": ["rbac:manage", "audit:read", "ops:read", "eval:manage"]},
    ),
)


def seed_fixed_roles(session: Session) -> int:
    """Insert missing fixed roles idempotently and return the count of newly inserted roles."""
    inserted = 0
    for code, name, permissions in FIXED_ROLES:
        existing = session.get(Role, code)
        if existing is None:
            session.add(Role(code=code, name=name, permissions_json=permissions))
            inserted += 1
        else:
            existing.name = name
            existing.permissions_json = permissions
    session.commit()
    return inserted
