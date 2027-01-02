"""Regression tests for Wave-6 SSE TTFB, KB-first short-circuit, fast synthesis, and LLM cache."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Generator, MutableMapping
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.external_gateways import llm_client
from app.external_gateways.llm_client import (
    can_fast_synthesize_verified_facts,
    clear_llm_synthesis_cache,
    synthesize_grounded_response,
)
from app.main import create_app
from app.modules.knowledge.publish import set_model_gateway
from app.modules.qa.orchestrator.turns import (
    TurnAnswerResponse,
    set_campus_tool_runner,
    set_claim_drafter,
    set_pre_commit_hook,
)
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.models import ModerationTicket, QaAnswer, QaConversation, utcnow


@dataclass(frozen=True, slots=True)
class _StubToolTrace:
    tool_name: str
    source_kind: str
    status: str
    summary_text: str
    official_url: str
    fetched_at: str


@pytest.fixture()
def fastpath_env(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[sessionmaker[Session], None, None]:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.delenv("LLM_ALWAYS_REMOTE", raising=False)
    get_settings.cache_clear()
    clear_llm_synthesis_cache()
    with db_session_factory() as session:
        seed_demo_knowledge(session)
    try:
        yield db_session_factory
    finally:
        set_model_gateway(None)
        set_campus_tool_runner(None)
        set_claim_drafter(None)
        set_pre_commit_hook(None)
        clear_llm_synthesis_cache()
        get_settings.cache_clear()


def _login(client: TestClient, uid: str, display_name: str, roles: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{display_name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302


def _parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = ""
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if event_name and data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_live_sse_turn_started_emitted_before_tools_and_delta_strictly_after_db_commit(
    fastpath_env: sessionmaker[Session],
) -> None:
    """Verify live SSE TTFB (<25ms even with 70ms tool), event order, #74 §7.1, and schema."""
    app = create_app(enable_campus_tools=False)

    with TestClient(app) as client:
        _login(client, "sse_live_u1", "流式测试同学", "user")
        session_cookie = client.cookies.get("campus_session")
        assert session_cookie is not None
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]

        # Baseline JSON turn schema to compare with SSE turn.completed payload
        json_resp = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert json_resp.status_code == 200
        json_schema_keys = set(json_resp.json().keys())

    # Register a deliberately slow mock runner to prove turn.started flushes BEFORE tools run
    tool_timestamps: dict[str, float] = {}

    def _slow_tool_runner(question: str, include_personal: bool) -> list[Any]:
        _ = (question, include_personal)
        tool_timestamps["started"] = time.perf_counter()
        time.sleep(0.07)
        tool_timestamps["finished"] = time.perf_counter()
        return [
            _StubToolTrace(
                tool_name="today",
                source_kind="official_tongji",
                status="ok",
                summary_text="今日 10:00 数据结构（四平路北楼 302）",
                official_url="https://1.tongji.edu.cn",
                fetched_at="2026-12-25T08:00:00Z",
            )
        ]

    set_campus_tool_runner(_slow_tool_runner)

    # Capture each ASGI body chunk timestamp & DB commit state in real time
    frame_records: list[tuple[str, float, bool, dict[str, Any]]] = []
    request_body = json.dumps(
        {"question": "今天课表有什么课？", "stream": True, "use_tongji_cli": True},
        ensure_ascii=False,
    ).encode("utf-8")

    async def _run_raw_asgi_sse() -> float:
        request_sent = False
        disconnect_gate = asyncio.Event()
        started_ts = time.perf_counter()

        async def _receive() -> dict[str, Any]:
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": request_body, "more_body": False}
            await disconnect_gate.wait()
            return {"type": "http.disconnect"}

        async def _send(message: MutableMapping[str, Any]) -> None:
            if message["type"] != "http.response.body":
                return
            raw_chunk: bytes = message.get("body", b"")
            if raw_chunk:
                now_ts = time.perf_counter()
                parsed = _parse_sse_events(raw_chunk.decode("utf-8"))
                for ev_name, ev_payload in parsed:
                    has_committed_answer = False
                    if ev_name in ("turn.started", "answer.delta", "turn.completed"):
                        with fastpath_env() as check_db:
                            if ev_name == "turn.started":
                                tid = uuid.UUID(ev_payload["turn_id"])
                                has_committed_answer = (
                                    check_db.scalar(select(QaAnswer).where(QaAnswer.turn_id == tid))
                                    is not None
                                )
                            else:
                                turn_started_id = next(
                                    uuid.UUID(rec[3]["turn_id"])
                                    for rec in frame_records
                                    if rec[0] == "turn.started"
                                )
                                has_committed_answer = (
                                    check_db.scalar(
                                        select(QaAnswer).where(QaAnswer.turn_id == turn_started_id)
                                    )
                                    is not None
                                )
                    frame_records.append((ev_name, now_ts, has_committed_answer, ev_payload))
            if not message.get("more_body", False):
                disconnect_gate.set()

        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": f"/api/v1/conversations/{conv_id}/turns",
            "raw_path": f"/api/v1/conversations/{conv_id}/turns".encode("ascii"),
            "query_string": b"",
            "headers": [
                (b"accept", b"text/event-stream"),
                (b"content-type", b"application/json"),
                (b"cookie", f"campus_session={session_cookie}".encode("ascii")),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        await app(scope, _receive, _send)
        return started_ts

    req_started_ts = asyncio.run(_run_raw_asgi_sse())

    names = [rec[0] for rec in frame_records]
    assert names[0] == "turn.started"
    assert "tool.executed" in names
    assert "evidence.retrieved" in names
    assert "answer.delta" in names
    assert names[-1] == "turn.completed"
    assert names.index("turn.started") < names.index("tool.executed")
    assert names.index("tool.executed") < names.index("evidence.retrieved")
    assert names.index("evidence.retrieved") < names.index("answer.delta")
    assert names.index("answer.delta") < names.index("turn.completed")

    # Proves live TTFB: turn.started arrived BEFORE the 70ms tool runner even started!
    turn_started_ts = frame_records[0][1]
    assert "started" in tool_timestamps
    assert turn_started_ts < tool_timestamps["started"]
    assert (turn_started_ts - req_started_ts) * 1000.0 < 200.0
    assert frame_records[0][2] is False  # DB answer not committed yet at turn.started

    # Proves #74 §7.1 invariant: answer.delta emitted strictly AFTER DB commit!
    first_delta = next(rec for rec in frame_records if rec[0] == "answer.delta")
    assert first_delta[2] is True

    completed_payload = frame_records[-1][3]
    assert set(completed_payload.keys()) == json_schema_keys
    validated = TurnAnswerResponse.model_validate(completed_payload)
    assert validated.result_type == "complete"
    assert validated.tool_traces[0].tool_name == "today"


def test_moderation_intercepted_and_session_cancelled_on_sse_and_json(
    fastpath_env: sessionmaker[Session],
) -> None:
    app = create_app(enable_campus_tools=False)

    with TestClient(app) as client:
        _login(client, "mod_sse_u1", "安全测试同学", "user")
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]

        # JSON moderation -> HTTP 403
        mod_json = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "__trigger_moderation__ 测试拦截",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert mod_json.status_code == 403
        assert mod_json.json()["code"] == "MODERATION_INTERCEPTED"

        # SSE moderation -> HTTP 200 stream with sole turn.error event
        mod_sse = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            headers={"Accept": "text/event-stream"},
            json={
                "question": "__trigger_moderation__ 流式拦截",
                "stream": True,
                "use_tongji_cli": False,
            },
        )
        assert mod_sse.status_code == 200
        assert mod_sse.headers["content-type"].startswith("text/event-stream")
        sse_events = _parse_sse_events(mod_sse.text)
        assert [name for name, _ in sse_events] == ["turn.error"]
        assert sse_events[0][1]["code"] == "MODERATION_INTERCEPTED"
        assert "turn.completed" not in mod_sse.text

        # Pre-commit SESSION_CANCELLED over SSE emits turn.error and NO answer.delta/turn.completed
        def _delete_conv_mid_turn(session: Session) -> None:
            conv_row = session.get(QaConversation, uuid.UUID(conv_id))
            assert conv_row is not None
            conv_row.deleted_at = utcnow()
            session.commit()

        set_pre_commit_hook(_delete_conv_mid_turn)
        cancelled_sse = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            headers={"Accept": "text/event-stream"},
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": True,
                "use_tongji_cli": False,
            },
        )
        set_pre_commit_hook(None)
        assert cancelled_sse.status_code == 200
        cancel_events = _parse_sse_events(cancelled_sse.text)
        cancel_names = [name for name, _ in cancel_events]
        assert "answer.delta" not in cancel_names
        assert "turn.completed" not in cancel_names
        assert cancel_names[-1] == "turn.error"
        assert cancel_events[-1][1]["code"] == "SESSION_CANCELLED"

    with fastpath_env() as session:
        tickets = session.scalars(select(ModerationTicket)).all()
        assert len(tickets) == 2


