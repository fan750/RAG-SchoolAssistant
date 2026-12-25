"""Tests for DES-07 event detail/update (BR-10), subscriptions, D-3 venue navigation, and UC-10."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import register_error_handlers
from app.modules.auth.router import router as auth_router
from app.modules.events.navigation_and_subs import router as navigation_and_subs_router
from app.modules.events.router import router as events_router
from app.modules.events.service import build_venue_navigation
from app.modules.public_portal.router import router as public_portal_router
from app.persistence.models import (
    DocumentChunk,
    EntryVersion,
    EventSubscription,
    KnowledgeEntry,
    SubscriptionNotification,
    Venue,
    utcnow,
)


def _build_local_events_app() -> FastAPI:
    app = FastAPI(title="DES-07 Events v2 Local Test App")
    register_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(public_portal_router)
    app.include_router(events_router)
    app.include_router(navigation_and_subs_router)
    return app


@pytest.fixture()
def events_app(db_session_factory: sessionmaker[Session]) -> FastAPI:
    _ = db_session_factory
    return _build_local_events_app()


@pytest.fixture()
def events_client(events_app: FastAPI) -> Generator[TestClient, None, None]:
    with TestClient(events_app) as test_client:
        yield test_client


def _login_as(client: TestClient, mock_code: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": mock_code},
        follow_redirects=False,
    )
    assert resp.status_code == 302


def _create_sample_event(
    client: TestClient,
    *,
    title: str = "同济人工智能前沿讲座",
    starts_offset_days: int = 2,
    valid_offset_days: int = 5,
    location_text: str = "四平路校区衷和楼 201",
    body_text: str = "讲座将围绕校园可信 RAG 系统架构与评测实践展开讨论。",
    registration_url: str | None = "https://events.tongji.edu.cn/register/ai-talk",
) -> dict[str, object]:
    now = utcnow()
    starts_at = (now + dt.timedelta(days=starts_offset_days)).isoformat()
    valid_until = (now + dt.timedelta(days=valid_offset_days)).isoformat()
    resp = client.post(
        "/api/v1/events",
        json={
            "title": title,
            "event_type": "lecture",
            "starts_at": starts_at,
            "valid_until": valid_until,
            "location_text": location_text,
            "body_text": body_text,
            "registration_url": registration_url,
        },
    )
    assert resp.status_code == 201
    data: dict[str, object] = resp.json()
    return data


def test_event_detail_update_br10_validation_versioning_and_notifications(
    events_app: FastAPI,
    db_session_factory: sessionmaker[Session],
) -> None:
    with (
        TestClient(events_app) as org1,
        TestClient(events_app) as org2,
        TestClient(events_app) as plain_user,
        TestClient(events_app) as sub_active,
        TestClient(events_app) as sub_cancelled,
        TestClient(events_app) as kb_admin,
        TestClient(events_app) as anon,
    ):
        _login_as(org1, "mock:org_owner:主组织者:user,organizer")
        _login_as(org2, "mock:org_other:其他组织者:user,organizer")
        _login_as(plain_user, "mock:student_plain:普通同学:user")
        _login_as(sub_active, "mock:student_sub1:活跃订阅同学:user")
        _login_as(sub_cancelled, "mock:student_sub2:已退订同学:user")
        _login_as(kb_admin, "mock:kb_admin_01:知识管理员:kb_admin")

        created = _create_sample_event(org1)
        event_id = str(created["event_id"])
        entry_id = uuid.UUID(str(created["knowledge_entry_id"]))

        # Public GET works anonymously and tolerates malformed session cookie without 401
        anon.cookies.set("campus_session", "not-a-valid-uuid")
        public_detail = anon.get(f"/api/v1/events/{event_id}")
        assert public_detail.status_code == 200
        detail_json = public_detail.json()
        assert detail_json["event_id"] == event_id
        assert detail_json["venue_id"] is None
        assert detail_json["body_text"] == "讲座将围绕校园可信 RAG 系统架构与评测实践展开讨论。"
        assert detail_json["subscriber_count"] == 0
        assert detail_json["subscribed_by_me"] is False

        # Missing event returns 404
        assert anon.get(f"/api/v1/events/{uuid.uuid4()}").status_code == 404

        # Two users subscribe; one cancels before update
        assert sub_active.post(f"/api/v1/events/{event_id}/subscriptions").status_code == 201
        assert sub_cancelled.post(f"/api/v1/events/{event_id}/subscriptions").status_code == 201
        assert sub_cancelled.delete(f"/api/v1/events/{event_id}/subscriptions").status_code == 200

        active_view = sub_active.get(f"/api/v1/events/{event_id}")
        assert active_view.status_code == 200
        assert active_view.json()["subscriber_count"] == 1
        assert active_view.json()["subscribed_by_me"] is True

        cancelled_view = sub_cancelled.get(f"/api/v1/events/{event_id}")
        assert cancelled_view.status_code == 200
        assert cancelled_view.json()["subscriber_count"] == 1
        assert cancelled_view.json()["subscribed_by_me"] is False

        # Plain user gets 403 FORBIDDEN
        plain_edit = plain_user.put(
            f"/api/v1/events/{event_id}",
            json={"title": "普通用户非法编辑"},
        )
        assert plain_edit.status_code == 403
        assert plain_edit.json()["code"] == "FORBIDDEN"

        # BR-10: another organizer cannot edit org1's event -> 403 EVENT_FORBIDDEN
        other_org_edit = org2.put(
            f"/api/v1/events/{event_id}",
            json={"title": "他人越权修改标题"},
        )
        assert other_org_edit.status_code == 403
        assert other_org_edit.json()["code"] == "EVENT_FORBIDDEN"

        # Invalid validity window (valid_until < starts_at) -> 422
        now = utcnow()
        invalid_window = org1.put(
            f"/api/v1/events/{event_id}",
            json={
                "starts_at": (now + dt.timedelta(days=4)).isoformat(),
                "valid_until": (now + dt.timedelta(days=2)).isoformat(),
            },
        )
        assert invalid_window.status_code == 422
        assert invalid_window.json()["code"] == "INVALID_VALIDITY_WINDOW"

        # Whitespace-only title rejected (422) and unknown venue_id rejected (404)
        blank_title = org1.put(f"/api/v1/events/{event_id}", json={"title": "   "})
        assert blank_title.status_code == 422
        missing_venue = org1.put(
            f"/api/v1/events/{event_id}",
            json={"venue_id": str(uuid.uuid4())},
        )
        assert missing_venue.status_code == 404

        # Create a venue and update event as owner organizer
        venue_resp = org1.post(
            "/api/v1/venues",
            json={
                "name": "衷和楼报告厅",
                "campus": "四平路校区",
                "address": "上海市杨浦区四平路1239号衷和楼一楼",
                "latitude": 31.283521,
                "longitude": 121.501923,
            },
        )
        assert venue_resp.status_code == 201
        venue_id = venue_resp.json()["venue_id"]

        new_starts = (now + dt.timedelta(days=3)).isoformat()
        new_valid = (now + dt.timedelta(days=7)).isoformat()
        updated_body = "地点已调整至衷和楼报告厅，新增现场答疑与源码演示环节。"
        update_resp = org1.put(
            f"/api/v1/events/{event_id}",
            json={
                "title": "同济人工智能前沿讲座（改期更新）",
                "event_type": "lecture",
                "starts_at": new_starts,
                "valid_until": new_valid,
                "location_text": "四平路校区衷和楼报告厅",
                "body_text": updated_body,
                "venue_id": venue_id,
                "registration_url": "https://events.tongji.edu.cn/register/ai-talk-v2",
            },
        )
        assert update_resp.status_code == 200
        updated = update_resp.json()
        assert updated["title"] == "同济人工智能前沿讲座（改期更新）"
        assert updated["location_text"] == "四平路校区衷和楼报告厅"
        assert updated["body_text"] == updated_body
        assert updated["venue_id"] == venue_id
        assert updated["version_no"] == 2
        assert updated["notified_subscribers"] == 1
        assert updated["subscriber_count"] == 1

        # Verify DB persistence: v2 EntryVersion, rebuilt DocumentChunks, and notifications
        with db_session_factory() as db:
            entry = db.get(KnowledgeEntry, entry_id)
            assert entry is not None
            assert entry.current_version_id is not None
            current_version = db.get(EntryVersion, entry.current_version_id)
            assert current_version is not None
            assert current_version.version_no == 2
            assert current_version.review_status == "approved"
            assert current_version.index_status == "indexed"

            v2_chunks = db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.version_id == current_version.id)
                .order_by(DocumentChunk.chunk_index.asc())
            ).all()
            assert len(v2_chunks) >= 1
            assert any(updated_body in c.chunk_text for c in v2_chunks)
            assert all(c.embedding is not None and len(c.embedding) > 0 for c in v2_chunks)

            subs = db.scalars(
                select(EventSubscription).where(EventSubscription.event_id == uuid.UUID(event_id))
            ).all()
            active_sub_ids = [s.id for s in subs if s.status == "active"]
            cancelled_sub_ids = [s.id for s in subs if s.status == "cancelled"]
            assert len(active_sub_ids) == 1
            assert len(cancelled_sub_ids) == 1

            active_notifs = db.scalars(
                select(SubscriptionNotification).where(
                    SubscriptionNotification.subscription_id == active_sub_ids[0]
                )
            ).all()
            assert len(active_notifs) == 1
            assert active_notifs[0].trigger_reason == "event_updated"
            assert active_notifs[0].delivery_status == "sent"
            assert active_notifs[0].retry_count == 0
            assert active_notifs[0].sent_at is not None

            cancelled_notifs = db.scalars(
                select(SubscriptionNotification).where(
                    SubscriptionNotification.subscription_id == cancelled_sub_ids[0]
                )
            ).all()
            assert cancelled_notifs == []

        # BR-10 allows kb_admin to update another organizer's event (including metadata-only edit)
        admin_update = kb_admin.put(
            f"/api/v1/events/{event_id}",
            json={"location_text": "四平路校区衷和楼大报告厅（主会场）"},
        )
        assert admin_update.status_code == 200
        assert admin_update.json()["version_no"] == 3
        assert admin_update.json()["notified_subscribers"] == 1
        assert admin_update.json()["location_text"] == "四平路校区衷和楼大报告厅（主会场）"

        # Public portal projection immediately reflects updated event location
        public_entries = anon.get("/api/v1/public/entries", params={"scene": "lecture"})
        assert public_entries.status_code == 200
        assert any(
            card["entry_id"] == str(entry_id)
            and card["confirmed_location"] == "四平路校区衷和楼大报告厅（主会场）"
            for card in public_entries.json()
        )


def test_idempotent_subscriptions_and_my_subscriptions_route(events_app: FastAPI) -> None:
    with (
        TestClient(events_app) as org,
        TestClient(events_app) as student,
        TestClient(events_app) as anon,
    ):
        # Static /subscriptions/me MUST route cleanly (401, not 422 UUID error)
        unauth_me = anon.get("/api/v1/events/subscriptions/me")
        assert unauth_me.status_code == 401
        assert unauth_me.json()["code"] == "UNAUTHORIZED"

        _login_as(org, "mock:org_sub:活动主办方:user,organizer")
        _login_as(student, "mock:stu_sub:订阅同学:user")

        created = _create_sample_event(org, title="同济黑客松宣讲会")
        event_id = str(created["event_id"])

        # Subscribe first time -> 201
        first_sub = student.post(f"/api/v1/events/{event_id}/subscriptions")
        assert first_sub.status_code == 201
        first_data = first_sub.json()
        assert first_data["event_id"] == event_id
        assert first_data["status"] == "active"
        sub_id = first_data["subscription_id"]
        assert first_data["created_at"]

        # Subscribe second time -> idempotent 201 returning same subscription_id
        second_sub = student.post(f"/api/v1/events/{event_id}/subscriptions")
        assert second_sub.status_code == 201
        assert second_sub.json()["subscription_id"] == sub_id
        assert second_sub.json()["status"] == "active"

        # Organizer updates event -> notification appears in GET /events/subscriptions/me
        upd = org.put(
            f"/api/v1/events/{event_id}",
            json={"location_text": "嘉定校区济事楼 417"},
        )
        assert upd.status_code == 200
        assert upd.json()["notified_subscribers"] == 1

        my_subs = student.get("/api/v1/events/subscriptions/me")
        assert my_subs.status_code == 200
        items = my_subs.json()
        assert len(items) == 1
        assert items[0]["subscription_id"] == sub_id
        assert items[0]["event_id"] == event_id
        assert items[0]["title"] == "同济黑客松宣讲会"
        assert items[0]["location_text"] == "嘉定校区济事楼 417"
        assert items[0]["status"] == "active"
        assert len(items[0]["notifications"]) == 1
        notif = items[0]["notifications"][0]
        assert notif["trigger_reason"] == "event_updated"
        assert notif["delivery_status"] == "sent"
        assert notif["sent_at"] is not None

        # Unsubscribe -> 200 cancelled
        unsub = student.delete(f"/api/v1/events/{event_id}/subscriptions")
        assert unsub.status_code == 200
        assert unsub.json() == {
            "subscription_id": sub_id,
            "event_id": event_id,
            "status": "cancelled",
        }

        # Idempotent re-subscribe reactivates same subscription_id
        resub = student.post(f"/api/v1/events/{event_id}/subscriptions")
        assert resub.status_code == 201
        assert resub.json()["subscription_id"] == sub_id
        assert resub.json()["status"] == "active"

        # Unsubscribe nonexistent subscription or nonexistent event -> 404
        other_event = _create_sample_event(org, title="未订阅活动")
        assert (
            student.delete(f"/api/v1/events/{other_event['event_id']}/subscriptions").status_code
            == 404
        )
        assert student.post(f"/api/v1/events/{uuid.uuid4()}/subscriptions").status_code == 404
        assert student.delete(f"/api/v1/events/{uuid.uuid4()}/subscriptions").status_code == 404


def test_venues_crud_and_d3_navigation_graceful_degradation(events_app: FastAPI) -> None:
    with (
        TestClient(events_app) as org,
        TestClient(events_app) as plain_user,
        TestClient(events_app) as anon,
    ):
        _login_as(org, "mock:org_venue:场馆管理员:user,organizer")
        _login_as(plain_user, "mock:stu_venue:普通学生:user")

        # Plain user cannot create venues -> 403
        forbidden = plain_user.post(
            "/api/v1/venues",
            json={
                "name": "非法创建场馆",
                "campus": "四平路校区",
                "address": "四平路1239号",
            },
        )
        assert forbidden.status_code == 403

        # Organizer creates venues with and without coordinates
        v_with_coords = org.post(
            "/api/v1/venues",
            json={
                "name": "衷和楼报告厅",
                "campus": "四平路校区",
                "address": "上海市杨浦区四平路1239号衷和楼",
                "latitude": 31.283521,
                "longitude": 121.501923,
            },
        )
        assert v_with_coords.status_code == 201
        v1 = v_with_coords.json()

        v_no_coords = org.post(
            "/api/v1/venues",
            json={
                "name": "济事楼 417",
                "campus": "嘉定校区",
                "address": "上海市嘉定区曹安公路4800号济事楼四层",
            },
        )
        assert v_no_coords.status_code == 201
        v2 = v_no_coords.json()

        v_second_siping = org.post(
            "/api/v1/venues",
            json={
                "name": "一·二九礼堂",
                "campus": "四平路校区",
                "address": "上海市杨浦区四平路1239号大礼堂",
                "latitude": 31.285100,
                "longitude": 121.503200,
            },
        )
        assert v_second_siping.status_code == 201

        # Public listing ordered by (campus, name)
        listed = anon.get("/api/v1/venues")
        assert listed.status_code == 200
        venues = listed.json()
        assert len(venues) == 3
        pairs = [(v["campus"], v["name"]) for v in venues]
        assert pairs == sorted(pairs)

        # Normal navigation with coordinates -> map_status="ok" and valid map_url
        nav_ok = anon.get(f"/api/v1/venues/{v1['venue_id']}/navigation")
        assert nav_ok.status_code == 200
        nav_ok_json = nav_ok.json()
        assert nav_ok_json["venue_id"] == v1["venue_id"]
        assert nav_ok_json["map_status"] == "ok"
        assert nav_ok_json["map_url"] is not None
        assert "31.283521" in nav_ok_json["map_url"]
        assert "121.501923" in nav_ok_json["map_url"]
        assert "四平路校区" in nav_ok_json["fallback_directions"]
        assert "四平路1239号" in nav_ok_json["fallback_directions"]
        assert nav_ok_json["latitude"] == pytest.approx(31.283521)
        assert nav_ok_json["longitude"] == pytest.approx(121.501923)

        # D-3 simulated map outage degrades cleanly to text directions (never 500)
        nav_outage = anon.get(
            f"/api/v1/venues/{v1['venue_id']}/navigation",
            params={"simulate_map_outage": "true"},
        )
        assert nav_outage.status_code == 200
        nav_outage_json = nav_outage.json()
        assert nav_outage_json["map_status"] == "degraded"
        assert nav_outage_json["map_url"] is None
        assert "四平路校区" in nav_outage_json["fallback_directions"]
        assert "衷和楼报告厅" in nav_outage_json["fallback_directions"]
        assert "四平路1239号" in nav_outage_json["fallback_directions"]

        # D-3 missing coordinates degrades cleanly to text directions (never 500)
        nav_missing = anon.get(f"/api/v1/venues/{v2['venue_id']}/navigation")
        assert nav_missing.status_code == 200
        nav_missing_json = nav_missing.json()
        assert nav_missing_json["map_status"] == "degraded"
        assert nav_missing_json["map_url"] is None
        assert nav_missing_json["latitude"] is None
        assert nav_missing_json["longitude"] is None
        assert "嘉定校区" in nav_missing_json["fallback_directions"]
        assert "曹安公路4800号" in nav_missing_json["fallback_directions"]

        # Direct helper check when only one coordinate is present
        partial_venue = Venue(
            id=uuid.uuid4(),
            name="临时展厅",
            campus="沪西校区",
            address="上海市普陀区真南路500号",
            latitude=Decimal("31.267123"),
            longitude=None,
        )
        direct_nav = build_venue_navigation(partial_venue)
        assert direct_nav.map_status == "degraded"
        assert direct_nav.map_url is None
        assert "沪西校区" in direct_nav.fallback_directions

        # Nonexistent venue -> 404
        assert anon.get(f"/api/v1/venues/{uuid.uuid4()}/navigation").status_code == 404


def test_admin_knowledge_expiry_sweep_uc10(
    events_app: FastAPI,
    db_session_factory: sessionmaker[Session],
) -> None:
    now = utcnow()
    with db_session_factory() as db:
        past_published = KnowledgeEntry(
            source_url="https://news.tongji.edu.cn/expiry/past-published",
            scene="lecture",
            visibility="public",
            publish_status="published",
            pending_fields=[],
            valid_until=now - dt.timedelta(hours=3),
        )
        future_published = KnowledgeEntry(
            source_url="https://news.tongji.edu.cn/expiry/future-published",
            scene="lecture",
            visibility="public",
            publish_status="published",
            pending_fields=[],
            valid_until=now + dt.timedelta(days=3),
        )
        no_expiry_published = KnowledgeEntry(
            source_url="https://news.tongji.edu.cn/expiry/no-expiry",
            scene="guide",
            visibility="public",
            publish_status="published",
            pending_fields=[],
            valid_until=None,
        )
        past_withdrawn = KnowledgeEntry(
            source_url="https://news.tongji.edu.cn/expiry/past-withdrawn",
            scene="lecture",
            visibility="public",
            publish_status="withdrawn",
            pending_fields=[],
            valid_until=now - dt.timedelta(days=2),
        )
        db.add_all([past_published, future_published, no_expiry_published, past_withdrawn])
        db.commit()

        past_id = past_published.id
        future_id = future_published.id
        no_expiry_id = no_expiry_published.id
        withdrawn_id = past_withdrawn.id

    with (
        TestClient(events_app) as anon,
        TestClient(events_app) as org,
        TestClient(events_app) as kb_admin,
        TestClient(events_app) as sys_admin,
    ):
        _login_as(org, "mock:org_exp:活动组织者:user,organizer")
        _login_as(kb_admin, "mock:kba_exp:知识库管理员:kb_admin")
        _login_as(sys_admin, "mock:sys_exp:系统管理员:sys_admin")

        # RBAC checks: unauthenticated -> 401, organizer -> 403
        assert anon.post("/api/v1/admin/entries/run-expiry").status_code == 401
        assert org.post("/api/v1/admin/entries/run-expiry").status_code == 403

        # kb_admin triggers UC-10 expiry sweep
        sweep = kb_admin.post("/api/v1/admin/entries/run-expiry")
        assert sweep.status_code == 200
        sweep_json = sweep.json()
        assert sweep_json["scanned_count"] == 2
        assert sweep_json["expired_count"] == 1
        assert sweep_json["expired_entry_ids"] == [str(past_id)]

        with db_session_factory() as db:
            refreshed_past = db.get(KnowledgeEntry, past_id)
            refreshed_future = db.get(KnowledgeEntry, future_id)
            refreshed_no_expiry = db.get(KnowledgeEntry, no_expiry_id)
            refreshed_withdrawn = db.get(KnowledgeEntry, withdrawn_id)
            assert refreshed_past is not None and refreshed_past.publish_status == "expired"
            assert refreshed_future is not None and refreshed_future.publish_status == "published"
            assert (
                refreshed_no_expiry is not None
                and refreshed_no_expiry.publish_status == "published"
            )
            assert (
                refreshed_withdrawn is not None
                and refreshed_withdrawn.publish_status == "withdrawn"
            )

        # sys_admin re-runs sweep: idempotent, 0 newly expired
        second_sweep = sys_admin.post("/api/v1/admin/entries/run-expiry")
        assert second_sweep.status_code == 200
        assert second_sweep.json() == {
            "scanned_count": 1,
            "expired_count": 0,
            "expired_entry_ids": [],
        }
