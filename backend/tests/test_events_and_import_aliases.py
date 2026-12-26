"""Regression tests for verifier findings: import body_text/raw_text alias and DES-07 events."""

from __future__ import annotations

import datetime as dt

from fastapi.testclient import TestClient

from app.persistence.models import utcnow


def test_import_preserves_body_text_via_body_text_and_raw_text_alias(client: TestClient) -> None:
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:kbadmin1:知识管理员:kb_admin"},
        follow_redirects=False,
    )

    body_paragraph = "这是一段完整的讲座正文，主讲人为张教授，介绍可信校园系统。"
    resp = client.post(
        "/api/v1/admin/imports",
        json={
            "items": [
                {
                    "file_name": "lecture-alias.md",
                    "title": "别名字段导入测试",
                    "scene": "lecture",
                    "source_url": "https://news.tongji.edu.cn/test/alias-import",
                    "raw_text": body_paragraph,
                    "has_text_layer": True,
                    "structured_fields": {"time": "周五 14:00", "location": "衷和楼"},
                }
            ]
        },
    )
    assert resp.status_code == 202
    task = resp.json()[0]
    assert task["status"] == "parsed"

    detail = client.get(f"/api/v1/admin/entries/{task['entry_id']}/versions/{task['version_id']}")
    assert detail.status_code == 200
    chunk_texts = [c["chunk_text"] for c in detail.json()["chunk_previews"]]
    assert any(body_paragraph in text for text in chunk_texts)


def test_organizer_can_publish_event_and_validates_window_and_rbac(client: TestClient) -> None:
    now = utcnow()
    starts = (now + dt.timedelta(days=1)).isoformat()
    valid_until = (now + dt.timedelta(days=3)).isoformat()
    earlier = (now - dt.timedelta(days=1)).isoformat()

    # Plain user gets 403
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:plain01:普通同学:user"},
        follow_redirects=False,
    )
    forbidden = client.post(
        "/api/v1/events",
        json={
            "title": "无权限活动",
            "event_type": "lecture",
            "starts_at": starts,
            "valid_until": valid_until,
            "location_text": "济事楼",
            "body_text": "正文说明",
        },
    )
    assert forbidden.status_code == 403

    # Organizer succeeds (201) and rejects invalid window (422)
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:org01:社团组织者:user,organizer"},
        follow_redirects=False,
    )
    bad_window = client.post(
        "/api/v1/events",
        json={
            "title": "错误有效期活动",
            "event_type": "lecture",
            "starts_at": starts,
            "valid_until": earlier,
            "location_text": "济事楼 417",
            "body_text": "有效期早于开始时间测试",
        },
    )
    assert bad_window.status_code == 422

    created = client.post(
        "/api/v1/events",
        json={
            "title": "同济开源社技术分享会",
            "event_type": "lecture",
            "starts_at": starts,
            "valid_until": valid_until,
            "location_text": "四平路校区衷和楼 201",
            "body_text": "欢迎对开源软件工程感兴趣的同学参加本次技术分享会。",
        },
    )
    assert created.status_code == 201
    event_data = created.json()
    assert event_data["title"] == "同济开源社技术分享会"

    listed = client.get("/api/v1/events")
    assert listed.status_code == 200
    assert any(item["event_id"] == event_data["event_id"] for item in listed.json())

    public_entries = client.get("/api/v1/public/entries", params={"scene": "lecture"})
    assert public_entries.status_code == 200
    assert any(
        card["entry_id"] == event_data["knowledge_entry_id"]
        and card["confirmed_location"] == "四平路校区衷和楼 201"
        for card in public_entries.json()
    )
