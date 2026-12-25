"""Tests for RAMHybridIndex LRU query-token & MockModelGateway unit-vector caches."""

from __future__ import annotations

import datetime as dt
import json
import math
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.publish.chunker import ChunkBuilder
from app.modules.knowledge.publish.domain import ReadScope
from app.modules.knowledge.publish.ram_index import (
    _MOCK_QUERY_UNIT_VEC_CACHE,
    _QUERY_CACHE_MAX_ENTRIES,
    _QUERY_TOKEN_CACHE,
    RAM_HYBRID_INDEX,
    _expand_query_tokens,
    _get_cached_query_tokens,
    _resolve_query_unit_vector,
    _score_keyword_components,
    clear_ram_query_caches,
    invalidate_ram_hybrid_index,
)
from app.modules.knowledge.publish.read_service import KnowledgeReadService
from app.modules.ops.service import DEFAULT_DATASET_VERSION, seed_eval_dataset
from app.persistence.demo_seed import seed_demo_knowledge
from app.persistence.models import DocumentChunk, EntryVersion, KnowledgeEntry, utcnow


class SpyModelGateway(MockModelGateway):
    """Subclass of MockModelGateway that records every embed_texts invocation."""

    def __init__(self, dim: int = 1536) -> None:
        super().__init__(dim=dim)
        self.calls: list[list[str]] = []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return super().embed_texts(texts)


class FailingModelGateway(MockModelGateway):
    """Subclass of MockModelGateway whose embed_texts always fails."""

    def __init__(self, dim: int = 1536) -> None:
        super().__init__(dim=dim)
        self.calls = 0

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        self.calls += 1
        raise RuntimeError("simulated embedding failure")


class _ProtocolSpyGateway:
    """Standalone ModelGateway protocol implementation (not a MockModelGateway subclass)."""

    def __init__(self, dim: int = 1536) -> None:
        self._inner = MockModelGateway(dim=dim)
        self.calls: list[list[str]] = []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return self._inner.embed_texts(texts)


def _insert_entry(
    db: Session,
    *,
    source_url: str,
    title: str,
    body_text: str,
    scene: str = "lecture",
    visibility: str = "public",
    publish_status: str = "published",
    pending_fields: list[str] | None = None,
    valid_until: dt.datetime | None = None,
    structured_fields: dict[str, object] | None = None,
    gateway: MockModelGateway | None = None,
    commit: bool = True,
) -> tuple[KnowledgeEntry, EntryVersion, list[DocumentChunk]]:
    gw = gateway or MockModelGateway()
    entry = KnowledgeEntry(
        source_url=source_url,
        scene=scene,
        visibility=visibility,
        publish_status=publish_status,
        pending_fields=list(pending_fields or []),
        valid_until=valid_until,
    )
    db.add(entry)
    db.flush()

    fields: dict[str, object] = dict(structured_fields or {})
    fields.setdefault("_raw_text", body_text)
    version = EntryVersion(
        entry_id=entry.id,
        version_no=1,
        content_fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        title=title,
        publisher_unit="测试发布单位",
        review_status="approved",
        index_status="indexed",
        structured_fields=fields,
    )
    db.add(version)
    db.flush()
    entry.current_version_id = version.id

    chunks: list[DocumentChunk] = []
    for item in ChunkBuilder().build_with_embeddings(version, gw):
        chunk = DocumentChunk(
            version_id=version.id,
            chunk_index=item.chunk_index,
            chunk_text=item.chunk_text,
            locator=item.locator,
            table_payload=item.table_payload,
            search_tsv=item.search_tsv,
            embedding=item.embedding,
        )
        db.add(chunk)
        chunks.append(chunk)

    db.flush()
    if commit:
        db.commit()
    return entry, version, chunks


