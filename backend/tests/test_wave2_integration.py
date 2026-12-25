"""Integration tests verifying Wave-2 mounted routers, multi-turn planner, and deep tool routing."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.main import _combined_tongji_tool_runner, create_app
from app.modules.campus_adapter.runner import CliRunResult, TongjiCliRunner, set_runner
from app.modules.campus_adapter.schemas import utc_iso_now
from app.persistence.database import get_db
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.models import Base, QaTurn
from app.persistence.seed import seed_fixed_roles


class _StubDeepRunner(TongjiCliRunner):
    def __init__(self) -> None:
        super().__init__(binary="/usr/bin/true")

    def run(
        self,
        args: list[str] | tuple[str, ...],
        *,
        ttl_seconds: float | None = None,
        bypass_cache: bool = False,
        timeout_override: float | None = None,
    ) -> CliRunResult:
        _ = (ttl_seconds, bypass_cache, timeout_override)
        cmd = tuple(args)
        now = utc_iso_now()
        if cmd[:2] == ("bus", "shuttle"):
            line_num = "14" if "14" in cmd else "11"
            return CliRunResult(
                command=cmd,
                status="ok",
                fetched_at=now,
                payload={
                    "bus": {
                        "items": [
                            {
                                "line_name": f"嘉定-{line_num}号线地铁短驳",
                                "station": "上海汽车城站" if line_num == "11" else "封浜站",
                                "schedule": "07:30-21:30 每20分钟一班",
                                "pickup_point": "嘉定校区南门候车亭",
                            }
                        ]
                    }
                },
            )
        if cmd[:2] == ("bus", "next"):
            return CliRunResult(
                command=cmd,
                status="unavailable",
                fetched_at=now,
                payload=None,
                notice="定班车实时接口超时，已降级展示短驳时刻表",
            )
        if cmd[:2] == ("sports", "hours"):
            return CliRunResult(
                command=cmd,
                status="ok",
                fetched_at=now,
                payload={
                    "sports": {
                        "semester": "2026-2027第1学期",
                        "items": [
                            {
                                "name": "四平综合体育馆",
                                "campus": "四平",
                                "open_hours": "08:00-21:30",
                                "location": "四平路校区体育馆",
                            }
                        ],
                    }
                },
            )
        return CliRunResult(
            command=cmd,
            status="ok",
            fetched_at=now,
            payload={"items": []},
        )


@pytest.fixture()
def integrated_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "wave2_int.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with session_factory() as db:
        seed_fixed_roles(db)
        seed_demo_knowledge(db)

    app = create_app(enable_campus_tools=True)

    def _override_db() -> Generator[Session, None, None]:
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    stub_runner = _StubDeepRunner()
    set_runner(stub_runner)
    try:
        with TestClient(app) as client:
            yield client, session_factory
    finally:
        set_runner(None)
        app.dependency_overrides.clear()
        engine.dispose()


def _mock_login(client: TestClient, ext_id: str, name: str, roles: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{ext_id}:{name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code in (200, 302, 307)


def test_wave2_routers_mounted_and_multiturn_planner_wired(
    integrated_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = integrated_env

    # 1. Deep campus router mounted
    shuttle = client.get("/api/v1/campus-services/life/shuttle")
    assert shuttle.status_code == 200
    shuttle_body = shuttle.json()
    assert shuttle_body["status"] in ("ok", "partial")
    assert len(shuttle_body["data"]["shuttle_lines"]) == 2

    # 2. Combined tool runner routes deep shuttle & sports intents without duplicate shuttle traces
    traces = _combined_tongji_tool_runner("嘉定短驳车和四平体育馆几点开放？", False)
    trace_names = {t.tool_name for t in traces}
    assert "bus_shuttle" in trace_names
    assert "life_shuttle" not in trace_names
    assert "life_sports" in trace_names

    # 3. Events v2 venues + D-3 navigation mounted
    _mock_login(client, "w2_admin", "集成管理员", "user,organizer,kb_admin")
    venue_resp = client.post(
        "/api/v1/venues",
        json={
            "name": "四平路校区衷和楼报告厅",
            "campus": "四平",
            "address": "上海市杨浦区四平路1239号衷和楼二楼",
        },
    )
    assert venue_resp.status_code == 201
    venue_id = venue_resp.json()["venue_id"]
    nav = client.get(f"/api/v1/venues/{venue_id}/navigation")
    assert nav.status_code == 200
    assert nav.json()["map_status"] == "degraded"
    assert "四平" in nav.json()["fallback_directions"]

    # 4. Ops & 50-question eval router mounted
    seed_eval = client.post("/api/v1/admin/eval/datasets/seed")
    assert seed_eval.status_code == 200
    assert seed_eval.json()["total_cases"] == 50

    # 5. Multi-turn follow-up planner wired into turns.py
    conv_id = client.post("/api/v1/conversations", json={}).json()["id"]
    t1 = client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "同济大学图书馆开放时间是几点？",
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    assert t1.status_code == 200
    t2 = client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "那地点在哪？",
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    assert t2.status_code == 200

    with session_factory() as db:
        turns = list(
            db.scalars(
                select(QaTurn)
                .where(QaTurn.conversation_id.is_not(None))
                .order_by(QaTurn.turn_index.asc())
            ).all()
        )
        assert len(turns) == 2
        assert "图书馆" in turns[1].rewritten_query
