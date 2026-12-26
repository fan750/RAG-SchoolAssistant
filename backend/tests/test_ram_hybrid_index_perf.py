"""Performance, RRF parity, BR-09 isolation, and cache coherence tests for RAMHybridIndex."""

from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
import statistics
import time
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.publish.chunker import ChunkBuilder
from app.modules.knowledge.publish.domain import ReadScope
from app.modules.knowledge.publish.ram_index import (
    RAM_HYBRID_INDEX,
    RRF_K0,
    invalidate_ram_hybrid_index,
)
from app.modules.knowledge.publish.read_service import KnowledgeReadService
from app.modules.knowledge.publish.schemas import VersionReviewRequest
from app.modules.knowledge.publish.service import review_version, withdraw_entry
from app.modules.ops.service import DEFAULT_DATASET_VERSION, seed_eval_dataset
from app.persistence.database import build_engine
from app.persistence.demo_seed import FRIDAY_LECTURE_URL, HELP_CHANNEL_URL, seed_demo_knowledge
from app.persistence.models import (
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    QaConversation,
    QaTurn,
    User,
    utcnow,
)


class _SpyModelGateway:
    def __init__(self, inner: MockModelGateway | None = None) -> None:
        self._inner = inner or MockModelGateway()
        self.calls: list[list[str]] = []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return self._inner.embed_texts(texts)


class _FailingModelGateway:
    def __init__(self) -> None:
        self.calls = 0

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        self.calls += 1
        raise RuntimeError("embedding upstream unavailable")