def _seed_55_plus_entries(db: Session, gw: MockModelGateway) -> tuple[int, int]:
    seed_demo_knowledge(db)
    seed_eval_dataset(db, DEFAULT_DATASET_VERSION)

    existing_count = db.scalar(select(func.count(KnowledgeEntry.id))) or 0
    for idx in range(max(0, 55 - int(existing_count))):
        _insert_entry(
            db,
            source_url=f"https://news.tongji.edu.cn/qcache/entry-{idx}",
            title=f"同济大学扩展学术讲座 {idx}",
            body_text=(
                f"同济大学扩展学术讲座 {idx} 将于周四 {9 + (idx % 9)}:00 在四平路校区举行，"
                f"主题为智能系统工程专题第 {idx} 讲。\n\n"
                f"报名方式：请通过同济大学校园门户系统在线预约第 {idx} 讲席位。"
            ),
            structured_fields={"time": f"周四 {9 + (idx % 9)}:00"},
            gateway=gw,
            commit=False,
        )
    db.commit()

    total_entries = int(db.scalar(select(func.count(KnowledgeEntry.id))) or 0)
    total_chunks = int(db.scalar(select(func.count(DocumentChunk.id))) or 0)
    assert total_entries >= 55
    assert total_chunks >= 110
    return total_entries, total_chunks


def test_warm_search_and_read_latency_drops_below_0_12ms(
    db_session: Session,
) -> None:
    clear_ram_query_caches()
    gw = MockModelGateway()
    total_entries, total_chunks = _seed_55_plus_entries(db_session, gw)

    reader = KnowledgeReadService(db_session, model_gateway=gw)
    scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only"}),
    )
    query = "同济大学周五学术讲座几点？"

    # Build snapshot once before timing uncached vs warm query paths.
    warmup_hits = reader.search(query, scope, k=20)
    warmup_evs = reader.read([h.chunk_id for h in warmup_hits[:5]], scope)
    assert len(warmup_hits) == 20
    assert len(warmup_evs) == 5

    bind = db_session.get_bind()
    builds_before = RAM_HYBRID_INDEX.get_build_count(bind)
    assert builds_before >= 1

    # Baseline (uncached query token + unit vector caches, snapshot already warm).
    uncached_ms: list[float] = []
    uncached_hits_sample = warmup_hits
    uncached_evs_sample = warmup_evs
    for _ in range(30):
        clear_ram_query_caches()
        t0 = time.perf_counter()
        hits = reader.search(query, scope, k=20)
        evs = reader.read([h.chunk_id for h in hits[:5]], scope)
        uncached_ms.append((time.perf_counter() - t0) * 1000.0)
        uncached_hits_sample = hits
        uncached_evs_sample = evs

    # Warm query path (both _QUERY_TOKEN_CACHE and _MOCK_QUERY_UNIT_VEC_CACHE hit).
    warm_ms: list[float] = []
    warm_hits_sample = warmup_hits
    warm_evs_sample = warmup_evs
    for _ in range(60):
        t0 = time.perf_counter()
        hits = reader.search(query, scope, k=20)
        evs = reader.read([h.chunk_id for h in hits[:5]], scope)
        warm_ms.append((time.perf_counter() - t0) * 1000.0)
        warm_hits_sample = hits
        warm_evs_sample = evs

    assert RAM_HYBRID_INDEX.get_build_count(bind) == builds_before
    assert len(_QUERY_TOKEN_CACHE) == 1
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == 1
    assert warm_hits_sample == uncached_hits_sample
    assert warm_evs_sample == uncached_evs_sample
    assert any("周五 14:00" in ev.chunk_text for ev in warm_evs_sample)
    raw_evs = json.dumps([ev.chunk_text for ev in warm_evs_sample], ensure_ascii=False)
    assert "嘉定校区济事楼 417" not in raw_evs
    assert "四平路校区衷和楼报告厅" not in raw_evs

    baseline_median = statistics.median(uncached_ms)
    warm_median = statistics.median(warm_ms)
    assert warm_median < baseline_median, (
        f"Expected warm median ({warm_median:.4f} ms) < baseline ({baseline_median:.4f} ms)"
    )
    assert warm_median < 0.12, (
        f"Expected warm search()+read() median < 0.12 ms over {total_entries} entries "
        f"({total_chunks} chunks), got warm={warm_median:.4f} ms vs "
        f"baseline={baseline_median:.4f} ms (min={min(warm_ms):.4f}, max={max(warm_ms):.4f})"
    )


