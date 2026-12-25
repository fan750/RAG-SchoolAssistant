"""Regression tests for Wave-3 #33 Large-KB RRF retrieval under 35+ Tongji entries."""

from __future__ import annotations

import json
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.main import create_app
from app.modules.knowledge.publish.domain import ReadScope
from app.modules.knowledge.publish.read_service import (
    KnowledgeReadService,
    _expand_query_tokens,
    _score_keyword_components,
)
from app.modules.ops.service import DEFAULT_DATASET_VERSION, seed_eval_dataset
from app.persistence.demo_seed import HELP_CHANNEL_URL, seed_demo_knowledge
from app.persistence.models import DocumentChunk, KnowledgeEntry


class _AdversarialVectorGateway:
    """Adversarial mock embeddings ranking Friday-lecture chunks dead last in vector space."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            if "周五学术讲座" in text and "14:00" in text:
                # Point opposite to query vector (-1.0 cosine similarity)
                vec = [-1.0] + [0.0] * 1535
            else:
                vec = [1.0] + [0.0] * 1535
            vectors.append(vec)
        return vectors


@pytest.fixture()
def large_kb_client(
    db_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    with db_session_factory() as session:
        demo_stats = seed_demo_knowledge(session)
        eval_stats = seed_eval_dataset(session, DEFAULT_DATASET_VERSION)
        assert demo_stats["total_entries"] == 3
        assert eval_stats["total_cases"] == 50
        entry_count = session.scalar(select(func.count(KnowledgeEntry.id)))
        chunk_count = session.scalar(select(func.count(DocumentChunk.id)))
        assert entry_count is not None and entry_count >= 35
        assert chunk_count is not None and chunk_count >= 70

    app = create_app(enable_campus_tools=False)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        get_settings.cache_clear()


def _login(client: TestClient, uid: str, display_name: str, roles: str) -> None:
    resp = client.get(
        "/api/v1/auth/callback",
        params={"code": f"mock:{uid}:{display_name}:{roles}"},
        follow_redirects=False,
    )
    assert resp.status_code == 302


def test_large_kb_demo_queries_never_refuse_and_preserve_br09(
    large_kb_client: TestClient,
) -> None:
    """Prove #33 fix: 35-entry / 70-chunk KB answers all demo queries with 0 BR-09 leaks."""
    _login(large_kb_client, "w4_rag_user", "回归测试同学", "user")
    conv_resp = large_kb_client.post("/api/v1/conversations", json={})
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]

    # 1. Time-only question on Friday lecture (previously failed with result_type="refused"!)
    q1 = large_kb_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={"question": "同济大学周五学术讲座几点？", "stream": False, "use_tongji_cli": False},
    )
    assert q1.status_code == 200, q1.text
    d1 = q1.json()
    assert d1["result_type"] == "complete"
    assert d1["citations"], "Expected verified citation for Friday lecture time"
    assert any("周五 14:00" in fact["statement"] for fact in d1["confirmed_facts"])
    assert any("周五 14:00" in cite["excerpt"] for cite in d1["citations"])
    raw_d1 = json.dumps(d1, ensure_ascii=False)
    assert "嘉定校区济事楼 417" not in raw_d1
    assert "四平路校区衷和楼报告厅" not in raw_d1

    # 2. Time + pending location question on Friday lecture -> partial_pending_change, 0 BR-09 leak
    q2 = large_kb_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "同济大学周五学术讲座几点、在哪举行？",
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    assert q2.status_code == 200, q2.text
    d2 = q2.json()
    assert d2["result_type"] == "partial_pending_change"
    assert d2["citations"], "Expected verified time citation alongside pending location notice"
    assert any("周五 14:00" in fact["statement"] for fact in d2["confirmed_facts"])
    assert any(n["field"] == "location" for n in d2["pending_notices"])
    raw_d2 = json.dumps(d2, ensure_ascii=False)
    assert "嘉定校区济事楼 417" not in raw_d2
    assert "四平路校区衷和楼报告厅" not in raw_d2

    # 3. Library opening hours under 35-entry KB -> complete with verified citation
    q3 = large_kb_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "同济大学图书馆开放时间是几点？",
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    assert q3.status_code == 200, q3.text
    d3 = q3.json()
    assert d3["result_type"] == "complete"
    assert d3["citations"]
    assert any("08:00-22:30" in fact["statement"] for fact in d3["confirmed_facts"])
    assert any("08:00-22:30" in cite["excerpt"] for cite in d3["citations"])

    # 4. Pending location-only question -> pending_only with 0 BR-09 leakage
    q4 = large_kb_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "同济大学周五学术讲座在哪举行？",
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    assert q4.status_code == 200, q4.text
    d4 = q4.json()
    assert d4["result_type"] == "pending_only"
    assert d4["confirmed_facts"] == []
    assert any(n["field"] == "location" for n in d4["pending_notices"])
    raw_d4 = json.dumps(d4, ensure_ascii=False)
    assert "嘉定校区济事楼 417" not in raw_d4
    assert "四平路校区衷和楼报告厅" not in raw_d4

    # 5. Out-of-scope query (even with "同济大学" prefix) must STILL refuse cleanly
    q5 = large_kb_client.post(
        f"/api/v1/conversations/{conv_id}/turns",
        json={
            "question": "同济大学火星基地量子传送门怎么买票？",
            "stream": False,
            "use_tongji_cli": False,
        },
    )
    assert q5.status_code == 200, q5.text
    d5 = q5.json()
    assert d5["result_type"] == "refused"
    assert d5["help_entry_url"] == HELP_CHANNEL_URL


