"""DES-04 public projection (BR-09) and DES-05 conversation 404 isolation (BR-08) tests."""

from __future__ import annotations

import datetime as dt
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.persistence.models import EntryVersion, KnowledgeEntry, QaTurn, utcnow


def test_public_portal_hides_pending_location_and_blocks_non_public(
    client: TestClient,
    db_session: Session,
) -> None:
    future = utcnow() + dt.timedelta(days=5)

    # Pending location change (v1 had A, v2 pending B): confirmed_location MUST be None
    entry_pending = KnowledgeEntry(
        source_url="https://news.tongji.edu.cn/lectures/1",
        scene="lecture",
        visibility="public",
        publish_status="published",
        pending_fields=["location"],
        valid_until=future,
    )
    db_session.add(entry_pending)
    db_session.flush()
    v1 = EntryVersion(
        entry_id=entry_pending.id,
        version_no=1,
        content_fingerprint="1" * 64,
        title="周五学术讲座",
        review_status="approved",
        index_status="indexed",
        structured_fields={"time": "周五 14:00", "location": "旧地点 A"},
    )
    db_session.add(v1)
    db_session.flush()
    entry_pending.current_version_id = v1.id

    # Campus-only entry must return 403 to visitors on detail endpoint and be omitted from list
    entry_private = KnowledgeEntry(
        source_url="https://internal.tongji.edu.cn/notice/2",
        scene="notice",
        visibility="campus_only",
        publish_status="published",
        pending_fields=[],
        valid_until=future,
    )
    db_session.add(entry_private)
    db_session.flush()
    v_priv = EntryVersion(
        entry_id=entry_private.id,
        version_no=1,
        content_fingerprint="2" * 64,
        title="仅校内可见通知",
        review_status="approved",
        index_status="indexed",
        structured_fields={"time": "周一 09:00", "location": "行政楼"},
    )
    db_session.add(v_priv)
    db_session.flush()
    entry_private.current_version_id = v_priv.id
    db_session.commit()

    list_resp = client.get("/api/v1/public/entries")
    assert list_resp.status_code == 200
    cards = list_resp.json()
    assert len(cards) == 1
    card = cards[0]
    assert card["entry_id"] == str(entry_pending.id)
    assert card["display_status"] == "pending_change"
    assert card["confirmed_time"] == "周五 14:00"
    assert card["confirmed_location"] is None
    assert card["pending_notice"] == "公告有更新，地点待核实"

    priv_resp = client.get(f"/api/v1/public/entries/{entry_private.id}")
    assert priv_resp.status_code == 403


def test_conversation_ownership_isolation_returns_404_not_403(client: TestClient) -> None:
    # User A logs in and creates a conversation
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:userA:用户甲:user"},
        follow_redirects=False,
    )
    create_resp = client.post("/api/v1/conversations", json={"scene_filter": "lecture"})
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["id"]

    # User B logs in and tries to GET / PATCH / DELETE User A's conversation -> all 404
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:userB:用户乙:user"},
        follow_redirects=False,
    )
    assert client.get(f"/api/v1/conversations/{conv_id}").status_code == 404
    assert (
        client.patch(f"/api/v1/conversations/{conv_id}", json={"scene_filter": None}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/conversations/{conv_id}").status_code == 404

    # User A logs back in, clears filter, and soft-deletes -> subsequent GET returns 404
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:userA:用户甲:user"},
        follow_redirects=False,
    )
    patched = client.patch(f"/api/v1/conversations/{conv_id}", json={"scene_filter": None})
    assert patched.status_code == 200
    assert patched.json()["scene_filter"] is None

    deleted = client.delete(f"/api/v1/conversations/{conv_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/conversations/{conv_id}").status_code == 404


def test_history_summarizes_the_first_sanitized_question_for_its_owner(
    client: TestClient, db_session: Session
) -> None:
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:history-owner:同学:user"},
        follow_redirects=False,
    )
    target = client.post("/api/v1/conversations", json={}).json()["id"]
    blank = client.post("/api/v1/conversations", json={}).json()["id"]
    title = "[REDACTED_ID] 补选截止日期？"
    for index, text in enumerate((title, "有什么限制？"), start=1):
        db_session.add(
            QaTurn(
                conversation_id=uuid.UUID(target),
                turn_index=index,
                sanitized_question=text,
                verification_status="completed",
            )
        )
    db_session.commit()
    rows = client.get("/api/v1/conversations").json()
    assert [(r["id"], r["title"]) for r in rows] == [(blank, None), (target, title)]
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:other-student:另一位同学:user"},
        follow_redirects=False,
    )
    assert client.get("/api/v1/conversations").json() == []