def test_cached_and_uncached_search_hits_are_100_percent_identical(
    db_session: Session,
) -> None:
    clear_ram_query_caches()
    gw = MockModelGateway()
    seed_demo_knowledge(db_session)
    seed_eval_dataset(db_session, DEFAULT_DATASET_VERSION)

    # Add edge-case entries: campus_only, internal, expired, and empty-title chunk.
    _insert_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/qcache/campus-only",
        title="同济大学校园卡补办预约指引",
        body_text="校园卡丢失请通过校园门户在线办理挂失与补办预约。",
        scene="service",
        visibility="campus_only",
        gateway=gw,
    )
    _insert_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/qcache/internal-guide",
        title="内部审核操作细则",
        body_text="内部审核操作细则仅管理员可见。",
        scene="guide",
        visibility="internal",
        gateway=gw,
    )
    expired_entry, _, _ = _insert_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/qcache/expired-seminar",
        title="同济大学过期人工智能前沿研讨会",
        body_text="同济大学过期人工智能前沿研讨会已于上月结束。",
        scene="lecture",
        visibility="public",
        valid_until=utcnow() - dt.timedelta(days=1),
        gateway=gw,
    )
    _insert_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/qcache/empty-title",
        title="",
        body_text="无标题通知正文内容包含特定关键词量子计算实验班。",
        scene="lecture",
        visibility="public",
        gateway=gw,
    )

    reader = KnowledgeReadService(db_session, model_gateway=gw)
    scopes = [
        ReadScope(actor_user_id=None, allowed_visibility=frozenset({"public", "campus_only"})),
        ReadScope(actor_user_id=None, allowed_visibility=frozenset({"public"})),
        ReadScope(
            actor_user_id=None,
            allowed_visibility=frozenset({"public", "campus_only"}),
            scene_filter="lecture",
        ),
    ]
    queries = [
        "同济大学周五学术讲座几点？",
        "同济大学周五学术讲座在哪举行？",
        "校园卡怎么报名补办预约？",
        "同济大学公告",
        "量子计算实验班",
        "讲",
        "请问一下吗？",
    ]
    modes: tuple[Literal["hybrid", "keyword_only", "vector_only"], ...] = (
        "hybrid",
        "keyword_only",
        "vector_only",
    )

    for scope in scopes:
        for query in queries:
            for mode in modes:
                clear_ram_query_caches()
                uncached_hits = reader.search(query, scope, k=20, mode=mode)
                cached_hits = reader.search(query, scope, k=20, mode=mode)
                assert cached_hits == uncached_hits, (
                    f"Mismatch for query={query!r}, mode={mode!r}, scope={scope!r}"
                )

    # Cross-check cached keyword scores against reference _score_keyword_components.
    snap = RAM_HYBRID_INDEX.get_snapshot(db_session)
    campus_scope = scopes[0]
    ref_query = "同济大学周五学术讲座几点？"
    ref_hits = reader.search(ref_query, campus_scope, k=20, mode="keyword_only")
    assert ref_hits
    active_chunks = [
        ch
        for ch in snap.chunks
        if ch.visibility in campus_scope.allowed_visibility
        and (ch.valid_until_utc is None or ch.valid_until_utc >= utcnow())
    ]
    ref_q_tokens = _expand_query_tokens(ref_query)
    ref_df: dict[str, int] = {}
    for ch in active_chunks:
        for tok in ch.body_tokens | ch.title_tokens:
            ref_df[tok] = ref_df.get(tok, 0) + 1
    ref_idf = {
        tok: math.log((len(active_chunks) + 1.0) / (cnt + 1.0)) + 0.5 for tok, cnt in ref_df.items()
    }
    for hit in ref_hits[:5]:
        ch = snap.chunks_by_id[hit.chunk_id]
        expected_kw, _ = _score_keyword_components(
            ref_q_tokens,
            ch.safe_chunk_text,
            title=ch.raw_title,
            idf_map=ref_idf,
            target_tokens=ch.body_tokens,
            title_tokens=ch.title_tokens,
        )
        assert math.isclose(hit.keyword_score, expected_kw, rel_tol=1e-12, abs_tol=1e-12)

    # Verify find_matching_entries() and find_expired_entries() parity + token cache reuse.
    for query in ("同济大学周五学术讲座几点、在哪举行？", "同济大学公告", "请问一下吗？"):
        clear_ram_query_caches()
        uncached_matches = [
            (view.entry_id, ver.id)
            for view, ver in reader.find_matching_entries(query, campus_scope, limit=5)
        ]
        assert query in _QUERY_TOKEN_CACHE
        cached_matches = [
            (view.entry_id, ver.id)
            for view, ver in reader.find_matching_entries(query, campus_scope, limit=5)
        ]
        assert cached_matches == uncached_matches

    expired_query = "同济大学过期人工智能前沿研讨会"
    clear_ram_query_caches()
    uncached_expired = [
        (e.id, v.id) for e, v in reader.find_expired_entries(expired_query, campus_scope, limit=3)
    ]
    assert expired_query in _QUERY_TOKEN_CACHE
    cached_expired = [
        (e.id, v.id) for e, v in reader.find_expired_entries(expired_query, campus_scope, limit=3)
    ]
    assert cached_expired == uncached_expired
    assert [eid for eid, _ in cached_expired] == [expired_entry.id]

    # Inspect cached feature attributes directly.
    features = _get_cached_query_tokens("同济大学周五学术讲座几点？")
    assert features.has_specific is True
    assert "时间" in features.expanded
    assert "周五" in features.raw_meaningful
    assert "同济" not in features.meaningful