def test_boilerplate_attenuation_and_lexical_anchor_boost_under_adversarial_vectors(
    db_session: Session,
) -> None:
    """Verify boilerplate attenuation and kw_rank<=2 anchor boost beat adversarial vectors."""
    seed_demo_knowledge(db_session)
    seed_eval_dataset(db_session, DEFAULT_DATASET_VERSION)

    # Boilerplate-only overlap ("同济大学") returns 0.0 when specific tokens ("周五学术讲座") exist
    q_tokens = _expand_query_tokens("同济大学周五学术讲座几点？")
    generic_total, generic_specific = _score_keyword_components(
        q_tokens,
        "同济大学校园班车乘车指引与发车间隔说明",
        title="同济大学校园班车时刻表",
    )
    assert generic_total == 0.0
    assert generic_specific == 0.0

    # Pure boilerplate query still scores positively when no specific tokens exist
    boiler_tokens = _expand_query_tokens("同济大学公告")
    boiler_total, _ = _score_keyword_components(
        boiler_tokens,
        "同济大学官方公告栏",
        title="同济大学公告",
    )
    assert boiler_total > 0.0

    # Even with an adversarial vector gateway ranking the true lecture chunk last (cosine=-1.0),
    # the lexical anchor boost keeps kw_rank=1 inside top-5!
    scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only"}),
    )
    reader = KnowledgeReadService(db_session, model_gateway=_AdversarialVectorGateway())
    hits = reader.search("同济大学周五学术讲座几点？", scope, k=20)
    assert hits
    top5_ids = [h.chunk_id for h in hits[:5]]
    evidences = reader.read(top5_ids, scope)
    assert any(
        "周五学术讲座" in ev.source_title and "周五 14:00" in ev.chunk_text for ev in evidences
    ), f"True kw_rank=1 chunk evicted from top-5: {[ev.source_title for ev in evidences]}"

    # find_matching_entries also ranks Friday lecture #1 ahead of all 34 other Tongji entries
    matched = reader.find_matching_entries("同济大学周五学术讲座几点、在哪举行？", scope, limit=3)
    assert matched
    assert "周五学术讲座" in matched[0][1].title
    assert "location" in matched[0][0].pending_fields
