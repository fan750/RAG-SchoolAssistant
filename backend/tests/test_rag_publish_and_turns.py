"""End-to-end tests for DES-02, DES-03, DES-05, DES-06, DES-11, and demo seed."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.external_gateways.llm_client import synthesize_grounded_response
from app.external_gateways.mocks import MockModelGateway
from app.main import create_app
from app.modules.knowledge.ingest import router as ingest_router
from app.modules.knowledge.publish import (
    ChunkBuilder,
    KnowledgeReadService,
    ReadScope,
    set_model_gateway,
)
from app.modules.knowledge.publish import router as publish_router
from app.modules.knowledge.publish.domain import Claim, Evidence
from app.modules.qa.feedback_support import router as feedback_support_router
from app.modules.qa.orchestrator.turns import (
    router as turns_router,
)
from app.modules.qa.orchestrator.turns import (
    set_campus_tool_runner,
    set_claim_drafter,
    set_pre_commit_hook,
)
from app.persistence.demo_seed import HELP_CHANNEL_URL, seed_demo_knowledge
from app.persistence.models import (
    AnswerFeedback,
    CrawlRun,
    CrawlRunVersion,
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    ModerationTicket,
    PosterExtraction,
    QaTurn,
    ReviewRecord,
    SourceSnapshot,
    utcnow,
)


@pytest.fixture()
def rag_client(
    db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    _ = db_session_factory
    app = create_app()
    app.include_router(ingest_router)
    app.include_router(publish_router)
    app.include_router(turns_router)
    app.include_router(feedback_support_router)

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        set_model_gateway(None)
        set_campus_tool_runner(None)
        set_claim_drafter(None)
        set_pre_commit_hook(None)


def _login(client: TestClient, uid: str, display_name: str, roles: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{display_name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302


def _seed_help_channel(db: Session) -> KnowledgeEntry:
    entry = KnowledgeEntry(
        source_url=HELP_CHANNEL_URL,
        scene="guide",
        visibility="public",
        publish_status="published",
        pending_fields=[],
    )
    db.add(entry)
    db.flush()
    ver = EntryVersion(
        entry_id=entry.id,
        version_no=1,
        content_fingerprint="h" * 64,
        title="同济大学官方求助渠道",
        publisher_unit="信息化办公室",
        review_status="approved",
        index_status="indexed",
        structured_fields={
            "is_help_channel": True,
            "_raw_text": "如未查询到答案，请前往同济官方求助入口提交人工咨询。",
        },
    )
    db.add(ver)
    db.flush()
    entry.current_version_id = ver.id
    chunks = ChunkBuilder().build_with_embeddings(ver, MockModelGateway(1536))
    for item in chunks:
        db.add(
            DocumentChunk(
                version_id=ver.id,
                chunk_index=item.chunk_index,
                chunk_text=item.chunk_text,
                locator=item.locator,
                table_payload=item.table_payload,
                search_tsv=item.search_tsv,
                embedding=item.embedding,
            )
        )
    db.commit()
    return entry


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


class _FailingModelGateway:
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        raise RuntimeError("simulated vector service outage")


def test_six_step_same_url_lecture_venue_change_walkthrough(
    rag_client: TestClient,
    db_session: Session,
) -> None:
    """Full 6-step same-URL lecture venue change A -> B walkthrough from #74 §5.1."""
    _seed_help_channel(db_session)

    # Normal user cannot manage sources (403)
    _login(rag_client, "stu01", "普通同学", "user")
    assert rag_client.get("/api/v1/admin/sources").status_code == 403

    # Switch to kb_admin and test C-4 rate limit validation (< 1000ms -> 422)
    _login(rag_client, "kb01", "知识库管理员", "kb_admin,user")
    bad_source = rag_client.post(
        "/api/v1/admin/sources",
        json={
            "name": "同济新闻网讲座",
            "list_url": "https://news.tongji.edu.cn/lectures",
            "interval_minutes": 60,
            "request_delay_ms": 500,
        },
    )
    assert bad_source.status_code == 422

    # Create valid crawl source & update delay via PATCH
    src_resp = rag_client.post(
        "/api/v1/admin/sources",
        json={
            "name": "同济新闻网讲座",
            "list_url": "https://news.tongji.edu.cn/lectures",
            "interval_minutes": 60,
            "request_delay_ms": 1200,
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]
    assert len(rag_client.get("/api/v1/admin/sources").json()) == 1
    patch_resp = rag_client.patch(
        f"/api/v1/admin/sources/{source_id}",
        json={"request_delay_ms": 1500},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["request_delay_ms"] == 1500

    lecture_url = "https://news.tongji.edu.cn/lectures/friday-1"
    valid_until = (utcnow() + dt.timedelta(days=10)).isoformat()

    # Step 1: First crawl (unapproved -> first_pending)
    v1_payload = {
        "items": [
            {
                "source_url": lecture_url,
                "title": "周五学术讲座公告",
                "scene": "lecture",
                "visibility": "public",
                "publisher_unit": "电子与信息工程学院",
                "source_published_at": "2026-12-20T04:00:00Z",
                "valid_until": valid_until,
                "body_text": (
                    "周五学术讲座公告\n\n"
                    "本次讲座时间为周五 14:00，欢迎各位同学参加。\n\n"
                    "讲座地点为地点 A，请提前十分钟入场。"
                ),
                "structured_fields": {"time": "周五 14:00", "location": "地点 A"},
            }
        ]
    }
    sync1 = rag_client.post(f"/api/v1/admin/sources/{source_id}/sync", json=v1_payload)
    assert sync1.status_code == 202
    sync1_data = sync1.json()
    assert sync1_data["created_count"] == 1
    entry_id = sync1_data["items"][0]["entry_id"]
    v1_id = sync1_data["items"][0]["version_id"]

    # Verify crawl_runs, crawl_run_versions, source_snapshots were persisted
    assert len(db_session.scalars(select(CrawlRun)).all()) == 1
    assert len(db_session.scalars(select(CrawlRunVersion)).all()) == 1
    assert len(db_session.scalars(select(SourceSnapshot)).all()) == 1

    # Visitor public list must NOT expose first_pending entry
    public_step1 = rag_client.get("/api/v1/public/entries", params={"scene": "lecture"}).json()
    assert public_step1 == []

    # Open a conversation for the walkthrough
    conv_id = rag_client.post("/api/v1/conversations", json={"scene_filter": "lecture"}).json()[
        "id"
    ]
    step1_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座几点、在哪？", "stream": False, "use_tongji_cli": False},
    )
    assert step1_qa.status_code == 200
    assert step1_qa.json()["result_type"] == "refused"
    assert step1_qa.json()["help_entry_url"] == HELP_CHANNEL_URL
    assert step1_qa.json()["citations"] == []

    # Step 2: Approve v1 -> published, complete answer with 2 verified citations
    approve_v1 = rag_client.post(
        f"/api/v1/admin/entries/{entry_id}/versions/{v1_id}/review",
        json={"decision": "approve", "comment": "核对无误，同意发布 v1"},
    )
    assert approve_v1.status_code == 200
    assert approve_v1.json()["review_status"] == "approved"
    assert approve_v1.json()["index_status"] == "indexed"

    # Duplicate review on already approved version returns 409
    assert (
        rag_client.post(
            f"/api/v1/admin/entries/{entry_id}/versions/{v1_id}/review",
            json={"decision": "approve"},
        ).status_code
        == 409
    )

    public_step2 = rag_client.get("/api/v1/public/entries", params={"scene": "lecture"}).json()
    assert len(public_step2) == 1
    assert public_step2[0]["display_status"] == "published"
    assert public_step2[0]["confirmed_time"] == "周五 14:00"
    assert public_step2[0]["confirmed_location"] == "地点 A"

    step2_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座几点、在哪？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step2_qa["result_type"] == "complete"
    assert len(step2_qa["confirmed_facts"]) == 2
    assert len(step2_qa["citations"]) == 2
    assert all(len(c["excerpt"]) <= 200 for c in step2_qa["citations"])
    assert all(c["source_status"] == "published" for c in step2_qa["citations"])
    assert any("周五 14:00" in f["statement"] for f in step2_qa["confirmed_facts"])
    assert any("地点 A" in f["statement"] for f in step2_qa["confirmed_facts"])

    # Step 3: Same URL updates location A -> B, then duplicate sync (BR-02 no version bump!)
    v2_payload = {
        "items": [
            {
                "source_url": lecture_url,
                "title": "周五学术讲座公告",
                "scene": "lecture",
                "visibility": "public",
                "publisher_unit": "电子与信息工程学院",
                "source_published_at": "2026-12-21T06:00:00Z",
                "valid_until": valid_until,
                "body_text": (
                    "周五学术讲座公告\n\n"
                    "本次讲座时间为周五 14:00，欢迎各位同学参加。\n\n"
                    "讲座地点已调整为地点 B，请提前十分钟入场。"
                ),
                "structured_fields": {"time": "周五 14:00", "location": "地点 B"},
            }
        ]
    }
    sync2 = rag_client.post(f"/api/v1/admin/sources/{source_id}/sync", json=v2_payload)
    assert sync2.status_code == 202
    assert sync2.json()["updated_count"] == 1
    v2_id = sync2.json()["items"][0]["version_id"]
    assert sync2.json()["items"][0]["version_no"] == 2
    assert sync2.json()["items"][0]["pending_fields"] == ["location"]

    # Duplicate sync of identical v2 content reuses v2 without version bump
    sync2_dup = rag_client.post(f"/api/v1/admin/sources/{source_id}/sync", json=v2_payload)
    assert sync2_dup.status_code == 202
    assert sync2_dup.json()["duplicate_count"] == 1
    assert sync2_dup.json()["items"][0]["version_id"] == v2_id
    assert sync2_dup.json()["items"][0]["version_no"] == 2

    # Pending queue & version detail expose diff_summary, chunk_previews, snapshot_uris
    pending_list = rag_client.get("/api/v1/admin/reviews/pending").json()
    assert any(item["version_id"] == v2_id for item in pending_list)
    v2_detail = rag_client.get(f"/api/v1/admin/entries/{entry_id}/versions/{v2_id}").json()
    assert v2_detail["diff_summary"]["changed_fields"] == ["location"]
    assert v2_detail["diff_summary"]["current_version_id"] == v1_id
    assert len(v2_detail["chunk_previews"]) >= 3
    assert len(v2_detail["snapshot_uris"]) >= 1
    assert v2_detail["source_published_at"] is not None

    # Public card hides location (BR-09)
    public_step3 = rag_client.get("/api/v1/public/entries", params={"scene": "lecture"}).json()
    assert public_step3[0]["display_status"] == "pending_change"
    assert public_step3[0]["confirmed_time"] == "周五 14:00"
    assert public_step3[0]["confirmed_location"] is None
    assert public_step3[0]["pending_notice"] == "公告有更新，地点待核实"

    # Ask time + location -> partial_pending_change, neither A nor B leaked
    step3_both = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座几点、在哪？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step3_both["result_type"] == "partial_pending_change"
    assert len(step3_both["confirmed_facts"]) == 1
    assert "周五 14:00" in step3_both["confirmed_facts"][0]["statement"]
    assert step3_both["pending_notices"] == [
        {"field": "location", "notice": "公告有更新，地点待核实", "source_url": lecture_url}
    ]
    assert step3_both["citations"][0]["source_status"] == "pending_change"
    serialized_step3 = json.dumps(step3_both, ensure_ascii=False)
    assert "地点 A" not in serialized_step3
    assert "地点 B" not in serialized_step3

    # Ask location ONLY -> pending_only
    step3_loc = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座在哪？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step3_loc["result_type"] == "pending_only"
    assert step3_loc["confirmed_facts"] == []
    assert step3_loc["help_entry_url"] is None
    assert len(step3_loc["pending_notices"]) == 1

    # Ask time ONLY -> complete (location pending must not degrade time-only question)
    step3_time = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座几点？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step3_time["result_type"] == "complete"
    assert step3_time["pending_notices"] == []

    # Step 4: Simulate indexing failure during approve -> index_status="failed", v1 stays active
    set_model_gateway(_FailingModelGateway())
    failed_approve = rag_client.post(
        f"/api/v1/admin/entries/{entry_id}/versions/{v2_id}/review",
        json={"decision": "approve", "comment": "尝试发布 v2"},
    )
    assert failed_approve.status_code == 200
    assert failed_approve.json()["review_status"] == "pending"
    assert failed_approve.json()["index_status"] == "failed"

    db_session.expire_all()
    entry_row = db_session.get(KnowledgeEntry, uuid.UUID(entry_id))
    assert entry_row is not None
    assert str(entry_row.current_version_id) == v1_id
    assert entry_row.pending_fields == ["location"]

    # Restore healthy ModelGateway for read/retry
    set_model_gateway(MockModelGateway(1536))
    step4_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座几点、在哪？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step4_qa["result_type"] == "partial_pending_change"
    assert "地点 A" not in json.dumps(step4_qa, ensure_ascii=False)
    assert "地点 B" not in json.dumps(step4_qa, ensure_ascii=False)

    # Step 5: retry-index rebuilds to pending/indexed WITHOUT forging human approval (#74 §7.1)
    retried = rag_client.post(
        f"/api/v1/admin/entries/{entry_id}/versions/{v2_id}/retry-index",
    )
    assert retried.status_code == 200
    assert retried.json()["review_status"] == "pending"
    assert retried.json()["index_status"] == "indexed"

    # Confirm no forged "approve" ReviewRecord was created by retry-index
    v2_approvals = db_session.scalars(
        select(ReviewRecord).where(
            ReviewRecord.version_id == uuid.UUID(v2_id),
            ReviewRecord.decision == "approve",
        )
    ).all()
    assert v2_approvals == []

    # Admin now approves v2 -> atomic switch to v2 and clears pending_fields
    approve_v2 = rag_client.post(
        f"/api/v1/admin/entries/{entry_id}/versions/{v2_id}/review",
        json={"decision": "approve", "comment": "索引恢复，正式发布 v2"},
    )
    assert approve_v2.status_code == 200
    assert approve_v2.json()["review_status"] == "approved"
    assert approve_v2.json()["index_status"] == "indexed"

    public_step5 = rag_client.get("/api/v1/public/entries", params={"scene": "lecture"}).json()
    assert public_step5[0]["display_status"] == "published"
    assert public_step5[0]["confirmed_location"] == "地点 B"

    # Follow-up in the SAME conversation ("还是在 A 吗") must cite v2 with B ONLY
    step5_followup = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "还是在 A 吗？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step5_followup["result_type"] == "complete"
    assert len(step5_followup["confirmed_facts"]) == 1
    assert "地点 B" in step5_followup["confirmed_facts"][0]["statement"]
    assert "地点 A" not in step5_followup["confirmed_facts"][0]["statement"]
    assert step5_followup["citations"][0]["version_id"] == v2_id
    assert "地点 B" in step5_followup["citations"][0]["excerpt"]

    # Step 6: Manual withdrawal removes from default retrieval but preserves historical citations
    withdraw_resp = rag_client.post(f"/api/v1/admin/entries/{entry_id}/withdraw")
    assert withdraw_resp.status_code == 200
    assert withdraw_resp.json()["publish_status"] == "withdrawn"

    assert rag_client.get("/api/v1/public/entries", params={"scene": "lecture"}).json() == []
    step6_new_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "周五的讲座几点、在哪？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert step6_new_qa["result_type"] == "refused"

    # Re-opening historical turns shows previous citations now marked source_status="withdrawn"
    history = rag_client.get(f"/api/v1/conversations/{conv_id}/turns").json()
    cited_turns = [t for t in history if t["answer"] and t["answer"]["citations"]]
    assert len(cited_turns) >= 3
    assert all(
        c["source_status"] == "withdrawn" for t in cited_turns for c in t["answer"]["citations"]
    )


def test_reject_v2_does_not_restore_old_location_and_batch_imports_uc08_uc24(
    rag_client: TestClient,
    db_session: Session,
) -> None:
    _login(rag_client, "kb02", "知识管理员", "kb_admin,user")

    # Mixed batch import: markdown table + scanned PDF (no text layer) + poster + unsupported type
    batch_resp = rag_client.post(
        "/api/v1/admin/imports",
        json={
            "items": [
                {
                    "file_name": "library_schedule.md",
                    "source_url": "https://lib.tongji.edu.cn/table-guide",
                    "title": "图书馆开放时间表",
                    "scene": "guide",
                    "media_type": "text/markdown",
                    "body_text": (
                        "图书馆开放时间说明\n\n"
                        "| 馆区 | 开放时间 | 座位 |\n"
                        "| --- | --- | --- |\n"
                        "| 四平总馆 | 08:00-22:30 | 1200 |\n"
                        "| 嘉定德文馆 | 08:00-22:30 | 900 |\n"
                        "| 沪西馆 | 08:30-21:30 | 300 |\n"
                        "| 沪北馆 | 08:30-21:30 | 200 |\n"
                        "| 建筑分馆 | 09:00-21:00 | 150 |\n"
                        "| 医学分馆 | 09:00-21:00 | 180 |"
                    ),
                },
                {
                    "file_name": "scanned_notice.pdf",
                    "media_type": "application/pdf",
                    "has_text_layer": False,
                    "body_text": "",
                },
                {
                    "file_name": "lecture_poster.png",
                    "source_url": "https://news.tongji.edu.cn/posters/p1",
                    "title": "创新设计海报讲座",
                    "scene": "lecture",
                    "media_type": "image/png",
                    "body_text": "创新设计海报讲座，时间为周四 19:00。",
                    "poster_fields": {"time": "周四 19:00", "location": "设计创意学院 201"},
                    "poster_confidences": {"time": 0.96, "location": 0.62},
                },
                {
                    "file_name": "malware.exe",
                    "media_type": "application/x-msdownload",
                    "body_text": "binary",
                },
            ]
        },
    )
    assert batch_resp.status_code == 202
    tasks = batch_resp.json()
    assert [t["status"] for t in tasks] == ["parsed", "needs_manual", "parsed", "failed"]

    # UC-08: scanned PDF has version_id=None and zero chunks created
    assert tasks[1]["version_id"] is None
    scan_get = rag_client.get(f"/api/v1/admin/imports/{tasks[1]['id']}")
    assert scan_get.status_code == 200
    assert scan_get.json()["status"] == "needs_manual"
    assert db_session.scalars(select(DocumentChunk)).all() == []

    # Table chunking preserves header row across split chunks (6 rows -> 2 chunks of 5 + 1)
    tbl_entry_id = tasks[0]["entry_id"]
    tbl_ver_id = tasks[0]["version_id"]
    tbl_detail = rag_client.get(
        f"/api/v1/admin/entries/{tbl_entry_id}/versions/{tbl_ver_id}"
    ).json()
    table_chunks = [c for c in tbl_detail["chunk_previews"] if c["table_payload"] is not None]
    assert len(table_chunks) == 2
    assert table_chunks[0]["table_payload"]["headers"] == ["馆区", "开放时间", "座位"]
    assert table_chunks[1]["table_payload"]["headers"] == ["馆区", "开放时间", "座位"]

    # UC-24: poster low-confidence field (< 0.85) flagged & blocks approval until confirmed
    poster_entry_id = tasks[2]["entry_id"]
    poster_ver_id = tasks[2]["version_id"]
    assert tasks[2]["low_confidence_fields"] == ["location"]
    assert len(db_session.scalars(select(PosterExtraction)).all()) == 1

    unconfirmed_approve = rag_client.post(
        f"/api/v1/admin/entries/{poster_entry_id}/versions/{poster_ver_id}/review",
        json={"decision": "approve"},
    )
    assert unconfirmed_approve.status_code == 422
    assert unconfirmed_approve.json()["code"] == "LOW_CONFIDENCE_FIELDS_UNCONFIRMED"

    confirmed_approve = rag_client.post(
        f"/api/v1/admin/entries/{poster_entry_id}/versions/{poster_ver_id}/review",
        json={
            "decision": "approve",
            "confirmed_fields": {"location": "设计创意学院暗房报告厅"},
        },
    )
    assert confirmed_approve.status_code == 200
    assert confirmed_approve.json()["review_status"] == "approved"
    assert confirmed_approve.json()["low_confidence_fields"] == []

    # Rejecting a subsequent venue update MUST NOT restore old location A (#74 §7.1)
    v2_import = rag_client.post(
        "/api/v1/admin/imports",
        json={
            "items": [
                {
                    "file_name": "lecture_poster_v2.md",
                    "source_url": "https://news.tongji.edu.cn/posters/p1",
                    "title": "创新设计海报讲座",
                    "scene": "lecture",
                    "body_text": "创新设计海报讲座，时间为周四 19:00，地点改为暗房 305。",
                    "structured_fields": {"time": "周四 19:00", "location": "暗房 305"},
                }
            ]
        },
    ).json()
    v2_id = v2_import[0]["version_id"]
    reject_resp = rag_client.post(
        f"/api/v1/admin/entries/{poster_entry_id}/versions/{v2_id}/review",
        json={"decision": "reject", "comment": "新地点未核实"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["review_status"] == "rejected"

    # Public card MUST STILL hide old location (pending_fields NOT cleared on reject!)
    card = rag_client.get(f"/api/v1/public/entries/{poster_entry_id}").json()
    assert card["display_status"] == "pending_change"
    assert card["confirmed_location"] is None


def test_sse_streaming_citation_repair_cap_tool_hook_and_help_channel_503(
    rag_client: TestClient,
    db_session: Session,
) -> None:
    _login(rag_client, "stu02", "测试同学", "user,kb_admin")
    conv_id = rag_client.post("/api/v1/conversations", json={}).json()["id"]

    # Refused without any help channel configured MUST return 503 (never fabricate URL!)
    no_help_json = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "火星基地传送门怎么买票？", "stream": False, "use_tongji_cli": False},
    )
    assert no_help_json.status_code == 503
    assert no_help_json.json()["code"] == "HELP_CHANNEL_UNAVAILABLE"

    # Same refusal over SSE emits turn.error (no fabricated URL, no turn.completed)
    no_help_sse = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        headers={"Accept": "text/event-stream"},
        json={"question": "火星基地传送门怎么买票？", "stream": True, "use_tongji_cli": False},
    )
    assert no_help_sse.status_code == 200
    err_events = _parse_sse_events(no_help_sse.text)
    assert [name for name, _ in err_events] == ["turn.error"]
    assert err_events[0][1]["code"] == "HELP_CHANNEL_UNAVAILABLE"

    # Seed demo knowledge (includes Help Channel, BR-09 Friday Lecture, and Library Guide)
    seed_stats = seed_demo_knowledge(db_session)
    assert seed_stats["entries_created"] == 3
    assert seed_stats["versions_created"] == 4
    # Idempotency check
    seed_again = seed_demo_knowledge(db_session)
    assert seed_again["entries_created"] == 0
    assert seed_again["versions_created"] == 0
    assert seed_again["chunks_created"] == 0

    # Register mock tongji-cli tool runner (ADR-004: never writes to knowledge_entries/chunks)
    @dataclass(frozen=True, slots=True)
    class _FakeToolTrace:
        tool_name: str
        source_kind: str
        status: str
        summary_text: str
        official_url: str
        fetched_at: str

    def _fake_tool_runner(question: str, allow_personal: bool) -> list[Any]:
        assert allow_personal is True
        if "课表" in question:
            return [
                _FakeToolTrace(
                    tool_name="today",
                    source_kind="official_tongji",
                    status="ok",
                    summary_text="今日 08:00 高等数学（四平路北楼 201）",
                    official_url="https://1.tongji.edu.cn",
                    fetched_at="2026-12-25T08:00:00Z",
                )
            ]
        return []

    set_campus_tool_runner(_fake_tool_runner)
    entries_before = len(db_session.scalars(select(KnowledgeEntry)).all())
    chunks_before = len(db_session.scalars(select(DocumentChunk)).all())

    # SSE stream with live tongji-cli tool + PII redaction (UNF-04)
    sse_resp = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        headers={"Accept": "text/event-stream"},
        json={
            "question": "我学号 22512345 手机 13812345678，请问我今天的课表？",
            "stream": True,
            "use_tongji_cli": True,
        },
    )
    assert sse_resp.status_code == 200
    assert sse_resp.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse_events(sse_resp.text)
    event_names = [name for name, _ in events]
    assert event_names[0] == "turn.started"
    assert "tool.executed" in event_names
    assert "evidence.retrieved" in event_names
    assert "answer.delta" in event_names
    assert event_names[-1] == "turn.completed"

    completed_payload = events[-1][1]
    assert completed_payload["result_type"] == "complete"
    assert completed_payload["pii_sanitized_warning"] is True
    assert completed_payload["tool_traces"][0]["tool_name"] == "today"

    # Verify raw PII never persisted and personal tool payload never entered KB tables
    assert len(db_session.scalars(select(KnowledgeEntry)).all()) == entries_before
    assert len(db_session.scalars(select(DocumentChunk)).all()) == chunks_before
    turns_in_db = db_session.scalars(select(QaTurn)).all()
    assert all("22512345" not in t.sanitized_question for t in turns_in_db)
    assert all("13812345678" not in t.sanitized_question for t in turns_in_db)

    # Citation verification + at-most-once repair cap (0 -> 1, never 2!)
    repair_attempts: list[int] = []

    def _broken_then_fixed_drafter(
        question: str,
        allowed_items: list[str],
        evidences: list[Evidence],
        version_map: dict[uuid.UUID, EntryVersion],
        attempt: int,
    ) -> list[Claim]:
        _ = (question, version_map)
        repair_attempts.append(attempt)
        if attempt == 0:
            # Deliberately unsupported statement on attempt 0
            return [
                Claim(
                    fact_key="lib.time",
                    statement="时间为凌晨 03:00。",
                    candidate_chunk_ids=(evidences[0].chunk_id,),
                )
            ]
        # Repaired validly on attempt 1
        time_chunk = next((ev for ev in evidences if "08:00-22:30" in ev.chunk_text), evidences[0])
        return [
            Claim(
                fact_key="lib.time",
                statement="时间为 每日 08:00-22:30。",
                candidate_chunk_ids=(time_chunk.chunk_id,),
            )
        ]

    set_claim_drafter(_broken_then_fixed_drafter)
    repaired_resp = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "图书馆开放时间是几点？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert repair_attempts == [0, 1]
    assert repaired_resp["repair_count"] == 1
    assert repaired_resp["result_type"] == "complete"
    assert len(repaired_resp["citations"]) == 1

    # Always-broken drafter on pending lecture: repair_count capped at 1 -> pending_only
    always_broken_attempts: list[int] = []

    def _always_broken_drafter(
        question: str,
        allowed_items: list[str],
        evidences: list[Evidence],
        version_map: dict[uuid.UUID, EntryVersion],
        attempt: int,
    ) -> list[Claim]:
        _ = (question, allowed_items, version_map)
        always_broken_attempts.append(attempt)
        return [
            Claim(
                fact_key="lec.time",
                statement="时间为周日 23:59。",
                candidate_chunk_ids=(evidences[0].chunk_id,),
            )
        ]

    set_claim_drafter(_always_broken_drafter)
    degraded_resp = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "周五学术讲座几点、在哪？",
            "stream": False,
            "use_tongji_cli": False,
        },
    ).json()
    assert always_broken_attempts == [0, 1]
    assert degraded_resp["repair_count"] == 1
    assert degraded_resp["result_type"] == "pending_only"
    assert degraded_resp["confirmed_facts"] == []
    set_claim_drafter(None)

    # Pre-commit concurrent venue-change re-check (#74 §4.4 & §5.2)
    # Create a fresh clean lecture, ask time+location, and flip pending_fields=["location"] mid-turn
    conc_import = rag_client.post(
        "/api/v1/admin/imports",
        json={
            "items": [
                {
                    "file_name": "concurrent_lecture.md",
                    "source_url": "https://news.tongji.edu.cn/lectures/concurrent-1",
                    "title": "并发切版测试讲座",
                    "scene": "lecture",
                    "body_text": (
                        "并发切版测试讲座\n\n讲座时间为周三 15:00。\n\n讲座地点为旧楼 101。"
                    ),
                    "structured_fields": {"time": "周三 15:00", "location": "旧楼 101"},
                }
            ]
        },
    ).json()
    conc_entry_id = conc_import[0]["entry_id"]
    conc_ver_id = conc_import[0]["version_id"]
    rag_client.post(
        f"/api/v1/admin/entries/{conc_entry_id}/versions/{conc_ver_id}/review",
        json={"decision": "approve"},
    )

    hook_fired = False

    def _inject_pending_change(session: Session) -> None:
        nonlocal hook_fired
        if not hook_fired:
            hook_fired = True
            target = session.get(KnowledgeEntry, uuid.UUID(conc_entry_id))
            assert target is not None
            target.pending_fields = ["location"]
            session.commit()

    set_pre_commit_hook(_inject_pending_change)
    conc_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "并发切版测试讲座几点、在哪？",
            "stream": False,
            "use_tongji_cli": False,
        },
    ).json()
    set_pre_commit_hook(None)
    assert hook_fired is True
    assert conc_qa["result_type"] == "partial_pending_change"
    assert "旧楼 101" not in json.dumps(conc_qa, ensure_ascii=False)

    # Moderation interception creates ModerationTicket and hides restricted content from history
    mod_resp = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "__trigger_moderation__ 测试", "stream": False, "use_tongji_cli": False},
    )
    assert mod_resp.status_code == 403
    assert mod_resp.json()["code"] == "MODERATION_INTERCEPTED"
    assert len(db_session.scalars(select(ModerationTicket)).all()) == 1