def test_spy_and_failing_model_gateway_subclasses_bypass_vec_cache(
    db_session: Session,
) -> None:
    clear_ram_query_caches()
    seed_demo_knowledge(db_session)
    scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only"}),
    )
    warm_query = "同济大学周五学术讲座几点？"
    unseen_query = "同济大学图书馆开放时间是几点？"

    # 1. Populate _MOCK_QUERY_UNIT_VEC_CACHE with an exact MockModelGateway instance.
    plain_gw = MockModelGateway()
    plain_reader = KnowledgeReadService(db_session, model_gateway=plain_gw)
    plain_hits = plain_reader.search(warm_query, scope, k=10, mode="hybrid")
    assert plain_hits
    assert (warm_query, plain_gw.dim) in _MOCK_QUERY_UNIT_VEC_CACHE

    # 2. SpyModelGateway subclass MUST bypass _MOCK_QUERY_UNIT_VEC_CACHE on EVERY call.
    spy_gw = SpyModelGateway()
    assert isinstance(spy_gw, MockModelGateway)
    assert type(spy_gw) is not MockModelGateway
    spy_reader = KnowledgeReadService(db_session, model_gateway=spy_gw)

    for expected_calls in range(1, 5):
        spy_hits = spy_reader.search(warm_query, scope, k=10, mode="hybrid")
        assert len(spy_gw.calls) == expected_calls
        assert spy_gw.calls[-1] == [warm_query]
        assert spy_hits == plain_hits

    # vector_only also invokes embed_texts directly.
    vec_hits = spy_reader.search(warm_query, scope, k=5, mode="vector_only")
    assert vec_hits
    assert len(spy_gw.calls) == 5

    # keyword_only never invokes embed_texts.
    kw_hits = spy_reader.search(warm_query, scope, k=5, mode="keyword_only")
    assert kw_hits
    assert len(spy_gw.calls) == 5

    # SpyModelGateway must NOT populate _MOCK_QUERY_UNIT_VEC_CACHE on unseen queries.
    assert (unseen_query, spy_gw.dim) not in _MOCK_QUERY_UNIT_VEC_CACHE
    _ = spy_reader.search(unseen_query, scope, k=5, mode="hybrid")
    assert len(spy_gw.calls) == 6
    assert (unseen_query, spy_gw.dim) not in _MOCK_QUERY_UNIT_VEC_CACHE

    # 3. FailingModelGateway subclass MUST bypass _MOCK_QUERY_UNIT_VEC_CACHE even when
    #    (warm_query, dim) is already cached, preserving graceful degradation & error paths.
    failing_gw = FailingModelGateway()
    assert isinstance(failing_gw, MockModelGateway)
    assert type(failing_gw) is not MockModelGateway
    failing_reader = KnowledgeReadService(db_session, model_gateway=failing_gw)

    degraded_hits = failing_reader.search(warm_query, scope, k=10, mode="hybrid")
    assert failing_gw.calls == 1
    assert degraded_hits
    assert all(h.vector_rank is None for h in degraded_hits)

    degraded_hits_2 = failing_reader.search(warm_query, scope, k=10, mode="hybrid")
    assert failing_gw.calls == 2
    assert degraded_hits_2 == degraded_hits

    assert failing_reader.search(warm_query, scope, k=10, mode="vector_only") == []
    assert failing_gw.calls == 3

    # 4. Non-subclass Protocol gateway & instance-patched MockModelGateway also bypass cache.
    proto_spy = _ProtocolSpyGateway()
    proto_reader = KnowledgeReadService(db_session, model_gateway=proto_spy)
    assert proto_reader.search(warm_query, scope, k=10, mode="hybrid") == plain_hits
    assert proto_reader.search(warm_query, scope, k=10, mode="hybrid") == plain_hits
    assert len(proto_spy.calls) == 2

    patched_gw = MockModelGateway()
    patched_calls: list[list[str]] = []
    orig_embed = patched_gw.embed_texts

    def _patched_embed(texts: list[str]) -> list[list[float]]:
        patched_calls.append(list(texts))
        return orig_embed(texts)

    patched_gw.embed_texts = _patched_embed  # type: ignore[method-assign]
    patched_reader = KnowledgeReadService(db_session, model_gateway=patched_gw)
    assert patched_reader.search(warm_query, scope, k=10, mode="hybrid") == plain_hits
    assert len(patched_calls) == 1