def _insert_published_entry(
    db: Session,
    *,
    source_url: str,
    title: str,
    body_text: str,
    scene: str = "lecture",
    visibility: str = "public",
    pending_fields: list[str] | None = None,
    valid_until: dt.datetime | None = None,
    structured_fields: dict[str, object] | None = None,
    table_payload: dict[str, object] | None = None,
    gateway: MockModelGateway | None = None,
    commit: bool = True,
) -> tuple[KnowledgeEntry, EntryVersion, list[DocumentChunk]]:
    gw = gateway or MockModelGateway()
    entry = KnowledgeEntry(
        source_url=source_url,
        scene=scene,
        visibility=visibility,
        publish_status="published",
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
    if table_payload is not None:
        vec = gw.embed_texts([body_text])[0]
        chunk = DocumentChunk(
            version_id=version.id,
            chunk_index=0,
            chunk_text=body_text,
            locator="表格第 1 表第 1-2 行",
            table_payload=table_payload,
            search_tsv=title,
            embedding=vec,
        )
        db.add(chunk)
        chunks.append(chunk)
    else:
        builder = ChunkBuilder()
        for item in builder.build_with_embeddings(version, gw):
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


def test_sqlite_pragmas_enabled_for_file_and_memory_engines(tmp_path: Path) -> None:
    db_file = tmp_path / "wal_perf.db"
    file_engine = build_engine(f"sqlite+pysqlite:///{db_file}")
    try:
        with file_engine.connect() as conn:
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            assert str(conn.exec_driver_sql("PRAGMA journal_mode").scalar()).lower() == "wal"
            assert conn.exec_driver_sql("PRAGMA synchronous").scalar() == 1
            assert conn.exec_driver_sql("PRAGMA temp_store").scalar() == 2
            assert conn.exec_driver_sql("PRAGMA cache_size").scalar() == -64000
            assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000
            mmap_size = conn.exec_driver_sql("PRAGMA mmap_size").scalar()
            assert mmap_size is not None and int(mmap_size) >= 0
    finally:
        file_engine.dispose()

    mem_engine = build_engine("sqlite+pysqlite:///:memory:")
    try:
        with mem_engine.connect() as conn:
            assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            assert conn.exec_driver_sql("PRAGMA synchronous").scalar() == 1
            assert conn.exec_driver_sql("PRAGMA temp_store").scalar() == 2
            assert conn.exec_driver_sql("PRAGMA cache_size").scalar() == -64000
            assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000
    finally:
        mem_engine.dispose()


def test_ram_hybrid_index_search_and_read_latency_over_50_entries(
    db_session: Session,
) -> None:
    seed_demo_knowledge(db_session)
    seed_eval_dataset(db_session, DEFAULT_DATASET_VERSION)

    existing_count = db_session.scalar(select(func.count(KnowledgeEntry.id))) or 0
    gw = MockModelGateway()
    for idx in range(max(0, 55 - int(existing_count))):
        _insert_published_entry(
            db_session,
            source_url=f"https://news.tongji.edu.cn/perf/entry-{idx}",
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
    db_session.commit()

    total_entries = db_session.scalar(select(func.count(KnowledgeEntry.id)))
    total_chunks = db_session.scalar(select(func.count(DocumentChunk.id)))
    assert total_entries is not None and total_entries >= 55
    assert total_chunks is not None and total_chunks >= 100

    reader = KnowledgeReadService(db_session, model_gateway=gw)
    scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only"}),
    )

    # Warmup builds the per-Engine RAMHybridIndex snapshot once.
    warm_hits = reader.search("同济大学周五学术讲座几点？", scope, k=20)
    warm_evidences = reader.read([h.chunk_id for h in warm_hits[:5]], scope)
    assert len(warm_hits) == 20
    assert len(warm_evidences) == 5
    assert any("周五 14:00" in ev.chunk_text for ev in warm_evidences)
    raw_warm = json.dumps([ev.chunk_text for ev in warm_evidences], ensure_ascii=False)
    assert "嘉定校区济事楼 417" not in raw_warm
    assert "四平路校区衷和楼报告厅" not in raw_warm

    bind = db_session.get_bind()
    builds_before = RAM_HYBRID_INDEX.get_build_count(bind)
    assert builds_before >= 1

    durations_ms: list[float] = []
    for _ in range(25):
        t0 = time.perf_counter()
        hits = reader.search("同济大学周五学术讲座几点？", scope, k=20)
        evidences = reader.read([h.chunk_id for h in hits[:5]], scope)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert len(hits) == 20
        assert len(evidences) == 5
        assert any("周五 14:00" in ev.chunk_text for ev in evidences)
        durations_ms.append(elapsed_ms)

    assert RAM_HYBRID_INDEX.get_build_count(bind) == builds_before
    median_ms = statistics.median(durations_ms)
    assert median_ms < 25.0, (
        f"Expected median search()+read() < 25.0 ms over {total_entries} entries "
        f"({total_chunks} chunks), got {median_ms:.3f} ms "
        f"(min={min(durations_ms):.3f}, max={max(durations_ms):.3f})"
    )


def test_ram_hybrid_index_br09_visibility_gateway_and_dynamic_expiry_parity(
    db_session: Session,
) -> None:
    seed_demo_knowledge(db_session)
    gw = MockModelGateway()

    # 1. Pending location entry with table_payload + forbidden value in title
    pending_entry, _pending_ver, pending_chunks = _insert_published_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/perf/br09-table",
        title="人工智能研讨会（旧楼 305）",
        body_text="人工智能研讨会将于周六 09:30 在旧楼 305 举行。",
        scene="lecture",
        visibility="campus_only",
        pending_fields=["location"],
        structured_fields={"time": "周六 09:30", "location": "旧楼 305"},
        table_payload={
            "headers": ["环节", "时间", "地点"],
            "rows": [
                ["开场报告", "周六 09:30", "旧楼 305"],
                ["圆桌讨论", "周六 11:00", "大礼堂"],
            ],
        },
        gateway=gw,
    )
    # Add an unreviewed v2 pending version with new location B that must ALSO be stripped
    v2_pending = EntryVersion(
        entry_id=pending_entry.id,
        version_no=2,
        content_fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        title="人工智能研讨会（新馆 808）",
        review_status="pending",
        index_status="pending",
        structured_fields={"time": "周六 09:30", "location": "新馆 808"},
    )
    db_session.add(v2_pending)

    # 2. Internal-only entry
    internal_entry, _internal_ver, internal_chunks = _insert_published_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/perf/internal-only",
        title="校内行政内部保密流程指南",
        body_text="校内行政内部保密流程指南仅面向管理员内部可见。",
        scene="guide",
        visibility="internal",
        gateway=gw,
    )

    # 3. Short-lived entry expiring without any DB write (generous TTL for coverage runs)
    expiring_entry, _expiring_ver, expiring_chunks = _insert_published_entry(
        db_session,
        source_url="https://news.tongji.edu.cn/perf/short-ttl",
        title="超短有效期量子前沿快闪讲座",
        body_text="超短有效期量子前沿快闪讲座时间为周日 19:00。",
        scene="lecture",
        visibility="public",
        valid_until=utcnow() + dt.timedelta(milliseconds=450),
        structured_fields={"time": "周日 19:00"},
        gateway=gw,
    )

    public_scope = ReadScope(actor_user_id=None, allowed_visibility=frozenset({"public"}))
    campus_scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only"}),
    )
    internal_scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only", "internal"}),
    )

    spy_gw = _SpyModelGateway(gw)
    reader = KnowledgeReadService(db_session, model_gateway=spy_gw)

    # Visibility isolation
    assert reader.current(pending_entry.id, public_scope) is None
    assert reader.current(pending_entry.id, campus_scope) is not None
    assert reader.current(internal_entry.id, campus_scope) is None
    assert reader.current(internal_entry.id, internal_scope) is not None
    assert reader.read([internal_chunks[0].id], campus_scope) == []
    assert len(reader.read([internal_chunks[0].id], internal_scope)) == 1
    assert reader.lookup_help_channel(public_scope) == HELP_CHANNEL_URL

    # BR-09 stripping on text, title, and table_payload + mutation safety of cloned payload
    evidences = reader.read([pending_chunks[0].id], campus_scope)
    assert len(evidences) == 1
    ev = evidences[0]
    assert "周六 09:30" in ev.chunk_text
    assert "旧楼 305" not in ev.chunk_text
    assert "新馆 808" not in ev.chunk_text
    assert "旧楼 305" not in ev.source_title
    assert ev.table_payload is not None
    assert ev.table_payload["headers"] == ["环节", "时间"]
    assert all("旧楼 305" not in cell for row in ev.table_payload["rows"] for cell in row)
    # Mutating returned table_payload must not corrupt cached snapshot
    ev.table_payload["headers"].append("MUTATED")
    ev_again = reader.read([pending_chunks[0].id], campus_scope)[0]
    assert ev_again.table_payload is not None
    assert ev_again.table_payload["headers"] == ["环节", "时间"]

    # Spy gateway call contract across modes + exact RRF math verification
    spy_gw.calls.clear()
    kw_hits = reader.search("人工智能研讨会几点？", campus_scope, k=10, mode="keyword_only")
    assert spy_gw.calls == []
    assert kw_hits and kw_hits[0].chunk_id == pending_chunks[0].id
    assert kw_hits[0].vector_rank is None

    hyb_hits = reader.search("人工智能研讨会几点？", campus_scope, k=10, mode="hybrid")
    assert len(spy_gw.calls) == 1
    top_hit = next(h for h in hyb_hits if h.chunk_id == pending_chunks[0].id)
    assert top_hit.keyword_rank is not None
    expected_rrf = (1.0 / (RRF_K0 + top_hit.keyword_rank)) + (
        1.0 / (RRF_K0 + top_hit.vector_rank) if top_hit.vector_rank is not None else 0.0
    )
    if top_hit.keyword_rank <= 2:
        expected_rrf += 1.0 / (RRF_K0 + top_hit.keyword_rank)
    assert math.isclose(top_hit.rrf_score, expected_rrf, rel_tol=1e-12, abs_tol=1e-12)

    vec_hits = reader.search("人工智能研讨会", campus_scope, k=5, mode="vector_only")
    assert len(spy_gw.calls) == 2
    assert vec_hits and all(h.keyword_rank is None for h in vec_hits)

    # Failing gateway degrades gracefully in hybrid and returns [] in vector_only
    failing_gw = _FailingModelGateway()
    failing_reader = KnowledgeReadService(db_session, model_gateway=failing_gw)
    degraded_hits = failing_reader.search("人工智能研讨会几点？", campus_scope, k=10, mode="hybrid")
    assert failing_gw.calls == 1
    assert degraded_hits and degraded_hits[0].chunk_id == pending_chunks[0].id
    assert failing_reader.search("人工智能研讨会", campus_scope, k=10, mode="vector_only") == []
    assert failing_gw.calls == 2

    # Microsecond-exact dynamic valid_until expiry without any DB mutation or cache rebuild
    builds_before_expiry = RAM_HYBRID_INDEX.get_build_count(db_session.get_bind())
    assert reader.current(expiring_entry.id, public_scope) is not None
    assert reader.read([expiring_chunks[0].id], public_scope)
    assert reader.find_expired_entries("超短有效期量子前沿快闪讲座", public_scope) == []

    time.sleep(0.5)

    assert RAM_HYBRID_INDEX.get_build_count(db_session.get_bind()) == builds_before_expiry
    assert reader.current(expiring_entry.id, public_scope) is None
    assert reader.read([expiring_chunks[0].id], public_scope) == []
    assert all(
        h.entry_id != expiring_entry.id
        for h in reader.search("超短有效期量子前沿快闪讲座", public_scope, k=20)
    )
    assert all(
        view.entry_id != expiring_entry.id
        for view, _ in reader.find_matching_entries("超短有效期量子前沿快闪讲座", public_scope)
    )
    expired_found = reader.find_expired_entries("超短有效期量子前沿快闪讲座", public_scope)
    assert len(expired_found) == 1
    exp_orm_entry, exp_orm_ver = expired_found[0]
    assert isinstance(exp_orm_entry, KnowledgeEntry)
    assert isinstance(exp_orm_ver, EntryVersion)
    assert exp_orm_entry.id == expiring_entry.id