def test_partial_missing_and_des06_feedback_corrections_consultations(
    rag_client: TestClient,
    db_session: Session,
) -> None:
    seed_demo_knowledge(db_session)
    _login(rag_client, "kb03", "管理员丙", "kb_admin,user")

    # Publish a lecture with time ONLY (no location, no pending_fields) -> partial_missing
    imp = rag_client.post(
        "/api/v1/admin/imports",
        json={
            "items": [
                {
                    "file_name": "time_only_lecture.md",
                    "source_url": "https://news.tongji.edu.cn/lectures/time-only",
                    "title": "海洋科学前沿沙龙",
                    "scene": "lecture",
                    "body_text": "海洋科学前沿沙龙\n\n本次沙龙时间为周二 16:30，欢迎参加。",
                    "structured_fields": {"time": "周二 16:30"},
                }
            ]
        },
    ).json()
    rag_client.post(
        f"/api/v1/admin/entries/{imp[0]['entry_id']}/versions/{imp[0]['version_id']}/review",
        json={"decision": "approve"},
    )

    # Switch to student user A
    _login(rag_client, "stuA", "学生甲", "user")
    conv_id = rag_client.post("/api/v1/conversations", json={}).json()["id"]
    partial_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "海洋科学前沿沙龙几点、在哪？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert partial_qa["result_type"] == "partial_missing"
    assert partial_qa["unconfirmed_items"] == ["location"]
    answer_id = partial_qa["answer_id"]
    turn_id = partial_qa["turn_id"]

    # DES-06 Feedback: idempotent upsert (True -> False, still 1 DB row)
    fb1 = rag_client.put(f"/api/v1/answers/{answer_id}/feedback", json={"helpful": True})
    assert fb1.status_code == 200
    assert fb1.json()["helpful"] is True
    fb2 = rag_client.put(f"/api/v1/answers/{answer_id}/feedback", json={"helpful": False})
    assert fb2.status_code == 200
    assert fb2.json()["helpful"] is False
    assert len(db_session.scalars(select(AnswerFeedback)).all()) == 1

    # DES-06 Correction: blank description rejected with 422 (BR-12)
    blank_corr = rag_client.post(
        f"/api/v1/answers/{answer_id}/corrections",
        json={"report_type": "location_error", "description": "   "},
    )
    assert blank_corr.status_code == 422

    # Valid correction -> 201
    corr_resp = rag_client.post(
        f"/api/v1/answers/{answer_id}/corrections",
        json={"report_type": "location_error", "description": "请补充沙龙具体教室号"},
    )
    assert corr_resp.status_code == 201
    corr_id = corr_resp.json()["id"]
    assert corr_resp.json()["status"] == "pending"

    # DES-06 Consultation ticket -> 201 & visible in GET /consultations
    refused_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "完全不存在的校内神秘事项", "stream": False, "use_tongji_cli": False},
    ).json()
    assert refused_qa["result_type"] == "refused"
    assert refused_qa["help_entry_url"] == HELP_CHANNEL_URL

    consult_resp = rag_client.post(
        f"/api/v1/turns/{refused_qa['turn_id']}/consultations",
        json={"note": "麻烦人工协助查询"},
    )
    assert consult_resp.status_code == 201
    ticket_id = consult_resp.json()["id"]
    assert len(rag_client.get("/api/v1/consultations").json()) == 1

    # Other user B gets 404 on user A's answer feedback / correction / consultation (BR-08)
    _login(rag_client, "stuB", "学生乙", "user")
    assert (
        rag_client.put(f"/api/v1/answers/{answer_id}/feedback", json={"helpful": True}).status_code
        == 404
    )
    assert (
        rag_client.post(
            f"/api/v1/answers/{answer_id}/corrections",
            json={"report_type": "other", "description": "越权测试"},
        ).status_code
        == 404
    )
    assert (
        rag_client.post(
            f"/api/v1/turns/{turn_id}/consultations",
            json={"note": "越权工单"},
        ).status_code
        == 404
    )
    assert rag_client.get("/api/v1/admin/corrections").status_code == 403

    # kb_admin handles correction and replies to consultation ticket
    _login(rag_client, "kb03", "管理员丙", "kb_admin,user")
    assert len(rag_client.get("/api/v1/admin/corrections").json()) == 1
    handled = rag_client.patch(
        f"/api/v1/admin/corrections/{corr_id}",
        json={"status": "accepted", "resolution": "已登记核实计划，待补充后走正常审核流程"},
    )
    assert handled.status_code == 200
    assert handled.json()["status"] == "accepted"

    replied = rag_client.patch(
        f"/api/v1/admin/consultations/{ticket_id}",
        json={"reply_text": "您好，该事项请联系教务处综合服务窗口核实。"},
    )
    assert replied.status_code == 200
    assert replied.json()["status"] == "replied"

    # Student A sees the admin reply on GET /consultations
    _login(rag_client, "stuA", "学生甲", "user")
    my_tickets = rag_client.get("/api/v1/consultations").json()
    assert my_tickets[0]["status"] == "replied"
    assert "教务处" in my_tickets[0]["reply_text"]


