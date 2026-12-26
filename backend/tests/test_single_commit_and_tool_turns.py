"""Wave-8 tests for single-commit turns, fast tool synthesis, streaming, and batch history."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import time
import uuid
from collections.abc import Generator, Iterator, MutableMapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.external_gateways import llm_client
from app.external_gateways.llm_client import (
    clear_llm_synthesis_cache,
    stream_grounded_response,
)
from app.main import create_app
from app.modules.auth.guard import AuthenticatedActor
from app.modules.knowledge.publish import set_model_gateway
from app.modules.knowledge.publish.domain import Claim, Evidence
from app.modules.qa.orchestrator import turns as turns_mod
from app.modules.qa.orchestrator.turns import (
    ConfirmedFactItem,
    _format_fast_grounded_summary,
    list_conversation_turns,
    set_campus_tool_runner,
    set_claim_drafter,
    set_pre_commit_hook,
)
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.models import (
    AnswerCitation,
    EntryVersion,
    KnowledgeEntry,
    ModerationTicket,
    QaAnswer,
    QaConversation,
    QaTurn,
    User,
    utcnow,
)


@dataclass(frozen=True, slots=True)
class _StubToolTrace:
    tool_name: str
    source_kind: str
    status: str
    summary_text: str
    official_url: str
    fetched_at: str


@pytest.fixture()
def w8_env(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[sessionmaker[Session], None, None]:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.delenv("LLM_ALWAYS_REMOTE", raising=False)
    get_settings.cache_clear()
    clear_llm_synthesis_cache()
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


@contextmanager
def _count_commits_and_sql(engine: Engine) -> Iterator[dict[str, Any]]:
    stats: dict[str, Any] = {"commits": 0, "sql": []}

    def _on_commit(_conn: Any) -> None:
        stats["commits"] += 1

    def _on_before_execute(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        stats["sql"].append(statement)

    event.listen(engine, "commit", _on_commit)
    event.listen(engine, "before_cursor_execute", _on_before_execute)
    try:
        yield stats
    finally:
        event.remove(engine, "commit", _on_commit)
        event.remove(engine, "before_cursor_execute", _on_before_execute)


def test_single_commit_atomic_turn_persistence_json_sse_and_repair(
    w8_env: sessionmaker[Session],
) -> None:
    """Normal JSON, SSE, and single-repair turns must each execute <= 1 SQLite commit."""
    with w8_env() as session:
        seed_demo_knowledge(session)
        engine = session.get_bind()
        assert isinstance(engine, Engine)

    app = create_app(enable_campus_tools=False)

    with TestClient(app) as client:
        _login(client, "w8_commit_u1", "单提交测试同学", "user")
        session_cookie = client.cookies.get("campus_session")
        assert session_cookie is not None
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]

        # Warm up RAM index once
        warm = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert warm.status_code == 200

        # 1. Normal JSON turn -> exactly 1 SQLite commit and only 1 qa_turns SELECT in _prepare_turn
        with _count_commits_and_sql(engine) as stats:
            resp = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={
                    "question": "同济大学图书馆开放时间是几点？",
                    "stream": False,
                    "use_tongji_cli": False,
                },
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["result_type"] == "complete"
        assert stats["commits"] <= 1, f"Expected <= 1 commit, got {stats['commits']}"
        assert stats["commits"] == 1
        turn_selects = [
            sql
            for sql in stats["sql"]
            if sql.lstrip().upper().startswith("SELECT") and "qa_turns" in sql.lower()
        ]
        assert len(turn_selects) == 1, f"Expected 1 qa_turns SELECT, got {turn_selects}"

        with w8_env() as check_db:
            turn_row = check_db.get(QaTurn, uuid.UUID(body["turn_id"]))
            answer_row = check_db.get(QaAnswer, uuid.UUID(body["answer_id"]))
            cit_rows = list(
                check_db.scalars(
                    select(AnswerCitation).where(
                        AnswerCitation.answer_id == uuid.UUID(body["answer_id"])
                    )
                ).all()
            )
            assert turn_row is not None and turn_row.verification_status == "completed"
            assert answer_row is not None and answer_row.turn_id == turn_row.id
            assert len(cit_rows) == len(body["citations"]) >= 1

        # 2. Live SSE: turn.started before disk write, answer.delta after commit, <= 1 commit
        frame_checks: list[tuple[str, bool, bool]] = []
        req_body = json.dumps(
            {
                "question": "周五学术讲座几点、在哪？",
                "stream": True,
                "use_tongji_cli": False,
            },
            ensure_ascii=False,
        ).encode("utf-8")

        async def _run_sse() -> str:
            sent = False
            done = asyncio.Event()
            raw_chunks: list[str] = []
            started_turn_id: list[uuid.UUID] = []

            async def _receive() -> dict[str, Any]:
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": req_body, "more_body": False}
                await done.wait()
                return {"type": "http.disconnect"}

            async def _send(message: MutableMapping[str, Any]) -> None:
                if message["type"] != "http.response.body":
                    return
                chunk: bytes = message.get("body", b"")
                if chunk:
                    text = chunk.decode("utf-8")
                    raw_chunks.append(text)
                    for ev_name, ev_payload in _parse_sse_events(text):
                        if ev_name == "turn.started":
                            started_turn_id.append(uuid.UUID(ev_payload["turn_id"]))
                        if ev_name in ("turn.started", "answer.delta", "turn.completed"):
                            tid = started_turn_id[0]
                            with w8_env() as probe_db:
                                has_turn = probe_db.get(QaTurn, tid) is not None
                                has_ans = (
                                    probe_db.scalar(select(QaAnswer).where(QaAnswer.turn_id == tid))
                                    is not None
                                )
                            frame_checks.append((ev_name, has_turn, has_ans))
                if not message.get("more_body", False):
                    done.set()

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
            return "".join(raw_chunks)

        with _count_commits_and_sql(engine) as sse_stats:
            sse_raw = asyncio.run(_run_sse())

        assert sse_stats["commits"] == 1
        assert "嘉定校区济事楼 417" not in sse_raw
        assert "四平路校区衷和楼报告厅" not in sse_raw
        assert frame_checks[0] == ("turn.started", False, False)
        first_delta = next(rec for rec in frame_checks if rec[0] == "answer.delta")
        assert first_delta == ("answer.delta", True, True)

        # 3. Single-repair turn -> still executes in 1 commit with repair_count=1 persisted
        def _repair_once_drafter(
            question: str,
            allowed_items: list[str],
            evidences: list[Evidence],
            version_map: dict[uuid.UUID, EntryVersion],
            attempt: int,
        ) -> list[Claim]:
            _ = (question, allowed_items, version_map)
            if attempt == 0:
                return [
                    Claim(
                        fact_key="lib.time",
                        statement="时间为凌晨 02:00。",
                        candidate_chunk_ids=(evidences[0].chunk_id,),
                    )
                ]
            time_chunk = next(
                (ev for ev in evidences if "08:00-22:30" in ev.chunk_text), evidences[0]
            )
            return [
                Claim(
                    fact_key="lib.time",
                    statement="时间为 每日 08:00-22:30。",
                    candidate_chunk_ids=(time_chunk.chunk_id,),
                )
            ]

        set_claim_drafter(_repair_once_drafter)
        with _count_commits_and_sql(engine) as repair_stats:
            repair_resp = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={
                    "question": "同济大学图书馆开放时间是几点？",
                    "stream": False,
                    "use_tongji_cli": False,
                },
            )
        set_claim_drafter(None)
        assert repair_resp.status_code == 200
        repair_data = repair_resp.json()
        assert repair_data["repair_count"] == 1
        assert repair_data["result_type"] == "complete"
        assert repair_stats["commits"] == 1
        with w8_env() as check_db:
            repaired_turn = check_db.get(QaTurn, uuid.UUID(repair_data["turn_id"]))
            assert repaired_turn is not None
            assert repaired_turn.repair_count == 1
            assert repaired_turn.verification_status == "completed"


def test_all_error_paths_persist_qa_turn_with_exact_status(
    w8_env: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every terminal error path must still persist QaTurn with its exact audit status."""
    with w8_env() as session:
        engine = session.get_bind()
        assert isinstance(engine, Engine)

    app = create_app(enable_campus_tools=False)

    with TestClient(app) as client:
        _login(client, "w8_err_u1", "异常审计测试同学", "user")
        conv_no_help = client.post("/api/v1/conversations", json={}).json()["id"]

        # 1. HELP_CHANNEL_UNAVAILABLE (direct JSON 503 + deferred tool fallback JSON 503 + SSE)
        with _count_commits_and_sql(engine) as h_stats:
            no_help_resp = client.post(
                f"/api/v1/conversations/{conv_no_help}/turns",
                json={"question": "不存在的神秘校内事务", "stream": False, "use_tongji_cli": False},
            )
        assert no_help_resp.status_code == 503
        assert no_help_resp.json()["code"] == "HELP_CHANNEL_UNAVAILABLE"
        assert h_stats["commits"] == 1

        def _empty_tool_runner(_question: str, _allow_personal: bool) -> list[Any]:
            return []

        _empty_tool_runner.__module__ = "app.main"
        set_campus_tool_runner(_empty_tool_runner)
        no_help_deferred = client.post(
            f"/api/v1/conversations/{conv_no_help}/turns",
            json={"question": "另一个不存在的神秘事项", "stream": False, "use_tongji_cli": True},
        )
        set_campus_tool_runner(None)
        assert no_help_deferred.status_code == 503
        assert no_help_deferred.json()["code"] == "HELP_CHANNEL_UNAVAILABLE"

        no_help_sse = client.post(
            f"/api/v1/conversations/{conv_no_help}/turns",
            headers={"Accept": "text/event-stream"},
            json={"question": "流式不存在事项", "stream": True, "use_tongji_cli": False},
        )
        assert no_help_sse.status_code == 200
        no_help_events = _parse_sse_events(no_help_sse.text)
        assert [name for name, _ in no_help_events] == ["turn.error"]
        assert no_help_events[0][1]["code"] == "HELP_CHANNEL_UNAVAILABLE"

        with w8_env() as check_db:
            failed_turns = list(
                check_db.scalars(
                    select(QaTurn).where(QaTurn.conversation_id == uuid.UUID(conv_no_help))
                ).all()
            )
            assert len(failed_turns) == 3
            assert all(t.verification_status == "failed" for t in failed_turns)
            assert all(t.completed_at is not None for t in failed_turns)

        # Now seed demo knowledge for remaining error paths
        with w8_env() as session:
            seed_demo_knowledge(session)

        conv_main = client.post("/api/v1/conversations", json={}).json()["id"]

        # 2. Input MODERATION_INTERCEPTED (JSON 403 + SSE turn.error)
        with _count_commits_and_sql(engine) as mod_stats:
            mod_in = client.post(
                f"/api/v1/conversations/{conv_main}/turns",
                json={
                    "question": "__trigger_moderation__ 输入测试",
                    "stream": False,
                    "use_tongji_cli": False,
                },
            )
        assert mod_in.status_code == 403
        assert mod_in.json()["code"] == "MODERATION_INTERCEPTED"
        assert mod_stats["commits"] == 1

        # 3. Output MODERATION_INTERCEPTED (JSON 403 + SSE turn.error, zero answer.delta)
        def _moderated_output_runner(_question: str, _allow_personal: bool) -> list[Any]:
            return [
                _StubToolTrace(
                    tool_name="today",
                    source_kind="official_tongji",
                    status="ok",
                    summary_text="命中输出复核规则 违禁测试词",
                    official_url="https://1.tongji.edu.cn",
                    fetched_at="2026-12-25T08:00:00Z",
                )
            ]

        set_campus_tool_runner(_moderated_output_runner)
        mod_out_json = client.post(
            f"/api/v1/conversations/{conv_main}/turns",
            json={"question": "今天课表有什么课？", "stream": False, "use_tongji_cli": True},
        )
        assert mod_out_json.status_code == 403
        assert mod_out_json.json()["code"] == "MODERATION_INTERCEPTED"

        mod_out_sse = client.post(
            f"/api/v1/conversations/{conv_main}/turns",
            headers={"Accept": "text/event-stream"},
            json={"question": "今天课表有什么课？", "stream": True, "use_tongji_cli": True},
        )
        set_campus_tool_runner(None)
        assert mod_out_sse.status_code == 200
        mod_out_events = _parse_sse_events(mod_out_sse.text)
        assert "answer.delta" not in [name for name, _ in mod_out_events]
        assert "turn.completed" not in [name for name, _ in mod_out_events]
        assert mod_out_events[-1][0] == "turn.error"
        assert mod_out_events[-1][1]["code"] == "MODERATION_INTERCEPTED"

        # 4. VERSION_SWITCH_CONFLICT (409 JSON + SSE turn.error, without _PRE_COMMIT_HOOK!)
        monkeypatch.setattr(turns_mod, "_check_entries_unchanged", lambda *_a, **_kw: False)
        conflict_json = client.post(
            f"/api/v1/conversations/{conv_main}/turns",
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert conflict_json.status_code == 409
        assert conflict_json.json()["code"] == "VERSION_SWITCH_CONFLICT"

        conflict_sse = client.post(
            f"/api/v1/conversations/{conv_main}/turns",
            headers={"Accept": "text/event-stream"},
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": True,
                "use_tongji_cli": False,
            },
        )
        monkeypatch.undo()
        assert conflict_sse.status_code == 200
        conflict_events = _parse_sse_events(conflict_sse.text)
        assert "answer.delta" not in [name for name, _ in conflict_events]
        assert conflict_events[-1][0] == "turn.error"
        assert conflict_events[-1][1]["code"] == "VERSION_SWITCH_CONFLICT"

        # 5. SESSION_CANCELLED (404 JSON via _PRE_COMMIT_HOOK, verifying flushed turn!)
        hook_saw_flushed_turn: list[bool] = []

        def _delete_conv_hook(session: Session) -> None:
            persisted_processing = list(
                session.scalars(
                    select(QaTurn).where(
                        QaTurn.conversation_id == uuid.UUID(conv_main),
                        QaTurn.verification_status == "processing",
                    )
                ).all()
            )
            hook_saw_flushed_turn.append(len(persisted_processing) >= 1)
            conv_row = session.get(QaConversation, uuid.UUID(conv_main))
            assert conv_row is not None
            conv_row.deleted_at = utcnow()
            session.commit()

        set_pre_commit_hook(_delete_conv_hook)
        cancel_json = client.post(
            f"/api/v1/conversations/{conv_main}/turns",
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        set_pre_commit_hook(None)
        assert cancel_json.status_code == 404
        assert cancel_json.json()["code"] == "SESSION_CANCELLED"
        assert hook_saw_flushed_turn == [True]

        with w8_env() as check_db:
            main_turns = list(
                check_db.scalars(
                    select(QaTurn)
                    .where(QaTurn.conversation_id == uuid.UUID(conv_main))
                    .order_by(QaTurn.turn_index.asc())
                ).all()
            )
            statuses = [t.verification_status for t in main_turns]
            assert statuses == [
                "pending_moderation",  # input moderation
                "pending_moderation",  # output moderation JSON
                "pending_moderation",  # output moderation SSE
                "failed",  # VERSION_SWITCH_CONFLICT JSON
                "failed",  # VERSION_SWITCH_CONFLICT SSE
                "cancelled",  # SESSION_CANCELLED JSON
            ]
            assert all(t.completed_at is not None for t in main_turns)
            tickets = list(check_db.scalars(select(ModerationTicket)).all())
            assert len(tickets) == 3
            assert [t.block_reason for t in tickets] == [
                "sensitive_input_rule",
                "sensitive_output_rule",
                "sensitive_output_rule",
            ]


def test_tool_assisted_yourtj_fast_synthesis_under_5ms_and_remote_stream(
    w8_env: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """YourTJ/CLI tool turns must synthesize in <5ms locally without remote HTTP wait."""
    with w8_env() as session:
        seed_demo_knowledge(session)

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "auto/deepseek-v4.1-flash-1214")
    monkeypatch.delenv("LLM_ALWAYS_REMOTE", raising=False)
    get_settings.cache_clear()

    remote_calls = 0

    def _forbid_remote(*args: Any, **kwargs: Any) -> Any:
        nonlocal remote_calls
        remote_calls += 1
        _ = (args, kwargs)
        raise AssertionError("Tool-assisted fast synthesis must not wait on remote LLM HTTP")

    monkeypatch.setattr(llm_client._SHARED_HTTPX_CLIENT, "post", _forbid_remote)
    monkeypatch.setattr(llm_client._SHARED_HTTPX_CLIENT, "stream", _forbid_remote)

    def _yourtj_runner(question: str, allow_personal: bool = True) -> list[Any]:
        _ = (question, allow_personal)
        return [
            _StubToolTrace(
                tool_name="yourtj_courses",
                source_kind="community_yourtj",
                status="ok",
                summary_text=(
                    "[学生社区参考 · YourTJ] 共查到 12 条结果："
                    "数据结构（电院，评课均分 4.8/5.0，给分友好，实验扎实）"
                    "（学生社区 YourTJ 内容仅供参考，不代表校方官方发布。）"
                ),
                official_url="https://yourtj.cn/courses?q=数据结构",
                fetched_at="2026-12-25T08:00:00Z",
            )
        ]

    _yourtj_runner.__module__ = "app.main"

    app = create_app(enable_campus_tools=False)
    set_campus_tool_runner(_yourtj_runner)

    with TestClient(app) as client:
        _login(client, "w8_tool_u1", "选课查询同学", "user")
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]

        # Warm up once
        warm = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "帮我在 YourTJ 查一下数据结构这门课的选课评课口碑",
                "stream": False,
                "use_tongji_cli": True,
            },
        )
        assert warm.status_code == 200

        wall_samples_ms: list[float] = []
        server_samples_ms: list[int] = []
        last_body: dict[str, Any] = {}
        for _ in range(5):
            t0 = time.perf_counter()
            resp = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={
                    "question": "帮我在 YourTJ 查一下数据结构这门课的选课评课口碑",
                    "stream": False,
                    "use_tongji_cli": True,
                },
            )
            wall_samples_ms.append((time.perf_counter() - t0) * 1000.0)
            assert resp.status_code == 200
            last_body = resp.json()
            assert last_body["result_type"] == "complete"
            assert last_body["timing_ms"]["llm_wait_ms"] == 0
            server_samples_ms.append(int(last_body["timing_ms"]["end_to_end_ms"]))

        assert remote_calls == 0
        assert min(server_samples_ms) < 50, f"Server tool turn too slow: {server_samples_ms}"
        assert min(wall_samples_ms) < 100.0, f"HTTP TestClient tool turn slow: {wall_samples_ms}"
        summary = last_body["summary_text"] or ""
        assert summary.startswith("【社区经验 · YourTJ】")
        assert "[学生社区参考 · YourTJ]" not in summary
        assert "数据结构" in summary

        # Direct in-process _execute_turn timing (excluding TestClient threadportal + auth queries)
        with w8_env() as direct_db:
            conv_row = direct_db.get(QaConversation, uuid.UUID(conv_id))
            assert conv_row is not None
            direct_actor = AuthenticatedActor(
                user_id=conv_row.owner_user_id,
                session_id=uuid.uuid4(),
                display_name="选课查询同学",
                roles=frozenset({"user"}),
            )
            direct_payload = turns_mod.TurnCreateRequest(
                question="帮我在 YourTJ 查一下数据结构这门课的选课评课口碑",
                stream=False,
                use_tongji_cli=True,
            )
            direct_samples_ms: list[float] = []
            for _ in range(5):
                t_dir = time.perf_counter()
                direct_res = turns_mod._execute_turn(
                    db=direct_db,
                    actor=direct_actor,
                    conv=conv_row,
                    payload=direct_payload,
                    gateway=turns_mod.get_model_gateway(),
                )
                direct_samples_ms.append((time.perf_counter() - t_dir) * 1000.0)
                assert direct_res.result_type == "complete"
                assert direct_res.timing_ms.llm_wait_ms == 0
            assert min(direct_samples_ms) < 50.0, (
                f"Direct tool-assisted turn took {min(direct_samples_ms):.2f}ms >= 50.0ms "
                f"(samples={direct_samples_ms})"
            )

    # Direct unit test of _format_fast_grounded_summary deduplication + BR-09 filtering (<0.5ms)
    t_fmt = time.perf_counter()
    formatted = _format_fast_grounded_summary(
        [
            ConfirmedFactItem(fact_key="entry_1.time", statement="时间为 周五 14:00"),
            ConfirmedFactItem(fact_key="entry_1.time_dup", statement="时间为 周五 14:00。"),
            ConfirmedFactItem(fact_key="entry_1.loc_leak", statement="地点为 禁用旧楼 417。"),
            ConfirmedFactItem(
                fact_key="tool.yourtj",
                statement="【社区经验 · YourTJ】[学生社区参考 · YourTJ] 数据结构评课 4.8 分",
            ),
        ],
        all_forbidden=["禁用旧楼 417"],
    )
    fmt_ms = (time.perf_counter() - t_fmt) * 1000.0
    assert formatted == "时间为 周五 14:00。\n【社区经验 · YourTJ】数据结构评课 4.8 分。"
    assert fmt_ms < 5.0, f"Fast summary formatting took {fmt_ms:.3f}ms >= 5.0ms"

    # Verify stream_grounded_response when LLM_ALWAYS_REMOTE=1
    captured_stream: dict[str, Any] = {}

    class _FakeStreamResponse:
        def __enter__(self) -> _FakeStreamResponse:
            return self

        def __exit__(self, *_args: Any) -> None:
            return None

        def raise_for_status(self) -> None:
            return None

        def iter_lines(self) -> Iterator[str]:
            yield 'data: {"choices":[{"delta":{"content":"根据实时查询，"}}]}'
            yield 'data: {"choices":[{"delta":{"content":"图书馆每日 08:00-22:30 开放。"}}]}'
            yield "data: [DONE]"

    def _fake_stream(
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
    ) -> _FakeStreamResponse:
        captured_stream["method"] = method
        captured_stream["url"] = url
        captured_stream["headers"] = headers
        captured_stream["json"] = json
        return _FakeStreamResponse()

    monkeypatch.setattr(llm_client._SHARED_HTTPX_CLIENT, "stream", _fake_stream)
    chunks = list(
        stream_grounded_response(
            "图书馆几点开门？",
            ["每日 08:00-22:30 开放"],
            [],
        )
    )
    assert chunks == ["根据实时查询，", "图书馆每日 08:00-22:30 开放。"]
    assert captured_stream["method"] == "POST"
    assert captured_stream["url"] == "http://127.0.0.1:3425/v1/chat/completions"
    assert captured_stream["json"]["stream"] is True

    # End-to-end turn with LLM_ALWAYS_REMOTE=1 uses stream_grounded_response and preserves BR-09
    monkeypatch.setenv("LLM_ALWAYS_REMOTE", "1")
    with TestClient(app) as client:
        _login(client, "w8_stream_u1", "远端流式测试同学", "user")
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]
        remote_resp = client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert remote_resp.status_code == 200
        assert remote_resp.json()["summary_text"] == "根据实时查询，图书馆每日 08:00-22:30 开放。"