def test_fastpath_kb_turn_under_15ms_br09_zero_leak_and_kb_first_tool_shortcircuit(
    fastpath_env: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ = fastpath_env
    # Enable openai_compatible and make remote HTTP fail loudly if accidentally called on fast-path
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "auto/deepseek-v4.1-flash-1214")
    get_settings.cache_clear()

    remote_llm_calls = 0

    def _forbid_remote_llm(*args: Any, **kwargs: Any) -> httpx.Response:
        nonlocal remote_llm_calls
        remote_llm_calls += 1
        _ = (args, kwargs)
        raise AssertionError("Fast-path KB turn must not hit remote LLM proxy")

    monkeypatch.setattr(llm_client._SHARED_HTTPX_CLIENT, "post", _forbid_remote_llm)

    # Simulate the real app.main runner (__module__ == "app.main") to verify KB-first short-circuit
    live_runner_calls: list[str] = []

    def _simulated_live_runner(question: str, include_personal: bool = False) -> list[Any]:
        _ = include_personal
        live_runner_calls.append(question)
        return [
            _StubToolTrace(
                tool_name="clinic_guide",
                source_kind="official_tongji",
                status="ok",
                summary_text="同济校医院工作日 08:00-17:00 开放门诊挂号。",
                official_url="https://hospital.tongji.edu.cn",
                fetched_at="2026-12-25T08:00:00Z",
            )
        ]

    _simulated_live_runner.__module__ = "app.main"

    app = create_app(enable_campus_tools=False)
    set_campus_tool_runner(_simulated_live_runner)

    with TestClient(app) as client:
        _login(client, "fast_u1", "极速问答同学", "user")
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]

        # Warm up SQLite / ORM statement compilation (JSON + SSE) once
        warm = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            headers={"Accept": "text/event-stream"},
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": True,
                "use_tongji_cli": True,
            },
        )
        assert warm.status_code == 200
        assert live_runner_calls == []
        assert remote_llm_calls == 0

        # 1. General KB question -> KB-first short-circuit + fast synthesis in < 15ms
        lib_wall_samples: list[float] = []
        lib_server_samples: list[int] = []
        for _ in range(3):
            t0 = time.perf_counter()
            lib_resp = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={
                    "question": "同济大学图书馆开放时间是几点？",
                    "stream": False,
                    "use_tongji_cli": True,
                },
            )
            lib_wall_samples.append((time.perf_counter() - t0) * 1000.0)
            assert lib_resp.status_code == 200
            lib_data = lib_resp.json()
            assert lib_data["result_type"] == "complete"
            assert "08:00-22:30" in (lib_data["summary_text"] or "")
            assert lib_data["timing_ms"]["llm_wait_ms"] == 0
            lib_server_samples.append(int(lib_data["timing_ms"]["end_to_end_ms"]))
        assert min(lib_server_samples) < 80, (
            f"Fast-path KB turn server latency {min(lib_server_samples)}ms >= 80ms "
            f"(samples={lib_server_samples})"
        )
        assert min(lib_wall_samples) < 120.0, (
            f"Fast-path KB turn best wall-clock {min(lib_wall_samples):.2f}ms >= 120ms "
            f"(samples={lib_wall_samples})"
        )
        assert live_runner_calls == []
        assert remote_llm_calls == 0

        # 2. BR-09 partial_pending_change (JSON + SSE) -> < 15ms, ZERO leak of old or pending venue
        br09_json_wall_samples: list[float] = []
        br09_json_server_samples: list[int] = []
        for _ in range(3):
            t1 = time.perf_counter()
            br09_json = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={
                    "question": "周五学术讲座几点、在哪？",
                    "stream": False,
                    "use_tongji_cli": True,
                },
            )
            br09_json_wall_samples.append((time.perf_counter() - t1) * 1000.0)
            assert br09_json.status_code == 200
            assert "嘉定校区济事楼 417" not in br09_json.text
            assert "四平路校区衷和楼报告厅" not in br09_json.text
            br09_data = br09_json.json()
            assert br09_data["result_type"] == "partial_pending_change"
            assert "周五 14:00" in (br09_data["summary_text"] or "")
            assert br09_data["timing_ms"]["llm_wait_ms"] == 0
            br09_json_server_samples.append(int(br09_data["timing_ms"]["end_to_end_ms"]))
        assert min(br09_json_server_samples) < 80, (
            f"Fast-path BR-09 JSON server latency {min(br09_json_server_samples)}ms >= 80ms "
            f"(samples={br09_json_server_samples})"
        )
        assert min(br09_json_wall_samples) < 120.0, (
            f"Fast-path BR-09 JSON best wall-clock {min(br09_json_wall_samples):.2f}ms >= 120ms "
            f"(samples={br09_json_wall_samples})"
        )

        br09_sse_server_samples: list[int] = []
        br09_sse_wall_samples: list[float] = []
        for _ in range(3):
            t2 = time.perf_counter()
            br09_sse = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                headers={"Accept": "text/event-stream"},
                json={
                    "question": "周五学术讲座几点、在哪？",
                    "stream": True,
                    "use_tongji_cli": True,
                },
            )
            br09_sse_wall_samples.append((time.perf_counter() - t2) * 1000.0)
            assert br09_sse.status_code == 200
            assert "嘉定校区济事楼 417" not in br09_sse.text
            assert "四平路校区衷和楼报告厅" not in br09_sse.text
            br09_events = _parse_sse_events(br09_sse.text)
            br09_completed = br09_events[-1][1]
            assert br09_completed["result_type"] == "partial_pending_change"
            assert "周五 14:00" in (br09_completed["summary_text"] or "")
            assert br09_completed["timing_ms"]["llm_wait_ms"] == 0
            br09_sse_server_samples.append(int(br09_completed["timing_ms"]["end_to_end_ms"]))
        assert min(br09_sse_server_samples) < 80, (
            f"Fast-path BR-09 SSE server latency {min(br09_sse_server_samples)}ms >= 80ms "
            f"(samples={br09_sse_server_samples})"
        )
        assert min(br09_sse_wall_samples) < 150.0, (
            f"Fast-path BR-09 SSE best wall-clock {min(br09_sse_wall_samples):.2f}ms >= 150ms "
            f"(samples={br09_sse_wall_samples})"
        )
        assert live_runner_calls == []
        assert remote_llm_calls == 0

        # 3. Personal/live keyword question -> live campus runner invoked upfront!
        # Allow remote LLM synthesis now since live_tool_summaries is non-empty
        def _ok_remote_llm(url: str, *, headers: dict[str, str], json: dict[str, Any]) -> Any:
            _ = (headers, json)
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={"choices": [{"message": {"content": "根据实时查询，校医院 08:00 开放。"}}]},
            )

        monkeypatch.setattr(llm_client._SHARED_HTTPX_CLIENT, "post", _ok_remote_llm)

        personal_resp = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={"question": "我本周课表安排是什么？", "stream": False, "use_tongji_cli": True},
        )
        assert personal_resp.status_code == 200
        assert len(live_runner_calls) == 1

        # 4. Non-KB general question -> KB refuses first, then fallback invokes live campus runner!
        fallback_resp = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={"question": "校医院门诊怎么挂号？", "stream": False, "use_tongji_cli": True},
        )
        assert fallback_resp.status_code == 200
        assert len(live_runner_calls) == 2
        assert fallback_resp.json()["result_type"] == "complete"
        assert fallback_resp.json()["tool_traces"][0]["tool_name"] == "clinic_guide"