def test_llm_client_mock_openai_compatible_and_timeout_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Mock provider returns None deterministically
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()
    assert synthesize_grounded_response("几点？", ["时间为周五 14:00"], []) is None

    # OpenAI-compatible provider returns grounded text on HTTP 200
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "auto/deepseek-v4.1-flash-1214")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    get_settings.cache_clear()

    captured: dict[str, Any] = {}

    def _fake_post(
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, Any],
        timeout: float,
    ) -> httpx.Response:
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        captured["timeout"] = timeout
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "根据公告，讲座时间为周五 14:00。"}}]},
        )

    monkeypatch.setattr(httpx, "post", _fake_post)
    result = synthesize_grounded_response("讲座几点？", ["讲座时间为周五 14:00"], [])
    assert result == "根据公告，讲座时间为周五 14:00。"
    assert captured["url"] == "http://127.0.0.1:3425/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer magpie-skill"
    assert captured["timeout"] == 12.0

    # Timeout / network failure falls back safely to None
    def _timeout_post(*args: Any, **kwargs: Any) -> httpx.Response:
        _ = (args, kwargs)
        raise httpx.ReadTimeout("upstream timed out")

    monkeypatch.setattr(httpx, "post", _timeout_post)
    assert synthesize_grounded_response("讲座几点？", ["讲座时间为周五 14:00"], []) is None
    get_settings.cache_clear()


