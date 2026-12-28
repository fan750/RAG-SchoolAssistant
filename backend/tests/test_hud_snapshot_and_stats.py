"""Tests for DES-13 Tongji HUD live snapshot and semester statistics APIs."""

from __future__ import annotations

import datetime as dt
import json
import time
import uuid
from collections.abc import Callable, Generator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.modules.auth.router import router as auth_router
from app.modules.auth.tongji_iam import reset_tongji_status_cache
from app.modules.campus_adapter.runner import (
    BROWSER_WHITELIST,
    CliRunResult,
    TongjiCliRunner,
    classify_whitelisted_command,
    record_site_statuses,
    set_runner,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.modules.hud.router import router as hud_router
from app.modules.hud.schemas import HOST_LABEL, KPI_IDS, VITAL_RING_IDS
from app.modules.hud.service import reset_hud_caches
from app.modules.ops.service import execute_eval_run, seed_eval_dataset
from app.persistence.demo_seed import FRIDAY_LECTURE_URL, seed_demo_knowledge
from app.persistence.models import (
    AppSession,
    CampusEvent,
    EntryVersion,
    EventSubscription,
    KnowledgeEntry,
    QaAnswer,
    QaConversation,
    QaTurn,
    SubscriptionNotification,
    User,
    UserRole,
    Venue,
    utcnow,
)


class StubHudTongjiRunner(TongjiCliRunner):
    """Deterministic stub runner verifying zero browser-backed CLI calls during HUD reads."""

    def __init__(
        self,
        handler: Callable[[tuple[str, ...], float | None], CliRunResult] | None = None,
        *,
        installed: bool = True,
    ) -> None:
        super().__init__(binary="/fake/bin/tongji")
        self._handler = handler
        self._installed = installed
        self.calls: list[tuple[str, ...]] = []

    def is_installed(self) -> bool:
        return self._installed

    def run(
        self,
        args: Any,
        *,
        timeout: float | None = None,
        timeout_override: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        _ = (timeout_override, cache_ttl_seconds, use_cache)
        prefix, is_browser = classify_whitelisted_command(args)
        assert not is_browser and prefix not in BROWSER_WHITELIST, (
            f"HUD must never invoke browser-backed tongji-cli command: {args!r}"
        )
        normalized = tuple(tok for tok in args if tok != "--json")
        self.calls.append(normalized)
        if self._handler is not None:
            return self._handler(normalized, timeout)
        return CliRunResult(
            command=(*normalized, "--json"),
            status="ok",
            fetched_at=utc_iso_now(),
            payload={
                "calendar": {
                    "status": "ok",
                    "items": [
                        {
                            "semester": "2026-2027学年第一学期",
                            "week": 15,
                            "week_start": "2026-12-21",
                        }
                    ],
                }
            },
            returncode=0,
        )


def _build_local_hud_app() -> FastAPI:
    app = FastAPI(title="HUD Test App")
    register_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(hud_router)
    return app


@pytest.fixture()
def hud_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[tuple[TestClient, StubHudTongjiRunner], None, None]:
    _ = db_session_factory
    reset_tongji_status_cache()
    reset_hud_caches()
    stub = StubHudTongjiRunner()
    set_runner(stub)
    app = _build_local_hud_app()
    try:
        with TestClient(app) as test_client:
            yield test_client, stub
    finally:
        set_runner(None)
        reset_tongji_status_cache()
        reset_hud_caches()


def _login_mock_user(
    client: TestClient,
    *,
    uid: str = "demo-student",
    name: str = "同济同学",
    roles: str = "user,organizer,kb_admin",
) -> dict[str, Any]:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    return dict(me_resp.json())


# ---------------------------------------------------------------------------
# 1. Unauthenticated /api/v1/hud/snapshot (200, never 401, BR-09 zero leak)
# ---------------------------------------------------------------------------


def test_hud_snapshot_unauthenticated_br09_and_non_blocking(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
) -> None:
    client, stub = hud_client
    seed_demo_knowledge(db_session)

    # First call (warms calendar cache), then measure cached response latency (< 100ms)
    resp = client.get("/api/v1/hud/snapshot")
    assert resp.status_code == 200

    t0 = time.perf_counter()
    resp_cached = client.get("/api/v1/hud/snapshot")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert resp_cached.status_code == 200
    assert elapsed_ms < 100.0

    # Invalid / expired cookies must still return HTTP 200 (NEVER 401!)
    settings = get_settings()
    client.cookies.set(settings.session_cookie_name, "not-a-valid-uuid")
    bad_cookie_resp = client.get("/api/v1/hud/snapshot")
    client.cookies.clear()
    assert bad_cookie_resp.status_code == 200
    assert bad_cookie_resp.json()["app_authenticated"] is False

    body = resp.json()
    assert body["host_label"] == HOST_LABEL
    assert body["app_authenticated"] is False
    assert body["user"] is None
    assert body["recent_sessions"] == []

    # Verify Tongji IAM summary & calendar week
    assert body["tongji_iam"]["cli_installed"] is True
    assert set(body["tongji_iam"]["sites"].keys()) == {"jw", "canvas", "space", "card"}
    assert body["semester_week"]["semester"] == "2026-2027学年第一学期"
    assert body["semester_week"]["week"] == 15
    assert body["semester_week"]["label"] == "第 15 周"

    # Only fast browserless `calendar week` was invoked (and cached on second call)
    assert stub.calls == [("calendar", "week")]

    # Exactly 5 ordered vital rings
    rings = body["vital_rings"]
    assert [r["id"] for r in rings] == list(VITAL_RING_IDS)
    rings_by_id = {r["id"]: r for r in rings}

    for personal_id in ("jw_schedule", "canvas_homework", "campus_card"):
        assert rings_by_id[personal_id]["level"] == "idle"
        assert rings_by_id[personal_id]["percent"] is None
        assert rings_by_id[personal_id]["figure"] in ("待登录", "未认证")

    assert rings_by_id["library_space"]["level"] == "ok"
    assert rings_by_id["shuttle_notices"]["level"] == "warning"
    assert "待核实" in rings_by_id["shuttle_notices"]["figure"]

    # Alerts contain BOTH BR-09 pending_change and auth_required
    alerts = body["active_alerts"]
    alert_kinds = [a["kind"] for a in alerts]
    assert "pending_change" in alert_kinds
    assert "auth_required" in alert_kinds

    # Pulse items non-empty and <= 10
    pulse_items = body["pulse_items"]
    assert 1 <= len(pulse_items) <= 10
    assert any(p["status_badge"] == "待核实" and p["level"] == "warning" for p in pulse_items)

    # STRICT BR-09 ZERO LEAKAGE: neither old location A nor pending location B anywhere in JSON!
    serialized = json.dumps(body, ensure_ascii=False)
    assert "济事楼 417" not in serialized
    assert "济事楼417" not in serialized
    assert "衷和楼报告厅" not in serialized
    assert "衷和楼" not in serialized


def test_hud_snapshot_offline_cli_graceful_fallback(
    db_session_factory: sessionmaker[Session],
) -> None:
    _ = db_session_factory
    reset_tongji_status_cache()
    reset_hud_caches()
    offline_stub = StubHudTongjiRunner(installed=False)
    set_runner(offline_stub)
    try:
        with TestClient(_build_local_hud_app()) as client:
            resp = client.get("/api/v1/hud/snapshot")
            assert resp.status_code == 200
            body = resp.json()
            assert body["tongji_iam"]["cli_installed"] is False
            assert all(v == "unavailable" for v in body["tongji_iam"]["sites"].values())
            assert body["semester_week"]["semester"]
            assert body["semester_week"]["week"] is not None
            assert offline_stub.calls == []
    finally:
        set_runner(None)
        reset_tongji_status_cache()
        reset_hud_caches()


# ---------------------------------------------------------------------------
# 2. Authenticated /api/v1/hud/snapshot (user, recent_sessions, notifications)
# ---------------------------------------------------------------------------


def test_hud_snapshot_authenticated_with_sessions_events_and_br09(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
) -> None:
    client, _stub = hud_client
    seed_demo_knowledge(db_session)
    me = _login_mock_user(client, uid="hud-student-01", name="张同济", roles="user,organizer")
    actor_id = uuid.UUID(me["user_id"])

    # Seed another user to prove session ownership isolation
    other_user = User(
        campus_uid_hash="other-user-hash-isolated",
        display_name="其他同学",
        status="active",
    )
    db_session.add(other_user)
    db_session.flush()
    db_session.add(UserRole(user_id=other_user.id, role_code="user"))

    # Seed active conversation with 2 turns + 1 soft-deleted conversation + 1 other-user conv
    conv_active = QaConversation(owner_user_id=actor_id, scene_filter="lecture")
    conv_deleted = QaConversation(
        owner_user_id=actor_id,
        scene_filter="daily",
        deleted_at=utcnow(),
    )
    conv_other = QaConversation(owner_user_id=other_user.id, scene_filter="guide")
    db_session.add_all([conv_active, conv_deleted, conv_other])
    db_session.flush()

    turn1 = QaTurn(
        conversation_id=conv_active.id,
        turn_index=1,
        sanitized_question="同济大学图书馆开放时间是几点？",
        verification_status="completed",
        received_at=utcnow() - dt.timedelta(minutes=5),
        completed_at=utcnow() - dt.timedelta(minutes=4),
    )
    turn2 = QaTurn(
        conversation_id=conv_active.id,
        turn_index=2,
        sanitized_question="嘉定校区德文图书馆周末开到几点？",
        verification_status="completed",
        received_at=utcnow() - dt.timedelta(minutes=2),
        completed_at=utcnow() - dt.timedelta(minutes=1),
    )
    db_session.add_all([turn1, turn2])
    db_session.flush()

    ans2 = QaAnswer(
        turn_id=turn2.id,
        result_type="complete",
        confirmed_facts=[{"key": "time", "value": "每日 08:00-22:30"}],
        unconfirmed_items=[],
        pending_notices=[],
    )
    db_session.add(ans2)

    # Link a CampusEvent + subscription + notification to the BR-09 pending lecture entry
    # to prove even event_update alerts & pulse items mask pending locations!
    lecture_entry = db_session.scalar(
        select(KnowledgeEntry).where(KnowledgeEntry.source_url == FRIDAY_LECTURE_URL)
    )
    assert lecture_entry is not None
    venue = Venue(name="测试报告厅", campus="嘉定校区", address="曹安公路4800号")
    db_session.add(venue)
    db_session.flush()

    event = CampusEvent(
        organizer_user_id=actor_id,
        venue_id=venue.id,
        knowledge_entry_id=lecture_entry.id,
        title="同济大学周五学术讲座：大模型与可信校园系统",
        event_type="lecture",
        starts_at=utcnow() + dt.timedelta(days=2),
        valid_until=utcnow() + dt.timedelta(days=5),
        location_text="嘉定校区济事楼 417",
        registration_url="https://news.tongji.edu.cn/lectures/friday-ai-2026/register",
    )
    db_session.add(event)
    db_session.flush()

    sub = EventSubscription(user_id=actor_id, event_id=event.id, status="active")
    db_session.add(sub)
    db_session.flush()

    notif = SubscriptionNotification(
        subscription_id=sub.id,
        trigger_reason="updated",
        delivery_status="sent",
        sent_at=utcnow(),
    )
    db_session.add(notif)
    db_session.commit()

    # Record cached Tongji site readiness
    record_site_statuses(
        {"jw": "authenticated", "canvas": "authenticated", "space": "authenticated", "card": "ok"}
    )

    resp = client.get("/api/v1/hud/snapshot")
    assert resp.status_code == 200
    body = resp.json()

    assert body["app_authenticated"] is True
    assert body["user"]["user_id"] == me["user_id"]
    assert body["user"]["display_name"] == "张同济"
    assert sorted(body["user"]["roles"]) == ["organizer", "user"]

    assert body["tongji_iam"]["sites"] == {
        "jw": "authenticated",
        "canvas": "authenticated",
        "space": "authenticated",
        "card": "ok",
    }

    # Authenticated vital rings reflect live readiness & DB counts
    rings_by_id = {r["id"]: r for r in body["vital_rings"]}
    assert [r["id"] for r in body["vital_rings"]] == list(VITAL_RING_IDS)
    assert rings_by_id["jw_schedule"]["level"] == "ok"
    assert rings_by_id["canvas_homework"]["level"] == "ok"
    assert rings_by_id["campus_card"]["level"] == "ok"
    assert rings_by_id["shuttle_notices"]["level"] == "warning"

    # Recent sessions include ONLY active owned conversation (excludes soft-deleted & other user)
    sessions = body["recent_sessions"]
    assert len(sessions) == 1
    assert sessions[0]["conversation_id"] == str(conv_active.id)
    assert sessions[0]["turn_count"] == 2
    assert sessions[0]["last_result_type"] == "complete"
    assert "图书馆开放时间" in sessions[0]["title"]

    # Alerts have pending_change + event_update, and NO auth_required
    alert_kinds = [a["kind"] for a in body["active_alerts"]]
    assert "auth_required" not in alert_kinds
    assert "pending_change" in alert_kinds
    assert "event_update" in alert_kinds

    # STRICT BR-09 ZERO LEAKAGE even with CampusEvent + SubscriptionNotification!
    serialized = json.dumps(body, ensure_ascii=False)
    assert "济事楼 417" not in serialized
    assert "衷和楼报告厅" not in serialized


def test_hud_snapshot_revoked_session_returns_200_unauthenticated(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
) -> None:
    client, _stub = hud_client
    _login_mock_user(client, uid="revoked-user", name="过期用户", roles="user")

    session_row = db_session.scalar(select(AppSession))
    assert session_row is not None
    session_row.revoked_at = utcnow()
    db_session.commit()

    resp = client.get("/api/v1/hud/snapshot")
    assert resp.status_code == 200
    assert resp.json()["app_authenticated"] is False
    assert resp.json()["user"] is None


# ---------------------------------------------------------------------------
# 3. /api/v1/hud/statistics across all 4 ranges + per-user data and live EvalRun
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stats_range", ["today", "7d", "semester", "eval"])
def test_hud_statistics_all_ranges_baseline(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
    stats_range: str,
) -> None:
    client, _stub = hud_client
    seed_demo_knowledge(db_session)

    # Must NEVER return 401 when unauthenticated
    resp = client.get("/api/v1/hud/statistics", params={"range": stats_range})
    assert resp.status_code == 200
    body = resp.json()

    assert body["range"] == stats_range
    assert body["semester_label"] == "2026-2027学年第一学期"
    assert 1 <= body["current_week"] <= 18

    # Each range has exactly one sample per time bucket, without interpolation.
    expected_buckets = {"semester": 18, "today": 24, "7d": 7, "eval": 18}[stats_range]
    kpis = body["kpis"]
    assert [k["id"] for k in kpis] == list(KPI_IDS)
    for kpi in kpis:
        assert kpi["accent"] in ("ok", "warning", "critical", "turn", "peach")
        assert len(kpi["sparkline"]) == (
            expected_buckets if kpi["id"] in {"events", "notices"} else 0
        )
        assert all(isinstance(v, (int, float)) for v in kpi["sparkline"])

    # 126 heatmap cells covering 18 weeks x 7 weekdays with level in 0..4
    cells = body["heatmap_cells"]
    assert len(cells) == 126
    seen_coords = set()
    for cell in cells:
        assert 1 <= cell["week"] <= 18
        assert 1 <= cell["weekday"] <= 7
        assert 0 <= cell["level"] <= 4
        assert cell["count"] == cell["rag_qa"] + cell["notices"] + cell["events"]
        assert cell["count"] == sum(h["rag_qa"] + h["notices"] + h["events"] for h in cell["hours"])
        assert "deadlines" not in cell and "courses" not in cell
        assert cell["summary"]
        seen_coords.add((cell["week"], cell["weekday"]))
    assert len(seen_coords) == 126

    summary = body["heatmap_summary"]
    assert summary["total_days"] == 126
    assert 0 <= summary["active_days"] <= 126
    assert summary["daily_avg"] >= 0.0
    assert summary["streak_days"] >= 0
    assert summary["peak_label"]

    bars = body["daily_bars"]
    assert len(bars) == expected_buckets
    for bar in bars:
        assert bar["label"]
        assert "schedule" not in bar and "homework" not in bar
        assert bar["rag_qa"] == 0
        assert bar["events"] == 0
        assert bar["notices"] >= 0
    assert body["eval_comparison"] is None

    shares = body["source_share"]
    assert {s["id"]: s["count"] for s in shares} == {"guide": 2, "lecture": 1}
    assert sum(item["share_percent"] for item in shares) == pytest.approx(100.0, abs=0.02)


def test_hud_empty_stats_and_admin_without_runs(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
) -> None:
    client, _ = hud_client
    _login_mock_user(client, roles="sys_admin")
    body = client.get("/api/v1/hud/statistics?range=today").json()
    assert body["source_share"] == []
    assert body["heatmap_summary"]["peak_label"] == "暂无记录"
    assert not any(c["count"] or c["hours"] for c in body["heatmap_cells"])
    assert not any(b["rag_qa"] or b["events"] or b["notices"] for b in body["daily_bars"])
    assert body["eval_comparison"]["source"] == "unavailable"
    assert body["eval_comparison"]["modes"] == []
    assert body["eval_comparison"]["total_cases"] == 0


def test_hud_stats_isolate_users_and_bucket_by_shanghai_time(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = hud_client
    monkeypatch.setattr("app.modules.hud.service._shanghai_today", lambda: dt.date(2026, 12, 27))
    student = _login_mock_user(client, uid="stats-a", roles="user")
    conv = QaConversation(owner_user_id=uuid.UUID(student["user_id"]))
    db_session.add(conv)
    db_session.flush()
    for idx, received in enumerate(
        (
            dt.datetime(2026, 12, 20, 15, 59, tzinfo=dt.UTC),
            dt.datetime(2026, 12, 20, 16, 0, tzinfo=dt.UTC),
            dt.datetime(2026, 12, 26, 23, 15, tzinfo=dt.UTC),
        ),
        1,
    ):
        db_session.add(
            QaTurn(
                conversation_id=conv.id,
                turn_index=idx,
                sanitized_question="校车",
                verification_status="completed",
                received_at=received,
            )
        )
    db_session.commit()
    week = client.get("/api/v1/hud/statistics?range=7d").json()
    assert week["eval_comparison"] is None
    assert [b["rag_qa"] for b in week["daily_bars"]] == [1, 0, 0, 0, 0, 0, 1]
    assert week["kpis"][0]["value"] == "2 轮"
    day = client.get("/api/v1/hud/statistics?range=today").json()
    assert [b["label"] for b in day["daily_bars"] if b["rag_qa"]] == ["07:00"]
    sunday = next(c for c in day["heatmap_cells"] if c["date"] == "2026-12-27")
    assert sunday["hours"] == [{"hour": 7, "rag_qa": 1, "notices": 0, "events": 0}]
    conv.deleted_at = utcnow()
    db_session.commit()
    deleted = client.get("/api/v1/hud/statistics?range=7d").json()
    assert deleted["kpis"][0]["value"] == "0 轮"
    conv.deleted_at = None
    db_session.commit()
    restored = client.get("/api/v1/hud/statistics?range=7d").json()
    assert restored["kpis"][0]["value"] == "2 轮"
    _login_mock_user(client, uid="stats-b", roles="user")
    other = client.get("/api/v1/hud/statistics?range=7d").json()
    assert other["kpis"][0]["value"] == "0 轮"
    assert all(c["count"] == 0 for c in other["heatmap_cells"])


def test_hud_statistics_reads_live_eval_runs_and_db_entries(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
) -> None:
    client, _stub = hud_client
    me = _login_mock_user(client, uid="eval-admin", name="评测管理员", roles="user,kb_admin")
    actor_id = uuid.UUID(me["user_id"])

    # Seed eval dataset & execute live keyword + hybrid runs
    seed_eval_dataset(db_session)
    kw_run = execute_eval_run(db_session, actor_user_id=actor_id, retrieval_mode="keyword")
    hyb_run = execute_eval_run(db_session, actor_user_id=actor_id, retrieval_mode="hybrid")

    # Add a published entry in a distinct scene to verify live source_share aggregation
    extra_entry = KnowledgeEntry(
        source_url="https://hud-test.tongji.edu.cn/notice/shuttle-winter",
        scene="daily",
        visibility="public",
        publish_status="published",
        pending_fields=[],
    )
    db_session.add(extra_entry)
    db_session.flush()
    extra_ver = EntryVersion(
        entry_id=extra_entry.id,
        version_no=1,
        content_fingerprint="a" * 64,
        title="冬季四平嘉定班车运行通知",
        publisher_unit="后勤保障部",
        review_status="approved",
        index_status="indexed",
        structured_fields={"time": "每日 06:50-21:30"},
    )
    db_session.add(extra_ver)
    db_session.flush()
    extra_entry.current_version_id = extra_ver.id
    db_session.commit()

    resp = client.get("/api/v1/hud/statistics", params={"range": "eval"})
    assert resp.status_code == 200
    body = resp.json()

    eval_comp = body["eval_comparison"]
    assert eval_comp["source"] == "live_eval_runs"
    assert eval_comp["total_cases"] == hyb_run["total_cases"]

    modes_by_name = {m["mode"]: m for m in eval_comp["modes"]}
    assert set(modes_by_name) == {"keyword", "hybrid"}
    assert modes_by_name["keyword"]["hit_rate"] == pytest.approx(kw_run["hit_rate"], abs=1e-4)
    assert modes_by_name["hybrid"]["hit_rate"] == pytest.approx(hyb_run["hit_rate"], abs=1e-4)
    assert modes_by_name["hybrid"]["citation_accuracy"] == pytest.approx(
        hyb_run["citation_accuracy"], abs=1e-4
    )
    assert modes_by_name["hybrid"]["refusal_accuracy"] == pytest.approx(
        hyb_run["refusal_accuracy"], abs=1e-4
    )

    shares = body["source_share"]
    assert sum(item["share_percent"] for item in shares) == pytest.approx(100.0, abs=0.2)
    assert sum(item["count"] for item in shares) > 30
    client.cookies.clear()
    assert client.get("/api/v1/hud/statistics?range=eval").json()["eval_comparison"] is None


def test_stats_count_an_event_once_and_do_not_expose_unverified_time(
    hud_client: tuple[TestClient, StubHudTongjiRunner],
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = hud_client
    monkeypatch.setattr("app.modules.hud.service._shanghai_today", lambda: dt.date(2026, 12, 27))
    me = _login_mock_user(client, uid="stats-org", roles="user,organizer")
    entry = KnowledgeEntry(
        source_url="https://hud-test.tongji.edu.cn/event/1",
        scene="lecture",
        visibility="public",
        publish_status="published",
    )
    db_session.add(entry)
    db_session.flush()
    version = EntryVersion(
        entry_id=entry.id,
        version_no=1,
        content_fingerprint="f" * 64,
        title="新年讲座",
        review_status="approved",
        index_status="indexed",
        source_published_at=dt.datetime(2026, 12, 24, 1, tzinfo=dt.UTC),
    )
    db_session.add(version)
    db_session.flush()
    entry.current_version_id = version.id
    db_session.add(
        CampusEvent(
            organizer_user_id=uuid.UUID(me["user_id"]),
            knowledge_entry_id=entry.id,
            title=version.title,
            event_type="lecture",
            starts_at=dt.datetime(2026, 12, 27, 5, 30, tzinfo=dt.UTC),
            valid_until=dt.datetime(2026, 12, 27, 8, tzinfo=dt.UTC),
            location_text="报告厅",
        )
    )
    db_session.commit()
    week = client.get("/api/v1/hud/statistics?range=7d").json()
    assert sum(b["events"] for b in week["daily_bars"]) == 1
    assert sum(b["notices"] for b in week["daily_bars"]) == 0
    assert sum(c["count"] for c in week["heatmap_cells"]) == 1
    entry.pending_fields = ["time"]
    db_session.commit()
    pending = client.get("/api/v1/hud/statistics?range=7d").json()
    assert sum(b["events"] for b in pending["daily_bars"]) == 0
    assert pending["kpis"][-1]["value"] == "1 条"
    entry.visibility = "internal"
    db_session.commit()
    internal = client.get("/api/v1/hud/statistics?range=7d").json()
    assert internal["source_share"] == []