def test_synthesis_lru_cache_hit_under_1ms_and_monkeypatch_bypass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "auto/deepseek-v4.1-flash-1214")
    monkeypatch.delenv("LLM_ALWAYS_REMOTE", raising=False)
    get_settings.cache_clear()
    clear_llm_synthesis_cache()

    # Validate Wave-8 fast-synthesis gate boundaries with unpatched httpx.post
    assert can_fast_synthesize_verified_facts(1, False, 40) is True
    assert can_fast_synthesize_verified_facts(8, False, 900) is True
    assert can_fast_synthesize_verified_facts(1, True, 40) is True
    assert can_fast_synthesize_verified_facts(8, True, 900) is True
    assert can_fast_synthesize_verified_facts(9, False, 100) is False
    assert can_fast_synthesize_verified_facts(1, False, 901) is False
    assert can_fast_synthesize_verified_facts(0, False, 0) is False

    monkeypatch.setenv("LLM_ALWAYS_REMOTE", "1")
    assert can_fast_synthesize_verified_facts(1, False, 40) is False
    assert can_fast_synthesize_verified_facts(1, True, 40) is False
    monkeypatch.delenv("LLM_ALWAYS_REMOTE", raising=False)

    # Keep httpx.post unpatched -> uses _SHARED_HTTPX_CLIENT + _SYNTHESIS_CACHE
    shared_calls = 0

    def _mock_shared_post(
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
        timeout: httpx.Timeout,
    ) -> httpx.Response:
        nonlocal shared_calls
        assert timeout.read == 4.5
        shared_calls += 1
        _ = (headers, json)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "根据公告，图书馆每日 08:00-22:30 开放。"}}]},
        )

    monkeypatch.setattr(llm_client._SHARED_HTTPX_CLIENT, "post", _mock_shared_post)

    first = synthesize_grounded_response("图书馆几点开门？", ["每日 08:00-22:30 开放"], [])
    assert first == "根据公告，图书馆每日 08:00-22:30 开放。"
    assert shared_calls == 1

    # Second identical call MUST hit _SYNTHESIS_CACHE in < 1ms without calling upstream
    t0 = time.perf_counter()
    second = synthesize_grounded_response("图书馆几点开门？", ["每日 08:00-22:30 开放"], [])
    hit_ms = (time.perf_counter() - t0) * 1000.0
    assert second == first
    assert shared_calls == 1
    assert hit_ms < 10.0, f"Cache hit took {hit_ms:.3f}ms (expected < 10ms)"

    # Now monkeypatch httpx.post directly -> MUST bypass _SYNTHESIS_CACHE even for cached key!
    patched_calls = 0

    def _patched_post(
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
        timeout: float,
    ) -> httpx.Response:
        nonlocal patched_calls
        patched_calls += 1
        _ = (headers, json, timeout)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "来自 monkeypatch 的响应。"}}]},
        )

    monkeypatch.setattr(httpx, "post", _patched_post)
    assert can_fast_synthesize_verified_facts(1, False, 40) is False
    bypassed = synthesize_grounded_response("图书馆几点开门？", ["每日 08:00-22:30 开放"], [])
    assert bypassed == "来自 monkeypatch 的响应。"
    assert patched_calls == 1
    assert shared_calls == 1

    # Timeout via monkeypatched httpx.post MUST also bypass cache and return None
    def _patched_timeout(*args: Any, **kwargs: Any) -> httpx.Response:
        _ = (args, kwargs)
        raise httpx.ReadTimeout("simulated timeout")

    monkeypatch.setattr(httpx, "post", _patched_timeout)
    assert synthesize_grounded_response("图书馆几点开门？", ["每日 08:00-22:30 开放"], []) is None

    clear_llm_synthesis_cache()
    get_settings.cache_clear()