def test_knowledge_read_service_rrf_and_scope_isolation(db_session: Session) -> None:
    seed_demo_knowledge(db_session)
    reader = KnowledgeReadService(db_session)
    public_scope = ReadScope(actor_user_id=None, allowed_visibility=frozenset({"public"}))

    hits = reader.search("图书馆开放时间", public_scope, k=10)
    assert hits
    assert hits[0].rrf_score > 0
    evidences = reader.read([hits[0].chunk_id], public_scope)
    assert evidences
    assert "08:00-22:30" in evidences[0].chunk_text


def test_single_paragraph_br09_isolation_superseded_409_and_expired_notices(
    rag_client: TestClient,
    db_session: Session,
) -> None:
    _seed_help_channel(db_session)
    _login(rag_client, "kb04", "管理员丁", "kb_admin,user")

    # 1. Single paragraph containing BOTH time and old location A -> excerpt must isolate time only
    src = rag_client.post(
        "/api/v1/admin/sources",
        json={
            "name": "同济公告源",
            "list_url": "https://news.tongji.edu.cn/all-notices",
            "interval_minutes": 30,
            "request_delay_ms": 1000,
        },
    ).json()
    # Empty sync body is accepted (202)
    empty_sync = rag_client.post(f"/api/v1/admin/sources/{src['id']}/sync")
    assert empty_sync.status_code == 202

    single_url = "https://news.tongji.edu.cn/notices/combined-1"
    s1 = rag_client.post(
        f"/api/v1/admin/sources/{src['id']}/sync",
        json={
            "items": [
                {
                    "source_url": single_url,
                    "title": "量子计算专题讲座",
                    "scene": "lecture",
                    "body_text": "量子计算专题讲座时间为周五 14:00，地点在旧礼堂 A。",
                    "structured_fields": {"time": "周五 14:00", "location": "旧礼堂 A"},
                }
            ]
        },
    ).json()
    eid = s1["items"][0]["entry_id"]
    v1_id = s1["items"][0]["version_id"]
    assert (
        rag_client.post(
            f"/api/v1/admin/entries/{eid}/versions/{v1_id}/review",
            json={"decision": "approve"},
        ).status_code
        == 200
    )

    # Sync v2 (location -> 新礼堂 B), then sync v3 (location -> 新礼堂 C) to test superseded 409
    s2 = rag_client.post(
        f"/api/v1/admin/sources/{src['id']}/sync",
        json={
            "items": [
                {
                    "source_url": single_url,
                    "title": "量子计算专题讲座",
                    "scene": "lecture",
                    "body_text": "量子计算专题讲座时间为周五 14:00，地点在新礼堂 B。",
                    "structured_fields": {"time": "周五 14:00", "location": "新礼堂 B"},
                }
            ]
        },
    ).json()
    v2_id = s2["items"][0]["version_id"]

    s3 = rag_client.post(
        f"/api/v1/admin/sources/{src['id']}/sync",
        json={
            "items": [
                {
                    "source_url": single_url,
                    "title": "量子计算专题讲座",
                    "scene": "lecture",
                    "body_text": "量子计算专题讲座时间为周五 14:00，地点在新礼堂 C。",
                    "structured_fields": {"time": "周五 14:00", "location": "新礼堂 C"},
                }
            ]
        },
    ).json()
    assert s3["items"][0]["version_no"] == 3

    # Reviewing superseded v2 MUST return 409
    superseded = rag_client.post(
        f"/api/v1/admin/entries/{eid}/versions/{v2_id}/review",
        json={"decision": "approve"},
    )
    assert superseded.status_code == 409
    assert superseded.json()["code"] == "VERSION_SUPERSEDED"

    # Ask over SSE: time excerpt isolates Friday 14:00 with ZERO leak of A/B/C in any SSE frame
    conv_id = rag_client.post("/api/v1/conversations", json={"scene_filter": "lecture"}).json()[
        "id"
    ]
    sse = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        headers={"Accept": "text/event-stream"},
        json={"question": "量子计算专题讲座几点、在哪？", "stream": True, "use_tongji_cli": False},
    )
    assert sse.status_code == 200
    assert "旧礼堂 A" not in sse.text
    assert "新礼堂 B" not in sse.text
    assert "新礼堂 C" not in sse.text
    events = _parse_sse_events(sse.text)
    completed = events[-1][1]
    assert completed["result_type"] == "partial_pending_change"
    assert "周五 14:00" in completed["citations"][0]["excerpt"]

    # 2. Expired entry (valid_until in past, publish_status still 'published') excluded from facts
    expired_imp = rag_client.post(
        "/api/v1/admin/imports",
        json={
            "items": [
                {
                    "file_name": "expired_event.md",
                    "source_url": "https://news.tongji.edu.cn/lectures/expired-2025",
                    "title": "往届机器人竞赛宣讲会",
                    "scene": "lecture",
                    "valid_until": (utcnow() - dt.timedelta(days=2)).isoformat(),
                    "body_text": "往届机器人竞赛宣讲会时间为周一 10:00，地点在北楼 102。",
                    "structured_fields": {"time": "周一 10:00", "location": "北楼 102"},
                }
            ]
        },
    ).json()
    rag_client.post(
        f"/api/v1/admin/entries/{expired_imp[0]['entry_id']}/versions/{expired_imp[0]['version_id']}/review",
        json={"decision": "approve"},
    )
    exp_qa = rag_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "往届机器人竞赛宣讲会几点？", "stream": False, "use_tongji_cli": False},
    ).json()
    assert exp_qa["result_type"] == "refused"
    assert exp_qa["confirmed_facts"] == []
    assert any("往届机器人竞赛宣讲会" in n for n in exp_qa["expired_notices"])

    # 3. Visitor-only role gets 403 and other user gets 404 on turns
    _login(rag_client, "vis01", "访客账号", "visitor")
    assert (
        rag_client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={"question": "测试", "stream": False},
        ).status_code
        == 403
    )
    _login(rag_client, "other01", "其他学生", "user")
    assert (
        rag_client.post(
            f"/api/v1/conversations/{conv_id}/turns",
            json={"question": "测试", "stream": False},
        ).status_code
        == 404
    )
