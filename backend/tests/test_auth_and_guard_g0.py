"""DES-01 authentication, GuardG0 RBAC, fixed role enforcement, and audit log tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.persistence.models import AppSession


def test_unauthenticated_me_and_cancelled_callback_return_401(
    client: TestClient,
    db_session: Session,
) -> None:
    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 401
    assert me_resp.json()["code"] == "UNAUTHORIZED"

    cb_resp = client.get(
        "/api/v1/auth/callback",
        params={"error": "access_denied"},
        follow_redirects=False,
    )
    assert cb_resp.status_code == 401
    assert cb_resp.json()["code"] == "OAUTH_CALLBACK_FAILED"
    assert db_session.scalars(select(AppSession)).all() == []


def test_mock_oauth_login_rbac_role_update_and_logout(client: TestClient) -> None:
    login_resp = client.get(
        "/api/v1/auth/login",
        params={"redirect_path": "/chat"},
        follow_redirects=False,
    )
    assert login_resp.status_code == 302
    assert login_resp.headers["location"].startswith("/api/v1/auth/callback?")

    # Login as normal user
    cb_user = client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:2250001:张三:user"},
        follow_redirects=False,
    )
    assert cb_user.status_code == 302
    assert "campus_session" in cb_user.cookies

    me_user = client.get("/api/v1/auth/me")
    assert me_user.status_code == 200
    profile = me_user.json()
    assert profile["display_name"] == "张三"
    assert profile["roles"] == ["user"]
    assert "2250001" not in str(profile)
    target_user_id = profile["user_id"]

    # Normal user cannot call sys_admin endpoint -> 403
    forbidden = client.get("/api/v1/admin/audit-logs")
    assert forbidden.status_code == 403

    # Switch to sys_admin session
    cb_admin = client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:admin01:系统管理员:sys_admin"},
        follow_redirects=False,
    )
    assert cb_admin.status_code == 302

    # Custom role code is rejected with 400 (AC-03c)
    bad_role = client.put(
        f"/api/v1/admin/users/{target_user_id}/roles",
        json={"roles": ["super_hacker"]},
    )
    assert bad_role.status_code == 400
    assert bad_role.json()["code"] == "INVALID_ROLE_CODE"

    # Valid fixed role update succeeds and writes audit_logs
    updated = client.put(
        f"/api/v1/admin/users/{target_user_id}/roles",
        json={"roles": ["user", "kb_admin"]},
    )
    assert updated.status_code == 200
    assert updated.json()["roles"] == ["kb_admin", "user"]

    audits = client.get("/api/v1/admin/audit-logs")
    assert audits.status_code == 200
    assert len(audits.json()) == 1
    assert audits.json()[0]["action"] == "update_roles"

    # Logout revokes session
    logout_resp = client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