def test_lru_eviction_512_bound_dim_keying_and_global_invalidation(
    db_session: Session,
) -> None:
    clear_ram_query_caches()
    assert len(_QUERY_TOKEN_CACHE) == 0
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == 0

    # 1. _QUERY_TOKEN_CACHE 512-entry LRU eviction + MRU promotion.
    for i in range(_QUERY_CACHE_MAX_ENTRIES):
        _get_cached_query_tokens(f"同济大学专题讲座查询 {i}")
    assert len(_QUERY_TOKEN_CACHE) == _QUERY_CACHE_MAX_ENTRIES

    # Promote query 0 to MRU; inserting query 512 must evict query 1, keeping query 0.
    _get_cached_query_tokens("同济大学专题讲座查询 0")
    _get_cached_query_tokens("同济大学专题讲座查询 512")
    assert len(_QUERY_TOKEN_CACHE) == _QUERY_CACHE_MAX_ENTRIES
    assert "同济大学专题讲座查询 0" in _QUERY_TOKEN_CACHE
    assert "同济大学专题讲座查询 1" not in _QUERY_TOKEN_CACHE
    assert "同济大学专题讲座查询 512" in _QUERY_TOKEN_CACHE

    # 2. _MOCK_QUERY_UNIT_VEC_CACHE 512-entry LRU eviction, (query, dim) keying, read-only unit vec.
    gw_16 = MockModelGateway(dim=16)
    gw_32 = MockModelGateway(dim=32)

    has_v16, vec_16 = _resolve_query_unit_vector("dim-key-query", gw_16)
    has_v32, vec_32 = _resolve_query_unit_vector("dim-key-query", gw_32)
    assert has_v16 and vec_16 is not None and vec_16.shape == (16,)
    assert has_v32 and vec_32 is not None and vec_32.shape == (32,)
    assert vec_16.dtype == np.float64 and not vec_16.flags.writeable
    assert vec_32.dtype == np.float64 and not vec_32.flags.writeable
    assert math.isclose(float(np.linalg.norm(vec_16)), 1.0, rel_tol=1e-12, abs_tol=1e-12)
    assert math.isclose(float(np.linalg.norm(vec_32)), 1.0, rel_tol=1e-12, abs_tol=1e-12)
    with pytest.raises(ValueError):
        vec_16[0] = 99.0

    clear_ram_query_caches()
    for i in range(_QUERY_CACHE_MAX_ENTRIES):
        _resolve_query_unit_vector(f"vec-query-{i}", gw_16)
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == _QUERY_CACHE_MAX_ENTRIES

    # Promote vec-query-0 to MRU; adding vec-query-512 evicts vec-query-1.
    _resolve_query_unit_vector("vec-query-0", gw_16)
    _resolve_query_unit_vector("vec-query-512", gw_16)
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == _QUERY_CACHE_MAX_ENTRIES
    assert ("vec-query-0", 16) in _MOCK_QUERY_UNIT_VEC_CACHE
    assert ("vec-query-1", 16) not in _MOCK_QUERY_UNIT_VEC_CACHE
    assert ("vec-query-512", 16) in _MOCK_QUERY_UNIT_VEC_CACHE

    # 3. Single-engine invalidate(bind) keeps query caches warm; global invalidate(None) clears.
    _get_cached_query_tokens("keep-until-global-clear")
    RAM_HYBRID_INDEX.invalidate(db_session.get_bind())
    assert len(_QUERY_TOKEN_CACHE) > 0
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) > 0

    RAM_HYBRID_INDEX.invalidate(None)
    assert len(_QUERY_TOKEN_CACHE) == 0
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == 0

    # invalidate_ram_hybrid_index() with default bind=None also clears both query caches.
    _get_cached_query_tokens("clear-via-helper")
    _resolve_query_unit_vector("clear-via-helper", gw_16)
    assert len(_QUERY_TOKEN_CACHE) == 1
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == 1
    invalidate_ram_hybrid_index()
    assert len(_QUERY_TOKEN_CACHE) == 0
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) == 0