def test_ram_hybrid_index_automatic_coherence_across_orm_flush_commit_and_raw_sql(
    db_session_factory: sessionmaker[Session],
) -> None:
    scope = ReadScope(
        actor_user_id=None,
        allowed_visibility=frozenset({"public", "campus_only"}),
    )
    gw = MockModelGateway()

    with db_session_factory() as db:
        seed_demo_knowledge(db)
        entry, _ver, chunks = _insert_published_entry(
            db,
            source_url="https://news.tongji.edu.cn/perf/coherence-1",
            title="海洋工程创新论坛",
            body_text="海洋工程创新论坛时间为周三 15:00，地点在海洋楼 501。",
            structured_fields={"time": "周三 15:00", "location": "海洋楼 501"},
            gateway=gw,
        )
        entry_id = entry.id
        chunk_id = chunks[0].id

        reader = KnowledgeReadService(db, model_gateway=gw)
        initial_ev = reader.read([chunk_id], scope)
        assert len(initial_ev) == 1
        assert "海洋楼 501" in initial_ev[0].chunk_text

        # 1. Non-tracked writes (QaTurn commit) MUST NOT trigger a RAMHybridIndex rebuild.
        builds_after_warm = RAM_HYBRID_INDEX.get_build_count(db.get_bind())
        user = User(campus_uid_hash="hash-coherence-user", display_name="测试同学")
        db.add(user)
        db.flush()
        conv = QaConversation(owner_user_id=user.id)
        db.add(conv)
        db.flush()
        db.add(
            QaTurn(
                conversation_id=conv.id,
                turn_index=1,
                sanitized_question="海洋工程创新论坛几点？",
                verification_status="completed",
                repair_count=0,
            )
        )
        db.commit()
        assert reader.read([chunk_id], scope)
        assert RAM_HYBRID_INDEX.get_build_count(db.get_bind()) == builds_after_warm

        # 2. Direct ORM db.add() + db.commit() is immediately visible without manual invalidation.
        added_entry, _added_ver, added_chunks = _insert_published_entry(
            db,
            source_url="https://news.tongji.edu.cn/perf/coherence-2",
            title="航天推进剂专题报告",
            body_text="航天推进剂专题报告时间为周四 10:30，地点在航空馆 201。",
            structured_fields={"time": "周四 10:30", "location": "航空馆 201"},
            gateway=gw,
            commit=True,
        )
        assert reader.current(added_entry.id, scope) is not None
        hits_added = reader.search("航天推进剂专题报告几点？", scope, k=10)
        assert any(h.chunk_id == added_chunks[0].id for h in hits_added)

        # 3. Unflushed dirty mutation (entry.pending_fields = ["location"]) is immediately visible
        #    on the mutating session without leaking uncommitted state to another session.
        entry.pending_fields = ["location"]
        ev_dirty = reader.read([chunk_id], scope)
        assert len(ev_dirty) == 1
        assert "周三 15:00" in ev_dirty[0].chunk_text
        assert "海洋楼 501" not in ev_dirty[0].chunk_text

        with db_session_factory() as other_db:
            other_reader = KnowledgeReadService(other_db, model_gateway=gw)
            other_ev = other_reader.read([chunk_id], scope)
            assert len(other_ev) == 1
            assert "海洋楼 501" in other_ev[0].chunk_text

        # 4. Committing entry.pending_fields makes the BR-09 strip visible across ALL sessions.
        db.commit()
        with db_session_factory() as other_db:
            other_reader = KnowledgeReadService(other_db, model_gateway=gw)
            other_ev = other_reader.read([chunk_id], scope)
            assert len(other_ev) == 1
            assert "海洋楼 501" not in other_ev[0].chunk_text
            assert "周三 15:00" in other_ev[0].chunk_text

        # 5. Flushed-but-uncommitted db.add() + db.flush() is visible to mutating session,
        #    isolated from other sessions, and undone cleanly by db.rollback().
        uncommitted_entry, _uv, uncommitted_chunks = _insert_published_entry(
            db,
            source_url="https://news.tongji.edu.cn/perf/uncommitted-flush",
            title="未提交刷新量子光学研讨会",
            body_text="未提交刷新量子光学研讨会时间为周五 08:30。",
            gateway=gw,
            commit=False,
        )
        assert reader.current(uncommitted_entry.id, scope) is not None
        assert reader.read([uncommitted_chunks[0].id], scope)
        with db_session_factory() as other_db:
            assert (
                KnowledgeReadService(other_db, model_gateway=gw).current(
                    uncommitted_entry.id, scope
                )
                is None
            )
        db.rollback()
        assert reader.current(uncommitted_entry.id, scope) is None

        # 6. Publish service review_version (approve) & withdraw_entry invalidate immediately.
        friday = db.scalar(
            select(KnowledgeEntry).where(KnowledgeEntry.source_url == FRIDAY_LECTURE_URL)
        )
        assert friday is not None
        pending_v2 = db.scalar(
            select(EntryVersion).where(
                EntryVersion.entry_id == friday.id,
                EntryVersion.review_status == "pending",
            )
        )
        assert pending_v2 is not None
        review_version(
            db,
            user.id,
            friday.id,
            pending_v2.id,
            VersionReviewRequest(decision="approve", comment="确认新地点"),
            gateway=gw,
        )
        friday_view = reader.current(friday.id, scope)
        assert friday_view is not None
        assert friday_view.pending_fields == frozenset()

        withdraw_entry(db, user.id, added_entry.id)
        assert reader.current(added_entry.id, scope) is None

        # 7. External raw sqlite3 connection commit is detected via PRAGMA data_version.
        bind = db.get_bind()
        db_url_str = str(bind.engine.url)
        db_file_path = bind.engine.url.database

        # Reset pending_fields back to [] first so we can verify external raw SQL sets it.
        reloaded = db.get(KnowledgeEntry, entry_id)
        assert reloaded is not None
        reloaded.pending_fields = []
        db.commit()

    with db_session_factory() as reader_db:
        r_before = KnowledgeReadService(reader_db, model_gateway=gw).read([chunk_id], scope)
        assert len(r_before) == 1
        assert "海洋楼 501" in r_before[0].chunk_text

    if db_url_str.startswith("sqlite") and db_file_path:
        # Mutate directly via a separate sqlite3 connection bypassing SQLAlchemy completely!
        raw_conn = sqlite3.connect(db_file_path)
        try:
            raw_conn.execute(
                "UPDATE knowledge_entries SET pending_fields = ? WHERE source_url = ?",
                ('["location"]', "https://news.tongji.edu.cn/perf/coherence-1"),
            )
            raw_conn.commit()
        finally:
            raw_conn.close()

        with db_session_factory() as fresh_db:
            r_after = KnowledgeReadService(fresh_db, model_gateway=gw).read([chunk_id], scope)
            assert len(r_after) == 1
            assert "海洋楼 501" not in r_after[0].chunk_text
            assert "周三 15:00" in r_after[0].chunk_text

            # Explicit invalidate_ram_hybrid_index() works cleanly both targeted and globally.
            invalidate_ram_hybrid_index(fresh_db.get_bind())
            invalidate_ram_hybrid_index()
            assert (
                KnowledgeReadService(fresh_db, model_gateway=gw).current(entry_id, scope)
                is not None
            )
    else:
        with db_session_factory() as fresh_db:
            invalidate_ram_hybrid_index(fresh_db.get_bind())
            invalidate_ram_hybrid_index()
            assert (
                KnowledgeReadService(fresh_db, model_gateway=gw).current(entry_id, scope)
                is not None
            )