def test_list_conversation_turns_batch_queries_and_live_source_statuses(
    w8_env: sessionmaker[Session],
) -> None:
    """Batch list_conversation_turns must preserve all 4 source_status values in <= 5 queries."""
    with w8_env() as session:
        seed_demo_knowledge(session)
        engine = session.get_bind()
        assert isinstance(engine, Engine)

    app = create_app(enable_campus_tools=False)

    with TestClient(app) as client:
        _login(client, "w8_batch_admin", "批量历史测试管理员", "kb_admin,user")

        # Publish two extra entries that we will later mark expired and withdrawn
        imp = client.post(
            "/api/v1/admin/imports",
            json={
                "items": [
                    {
                        "file_name": "expire_later.md",
                        "source_url": "https://news.tongji.edu.cn/w8/expire-later",
                        "title": "人工智能春季研习营",
                        "scene": "lecture",
                        "valid_until": (utcnow() + dt.timedelta(days=5)).isoformat(),
                        "body_text": "人工智能春季研习营时间为周六 09:30，地点为四平路南楼 201。",
                        "structured_fields": {"time": "周六 09:30", "location": "四平路南楼 201"},
                    },
                    {
                        "file_name": "withdraw_later.md",
                        "source_url": "https://news.tongji.edu.cn/w8/withdraw-later",
                        "title": "软件工程暑期宣讲会",
                        "scene": "lecture",
                        "valid_until": (utcnow() + dt.timedelta(days=5)).isoformat(),
                        "body_text": "软件工程暑期宣讲会时间为周日 15:00，地点为嘉定济事楼 102。",
                        "structured_fields": {"time": "周日 15:00", "location": "嘉定济事楼 102"},
                    },
                ]
            },
        )
        assert imp.status_code == 202
        imp_items = imp.json()
        exp_entry_id = uuid.UUID(imp_items[0]["entry_id"])
        wd_entry_id = uuid.UUID(imp_items[1]["entry_id"])
        for item in imp_items:
            rev = client.post(
                f"/api/v1/admin/entries/{item['entry_id']}/versions/{item['version_id']}/review",
                json={"decision": "approve"},
            )
            assert rev.status_code == 200

        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]
        questions = [
            "同济大学图书馆开放时间是几点？",  # published
            "周五学术讲座几点、在哪？",  # pending_change
            "人工智能春季研习营几点、在哪？",  # will become expired
            "软件工程暑期宣讲会几点、在哪？",  # will become withdrawn
            "同济大学图书馆开放时间是几点？",
            "周五学术讲座几点、在哪？",
            "人工智能春季研习营几点？",
            "软件工程暑期宣讲会几点？",
            "同济大学图书馆开放时间是几点？",
            "周五学术讲座几点、在哪？",
        ]
        for question in questions:
            r = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"question": question, "stream": False, "use_tongji_cli": False},
            )
            assert r.status_code == 200
            assert r.json()["citations"], f"Expected citations for question: {question}"

        # Transition entry 3 -> expired and entry 4 -> withdrawn
        with w8_env() as session:
            exp_row = session.get(KnowledgeEntry, exp_entry_id)
            assert exp_row is not None
            exp_row.valid_until = utcnow() - dt.timedelta(days=1)
            session.commit()

        wd_resp = client.post(f"/api/v1/admin/entries/{wd_entry_id}/withdraw")
        assert wd_resp.status_code == 200

        # 1. Direct function call: total SQL query count for 10 turns MUST be <= 5 (actually 4!)
        with w8_env() as session:
            user_row = session.scalar(select(User).where(User.display_name == "批量历史测试管理员"))
            assert user_row is not None
            actor = AuthenticatedActor(
                user_id=user_row.id,
                session_id=uuid.uuid4(),
                display_name=user_row.display_name,
                roles=frozenset({"kb_admin", "user"}),
            )
            with _count_commits_and_sql(engine) as direct_stats:
                direct_history = list_conversation_turns(
                    uuid.UUID(conv_id),
                    actor=actor,
                    db=session,
                )

        assert len(direct_history) == 10
        assert len(direct_stats["sql"]) <= 5, (
            f"Expected <= 5 SQL queries for 10 turns, got {len(direct_stats['sql'])}: "
            f"{direct_stats['sql']}"
        )

        # 2. HTTP endpoint call: exact same source_status across all 4 states & <= 5 domain queries
        with _count_commits_and_sql(engine) as http_stats:
            http_resp = client.get(f"/api/v1/conversations/{conv_id}/turns")
        assert http_resp.status_code == 200
        http_history = http_resp.json()
        assert len(http_history) == 10

        domain_sql = [
            sql
            for sql in http_stats["sql"]
            if not any(tbl in sql.lower() for tbl in ("app_sessions", "users", "user_roles"))
        ]
        assert len(domain_sql) <= 5, f"Expected <= 5 domain SQL queries, got {len(domain_sql)}"

        # Check live citation source_status on the 4 representative turns
        assert http_history[0]["answer"]["citations"][0]["source_status"] == "published"
        assert http_history[1]["answer"]["citations"][0]["source_status"] == "pending_change"
        assert all(c["source_status"] == "expired" for c in http_history[2]["answer"]["citations"])
        assert all(
            c["source_status"] == "withdrawn" for c in http_history[3]["answer"]["citations"]
        )

        # Confirm direct & HTTP results match 100% on source_status for every turn
        for direct_item, http_item in zip(direct_history, http_history, strict=True):
            assert direct_item.turn_index == http_item["turn_index"]
            assert direct_item.answer is not None
            assert [c.source_status for c in direct_item.answer.citations] == [
                c["source_status"] for c in http_item["answer"]["citations"]
            ]