def test_query_caches_thread_safety_under_concurrent_queries(
    db_session_factory: sessionmaker[Session],
) -> None:
    clear_ram_query_caches()
    with db_session_factory() as db:
        seed_demo_knowledge(db)
        gw = MockModelGateway()
        scope = ReadScope(
            actor_user_id=None,
            allowed_visibility=frozenset({"public", "campus_only"}),
        )
        baseline_hits = KnowledgeReadService(db, model_gateway=gw).search(
            "同济大学周五学术讲座几点？", scope, k=10
        )

    queries = [
        "同济大学周五学术讲座几点？",
        "同济大学图书馆开放时间是几点？",
        "同济大学周五学术讲座在哪举行？",
        *(f"并发压力测试查询语句 {i}" for i in range(40)),
    ]
    barrier = threading.Barrier(8)
    errors: list[BaseException] = []

    def _worker(worker_id: int) -> None:
        try:
            barrier.wait(timeout=5.0)
            local_gw: MockModelGateway = (
                SpyModelGateway() if worker_id % 4 == 0 else MockModelGateway()
            )
            with db_session_factory() as local_db:
                local_reader = KnowledgeReadService(local_db, model_gateway=local_gw)
                for step in range(30):
                    q = queries[(worker_id * 7 + step) % len(queries)]
                    hits = local_reader.search(q, scope, k=10)
                    if q == "同济大学周五学术讲座几点？":
                        assert hits == baseline_hits
                    if step % 10 == 0:
                        local_reader.find_matching_entries(q, scope, limit=3)
                        local_reader.find_expired_entries(q, scope, limit=2)
                    if worker_id == 1 and step == 15:
                        clear_ram_query_caches()
            if isinstance(local_gw, SpyModelGateway):
                assert len(local_gw.calls) == 30
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_worker, wid) for wid in range(8)]
        for fut in futures:
            fut.result()

    assert errors == []
    assert len(_QUERY_TOKEN_CACHE) <= _QUERY_CACHE_MAX_ENTRIES
    assert len(_MOCK_QUERY_UNIT_VEC_CACHE) <= _QUERY_CACHE_MAX_ENTRIES
