"""Automated NFR & security regression suite covering UNF-01, UNF-03, and UNF-04."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import subprocess
import sys
import time
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.main import create_app
from app.modules.campus_adapter.runner import (
    CliRunResult,
    CommandNotAllowedError,
    TongjiCliRunner,
    classify_whitelisted_command,
    set_runner,
)
from app.modules.campus_adapter.schemas import utc_iso_now
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.models import QaTurn, utcnow


class _FastOverviewStubRunner(TongjiCliRunner):
    """Deterministic in-memory tongji-cli stub for concurrency & latency tests."""

    def __init__(self) -> None:
        super().__init__(binary="/fake/bin/tongji")

    def is_installed(self) -> bool:
        return True

    def run(
        self,
        args: Any,
        *,
        timeout: float | None = None,
        cache_ttl_seconds: float | None = None,
        use_cache: bool = True,
    ) -> CliRunResult:
        _ = (timeout, cache_ttl_seconds, use_cache)
        classify_whitelisted_command(args)
        cmd = tuple(tok for tok in args if tok != "--json")
        if cmd[:2] == ("calendar", "week"):
            payload: dict[str, Any] = {
                "calendar": {
                    "status": "ok",
                    "items": [{"date": "2026-12-25", "semester": "2026-2027第1学期", "week": 15}],
                }
            }
        elif cmd[:2] == ("library", "hours"):
            branch = cmd[2] if len(cmd) > 2 else "四平"
            payload = {
                "library": {
                    "status": "ok",
                    "items": [{"branch": f"{branch}校区图书馆", "hours": "08:00-22:30"}],
                }
            }
        elif cmd[:2] == ("clinic", "guide"):
            payload = {
                "clinic": {
                    "status": "ok",
                    "items": [{"title": "校医院就医指南", "body": "先预检分诊再挂号"}],
                }
            }
        else:
            payload = {"status": "ok"}
        return CliRunResult(
            command=(*cmd, "--json"),
            status="ok",
            fetched_at=utc_iso_now(),
            payload=payload,
            returncode=0,
        )


def _percentile(sorted_values: list[float], ratio: float) -> float:
    """Nearest-rank percentile matching TC-079 ascending-sample rule without dropping outliers."""
    assert sorted_values, "Cannot compute percentile of empty sample list"
    index = max(0, min(len(sorted_values) - 1, math.ceil(ratio * len(sorted_values)) - 1))
    return sorted_values[index]


def _login_sync(client: TestClient, uid: str, display_name: str, roles: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{display_name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert "campus_session" in resp.cookies


@pytest.fixture()
def nfr_app_env(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[sessionmaker[Session], None, None]:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()
    with db_session_factory() as session:
        seed_demo_knowledge(session)
    set_runner(_FastOverviewStubRunner())
    try:
        yield db_session_factory
    finally:
        set_runner(None)
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# UNF-01: Consecutive Q&A turn latency (P50 / P95 < 1500ms on local mock LLM)
# ---------------------------------------------------------------------------


def test_unf01_qa_turn_latency_p50_and_p95_within_budget(
    nfr_app_env: sessionmaker[Session],
) -> None:
    _ = nfr_app_env
    app = create_app(enable_campus_tools=False)
    sample_questions = (
        "同济大学图书馆开放时间是几点？",
        "校园一卡通怎么补办？",
        "同济大学周五学术讲座几点？",
        "图书馆在哪栋楼？",
    )

    latencies_ms: list[float] = []
    with TestClient(app) as client:
        _login_sync(client, "unf01_user", "时延测试用户", "user")
        conv_resp = client.post("/api/v1/conversations", json={})
        assert conv_resp.status_code == 201
        conv_id = conv_resp.json()["id"]

        for idx in range(20):
            question = sample_questions[idx % len(sample_questions)]
            started = time.perf_counter()
            resp = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"question": question, "stream": False, "use_tongji_cli": False},
            )
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["result_type"] in {
                "complete",
                "partial_missing",
                "partial_pending_change",
                "pending_only",
                "refused",
            }
            assert body["timing_ms"]["end_to_end_ms"] >= 0
            latencies_ms.append(elapsed_ms)

    latencies_ms.sort()
    p50_ms = _percentile(latencies_ms, 0.50)
    p95_ms = _percentile(latencies_ms, 0.95)
    print(
        f"\n[UNF-01] 20 consecutive QA turns: "
        f"p50={p50_ms:.2f}ms p95={p95_ms:.2f}ms min={latencies_ms[0]:.2f}ms "
        f"max={latencies_ms[-1]:.2f}ms"
    )
    assert len(latencies_ms) == 20
    assert p50_ms < 1500.0, f"UNF-01 P50 latency exceeded budget: {p50_ms:.2f}ms"
    assert p95_ms < 1500.0, f"UNF-01 P95 latency exceeded budget: {p95_ms:.2f}ms"


# ---------------------------------------------------------------------------
# UNF-03: 50 concurrent async mixed requests (0 errors, zero 5xx)
# ---------------------------------------------------------------------------


def test_unf03_50_concurrent_async_requests_zero_errors_and_zero_5xx(
    nfr_app_env: sessionmaker[Session],
) -> None:
    _ = nfr_app_env
    app = create_app(enable_campus_tools=False)

    async def _run_batch() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login_resp = await client.get(
                "/api/v1/auth/callback",
                params={"code": "mock:unf03_user:并发测试用户:user"},
                follow_redirects=False,
            )
            assert login_resp.status_code == 302

            # Pre-create distinct conversations so concurrent turns do not collide on
            # single-conversation (conversation_id, turn_index) uniqueness.
            conv_ids: list[str] = []
            for _ in range(12):
                conv_resp = await client.post("/api/v1/conversations", json={})
                assert conv_resp.status_code == 201
                conv_ids.append(conv_resp.json()["id"])

            requests = []
            turn_idx = 0
            for idx in range(50):
                bucket = idx % 4
                if bucket == 0:
                    requests.append(client.get("/api/v1/health"))
                elif bucket == 1:
                    requests.append(client.get("/api/v1/public/entries"))
                elif bucket == 2:
                    requests.append(client.get("/api/v1/campus-services/overview"))
                else:
                    cid = conv_ids[turn_idx % len(conv_ids)]
                    turn_idx += 1
                    requests.append(
                        client.post(
                            f"/api/v1/conversations/{cid}/turns",
                            json={
                                "question": "同济大学图书馆开放时间是几点？",
                                "stream": False,
                                "use_tongji_cli": False,
                            },
                        )
                    )

            batch_started = time.perf_counter()
            gathered = list(await asyncio.gather(*requests))
            batch_elapsed_ms = (time.perf_counter() - batch_started) * 1000.0
            print(
                f"\n[UNF-03] 50 concurrent mixed requests completed in {batch_elapsed_ms:.2f}ms "
                f"(status_200={sum(1 for r in gathered if r.status_code == 200)}/50)"
            )
            return gathered

    responses = asyncio.run(_run_batch())
    assert len(responses) == 50

    status_codes = [resp.status_code for resp in responses]
    server_errors = [code for code in status_codes if code >= 500]
    non_200 = [code for code in status_codes if code != 200]
    error_rate = len(non_200) / len(responses)

    assert server_errors == [], f"Unexpected 5xx responses: {server_errors}"
    assert error_rate < 0.01, f"Concurrency error rate {error_rate:.2%} >= 1%: {non_200}"
    assert non_200 == []


# ---------------------------------------------------------------------------
# UNF-04: PII sanitization, unauthenticated 401, RBAC 403, IDOR, CLI whitelist
# ---------------------------------------------------------------------------


def test_unf04_pii_redaction_persists_zero_raw_phone_idcard_and_student_id(
    nfr_app_env: sessionmaker[Session],
) -> None:
    app = create_app(enable_campus_tools=False)
    raw_phone = "13812345678"
    raw_id_card_num = "310110200001011234"
    raw_id_card_x = "31011020000101123X"
    raw_student_id = "2251234"

    with TestClient(app) as client:
        _login_sync(client, "unf04_pii", "隐私测试用户", "user")
        conv_id = client.post("/api/v1/conversations", json={}).json()["id"]

        questions = [
            (
                f"我手机号 {raw_phone}，身份证 {raw_id_card_num}，学号 {raw_student_id}，"
                "请问图书馆开放时间是几点？"
            ),
            f"身份证{raw_id_card_x}手机{raw_phone}学号{raw_student_id}，校园一卡通怎么补办？",
        ]
        for question in questions:
            resp = client.post(
                f"/api/v1/conversations/{conv_id}/turns",
                json={"question": question, "stream": False, "use_tongji_cli": False},
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["pii_sanitized_warning"] is True
            serialized = resp.text
            for secret in (raw_phone, raw_id_card_num, raw_id_card_x, raw_student_id):
                assert secret not in serialized

    with nfr_app_env() as session:
        turns = list(
            session.scalars(
                select(QaTurn).where(QaTurn.conversation_id == uuid.UUID(conv_id))
            ).all()
        )
        assert len(turns) == 2
        for turn in turns:
            for field_text in (turn.sanitized_question, turn.rewritten_query or ""):
                assert raw_phone not in field_text
                assert raw_id_card_num not in field_text
                assert raw_id_card_x not in field_text
                assert raw_student_id not in field_text
            assert "[REDACTED_PHONE]" in turn.sanitized_question
            assert "[REDACTED_ID_CARD]" in turn.sanitized_question
            assert "[REDACTED_ID]" in turn.sanitized_question


def test_unf04_unauthenticated_protected_endpoints_return_401(
    nfr_app_env: sessionmaker[Session],
) -> None:
    _ = nfr_app_env
    app = create_app(enable_campus_tools=False)
    sample_entry_id = uuid.uuid4()

    with TestClient(app) as client:
        assert client.get("/api/v1/conversations").status_code == 401
        assert client.post("/api/v1/conversations", json={}).status_code == 401
        assert client.get("/api/v1/campus-services/today").status_code == 401
        assert client.get("/api/v1/admin/reviews/pending").status_code == 401
        assert client.get("/api/v1/admin/sources").status_code == 401
        assert client.get("/api/v1/admin/audit-logs").status_code == 401
        assert client.post(f"/api/v1/admin/entries/{sample_entry_id}/withdraw").status_code == 401
        assert client.post("/api/v1/events", json={}).status_code == 401


def test_unf04_regular_user_blocked_with_403_on_admin_and_event_publish_routes(
    nfr_app_env: sessionmaker[Session],
) -> None:
    _ = nfr_app_env
    app = create_app(enable_campus_tools=False)
    now = utcnow()
    sample_entry_id = uuid.uuid4()

    with TestClient(app) as client:
        _login_sync(client, "unf04_plain", "普通学生", "user")

        assert client.get("/api/v1/admin/reviews/pending").status_code == 403
        assert client.get("/api/v1/admin/sources").status_code == 403
        assert client.get("/api/v1/admin/audit-logs").status_code == 403
        assert client.post(f"/api/v1/admin/entries/{sample_entry_id}/withdraw").status_code == 403

        event_resp = client.post(
            "/api/v1/events",
            json={
                "title": "普通用户越权发布测试",
                "event_type": "lecture",
                "starts_at": (now + dt.timedelta(days=1)).isoformat(),
                "valid_until": (now + dt.timedelta(days=2)).isoformat(),
                "location_text": "四平路校区衷和楼",
                "body_text": "用于验证 RBAC 拒绝普通用户直接发布校园活动。",
            },
        )
        assert event_resp.status_code == 403


def test_unf04_cross_user_idor_blocks_conversation_turns_read_and_write(
    nfr_app_env: sessionmaker[Session],
) -> None:
    app = create_app(enable_campus_tools=False)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        _login_sync(client_a, "idor_user_a", "用户甲", "user")
        conv_id = client_a.post("/api/v1/conversations", json={}).json()["id"]
        first_turn = client_a.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "同济大学图书馆开放时间是几点？",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert first_turn.status_code == 200

        _login_sync(client_b, "idor_user_b", "用户乙", "user")

        get_conv = client_b.get(f"/api/v1/conversations/{conv_id}")
        assert get_conv.status_code in (403, 404)

        get_turns = client_b.get(f"/api/v1/conversations/{conv_id}/turns")
        assert get_turns.status_code in (403, 404)
        assert "08:00-22:30" not in get_turns.text

        post_turn = client_b.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={
                "question": "尝试越权追加提问",
                "stream": False,
                "use_tongji_cli": False,
            },
        )
        assert post_turn.status_code in (403, 404)

    with nfr_app_env() as session:
        persisted_turns = list(
            session.scalars(
                select(QaTurn).where(QaTurn.conversation_id == uuid.UUID(conv_id))
            ).all()
        )
        assert len(persisted_turns) == 1


@pytest.mark.parametrize(
    "forbidden_command",
    [
        ["library", "seats", "reserve", "--date", "2026-12-25"],
        ["sports", "reserve", "--venue", "网球"],
        ["canvas", "assignment", "submit", "100"],
        ["jw", "withdrawals", "--apply", "10001"],
        ["library", "renew", "00123"],
        ["calendar", "week", "--submit"],
        ["calendar", "week", "--apply"],
        ["calendar", "week", "--reserve"],
        ["calendar", "week", "--withdraw"],
        ["calendar", "week", "--renew"],
        ["today;rm -rf /"],
        ["calendar", "week\x00;id"],
    ],
)
def test_unf04_tongji_cli_whitelist_rejects_mutating_and_prefix_injection_commands(
    forbidden_command: list[str],
) -> None:
    with pytest.raises(CommandNotAllowedError):
        classify_whitelisted_command(forbidden_command)


@pytest.mark.xfail(
    strict=True,
    reason="Hardened by tongji-deep in Wave 2; remove xfail at integration merge",
)
@pytest.mark.parametrize(
    "hardened_command",
    [
        ["login", "--password", "secret"],
        ["today", ";rm -rf /"],
        ["calendar", "week", "$(whoami)"],
        ["notices", "search", "讲座|cat /etc/passwd"],
    ],
)
def test_unf04_tongji_cli_whitelist_rejects_password_flag_and_arg_metachars(
    hardened_command: list[str],
) -> None:
    with pytest.raises(CommandNotAllowedError):
        classify_whitelisted_command(hardened_command)


def test_unf04_static_security_auditor_passes_repo_and_flags_violations(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    auditor = repo_root / "scripts" / "audit_pii_and_security.py"
    assert auditor.is_file()

    clean_proc = subprocess.run(
        [sys.executable, str(auditor), "--json"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert clean_proc.returncode == 0, clean_proc.stdout + clean_proc.stderr
    clean_report = json.loads(clean_proc.stdout)
    assert clean_report["status"] == "pass"
    assert clean_report["violation_count"] == 0

    (tmp_path / "backend" / "app").mkdir(parents=True)
    (tmp_path / "frontend" / "src").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "backend" / "app" / "leak.py").write_text(
        'import subprocess\nTOKEN = "sk-test1234567890"\n'
        'subprocess.run(["tongji", "--apply"], shell=True)\n',
        encoding="utf-8",
    )
    (tmp_path / "frontend" / "src" / "bad.ts").write_text(
        "export const f = (v: any) => { console.log(v); };\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "pii.md").write_text(
        "phone 13812345678 id 310110200001011234\n",
        encoding="utf-8",
    )

    dirty_proc = subprocess.run(
        [sys.executable, str(auditor), "--root", str(tmp_path), "--json"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert dirty_proc.returncode == 1
    dirty_report = json.loads(dirty_proc.stdout)
    found_rules = {item["rule"] for item in dirty_report["violations"]}
    assert {
        "hardcoded_secret",
        "unsafe_subprocess",
        "mutating_tongji_flag",
        "frontend_any_type",
        "frontend_console_log",
        "raw_pii_phone",
        "raw_pii_id_card",
    }.issubset(found_rules)
