"""Idempotent realistic Tongji demo knowledge seed for local demos and E2E walkthroughs."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.ingest.service import compute_content_fingerprint
from app.modules.knowledge.publish.chunker import ChunkBuilder
from app.persistence.models import (
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    SourceSnapshot,
    utcnow,
)

HELP_CHANNEL_URL = "https://all.tongji.edu.cn/help"
FRIDAY_LECTURE_URL = "https://news.tongji.edu.cn/lectures/friday-ai-2026"
LIBRARY_GUIDE_URL = "https://lib.tongji.edu.cn/guides/campus-card-and-library"


def _persist_chunks_for_version(
    session: Session,
    version: EntryVersion,
    builder: ChunkBuilder,
    gateway: MockModelGateway,
) -> int:
    existing = session.scalars(
        select(DocumentChunk.id).where(DocumentChunk.version_id == version.id)
    ).first()
    if existing is not None:
        return 0
    embedded = builder.build_with_embeddings(version, gateway)
    for item in embedded:
        session.add(
            DocumentChunk(
                version_id=version.id,
                chunk_index=item.chunk_index,
                chunk_text=item.chunk_text,
                locator=item.locator,
                table_payload=item.table_payload,
                search_tsv=item.search_tsv,
                embedding=item.embedding,
            )
        )
    return len(embedded)


def _ensure_published_entry(
    session: Session,
    *,
    source_url: str,
    scene: str,
    title: str,
    publisher_unit: str,
    source_published_at: dt.datetime | None,
    valid_until: dt.datetime | None,
    body_text: str,
    structured_fields: dict[str, Any],
    builder: ChunkBuilder,
    gateway: MockModelGateway,
) -> tuple[KnowledgeEntry, EntryVersion, int, int, int]:
    entries_created = 0
    versions_created = 0
    chunks_created = 0

    entry = session.scalar(select(KnowledgeEntry).where(KnowledgeEntry.source_url == source_url))
    if entry is None:
        entry = KnowledgeEntry(
            source_url=source_url,
            scene=scene,
            visibility="public",
            publish_status="published",
            current_version_id=None,
            pending_fields=[],
            valid_until=valid_until,
        )
        session.add(entry)
        session.flush()
        entries_created += 1

    fingerprint = compute_content_fingerprint(
        title=title,
        body_text=body_text,
        structured_fields=structured_fields,
        publisher_unit=publisher_unit,
        source_published_at=source_published_at,
        poster_fields=None,
        poster_confidences=None,
    )
    version = session.scalar(
        select(EntryVersion).where(
            EntryVersion.entry_id == entry.id,
            EntryVersion.version_no == 1,
        )
    )
    if version is None:
        stored_fields = dict(structured_fields)
        stored_fields["_raw_text"] = body_text
        stored_fields["_media_type"] = "text/markdown"
        version = EntryVersion(
            entry_id=entry.id,
            version_no=1,
            content_fingerprint=fingerprint,
            title=title,
            publisher_unit=publisher_unit,
            source_published_at=source_published_at,
            review_status="approved",
            index_status="indexed",
            structured_fields=stored_fields,
        )
        session.add(version)
        session.flush()
        versions_created += 1

        session.add(
            SourceSnapshot(
                version_id=version.id,
                source_url=source_url,
                media_type="text/markdown",
                storage_uri=f"s3://campus-snapshots/demo/{entry.id}/v1.md",
                captured_at=utcnow(),
            )
        )

    if entry.current_version_id is None:
        entry.current_version_id = version.id
        entry.publish_status = "published"

    chunks_created += _persist_chunks_for_version(session, version, builder, gateway)
    return entry, version, entries_created, versions_created, chunks_created


def seed_demo_knowledge(session: Session) -> dict[str, int]:
    """Idempotently seed Tongji help channel, BR-09 lecture change, and library/card guide."""
    dim = get_settings().embedding_dim
    builder = ChunkBuilder(embedding_dim=dim)
    gateway = MockModelGateway(dim=dim)
    future_valid = utcnow() + dt.timedelta(days=60)

    entries_created = 0
    versions_created = 0
    chunks_created = 0

    # 1. Official Help Channel (provides valid help_entry_url for refused turns)
    help_body = (
        "# 同济大学校园信息求助与人工咨询渠道\n\n"
        "当校园智能助手暂未收录最新官方公告或存在疑问时，师生可通过同济一站式办事大厅求助入口提交咨询。\n\n"
        "人工咨询受理时间为工作日 08:00-17:00，也可拨打校园信息化服务热线获取协助。"
    )
    _, _, e1, v1, c1 = _ensure_published_entry(
        session,
        source_url=HELP_CHANNEL_URL,
        scene="guide",
        title="同济大学校园信息求助与人工咨询渠道",
        publisher_unit="同济大学信息化办公室",
        source_published_at=dt.datetime(2026, 9, 1, 2, 0, tzinfo=dt.UTC),
        valid_until=None,
        body_text=help_body,
        structured_fields={
            "is_help_channel": True,
            "time": "工作日 08:00-17:00",
            "location": "同济大学综合服务大厅及线上求助平台",
        },
        builder=builder,
        gateway=gateway,
    )
    entries_created += e1
    versions_created += v1
    chunks_created += c1

    # 2. Friday Academic Lecture (v1 published + v2 pending venue change for live BR-09 demo)
    lecture_v1_body = (
        "# 同济大学周五学术讲座：大模型与可信校园系统\n\n"
        "本次同济大学周五学术讲座时间为周五 14:00，欢迎全校师生准时参加。\n\n"
        "讲座原定地点为嘉定校区济事楼 417，现场扫码签到即可入场。"
    )
    lecture_entry, _, e2, v2_cnt, c2 = _ensure_published_entry(
        session,
        source_url=FRIDAY_LECTURE_URL,
        scene="lecture",
        title="同济大学周五学术讲座：大模型与可信校园系统",
        publisher_unit="同济大学电子与信息工程学院",
        source_published_at=dt.datetime(2026, 12, 20, 4, 0, tzinfo=dt.UTC),
        valid_until=future_valid,
        body_text=lecture_v1_body,
        structured_fields={
            "time": "周五 14:00",
            "location": "嘉定校区济事楼 417",
            "registration": "现场扫码签到入场",
        },
        builder=builder,
        gateway=gateway,
    )
    entries_created += e2
    versions_created += v2_cnt
    chunks_created += c2

    existing_v2 = session.scalar(
        select(EntryVersion).where(
            EntryVersion.entry_id == lecture_entry.id,
            EntryVersion.version_no == 2,
        )
    )
    if existing_v2 is None:
        lecture_v2_body = (
            "# 同济大学周五学术讲座：大模型与可信校园系统\n\n"
            "本次同济大学周五学术讲座时间为周五 14:00，欢迎全校师生准时参加。\n\n"
            "因参会人数较多，讲座地点调整为四平路校区衷和楼报告厅，现场扫码签到即可入场。"
        )
        v2_fields = {
            "time": "周五 14:00",
            "location": "四平路校区衷和楼报告厅",
            "registration": "现场扫码签到入场",
        }
        v2_fp = compute_content_fingerprint(
            title="同济大学周五学术讲座：大模型与可信校园系统",
            body_text=lecture_v2_body,
            structured_fields=v2_fields,
            publisher_unit="同济大学电子与信息工程学院",
            source_published_at=dt.datetime(2026, 12, 22, 8, 0, tzinfo=dt.UTC),
            poster_fields=None,
            poster_confidences=None,
        )
        v2_stored = dict(v2_fields)
        v2_stored["_raw_text"] = lecture_v2_body
        v2_stored["_media_type"] = "text/markdown"
        lecture_v2 = EntryVersion(
            entry_id=lecture_entry.id,
            version_no=2,
            content_fingerprint=v2_fp,
            title="同济大学周五学术讲座：大模型与可信校园系统",
            publisher_unit="同济大学电子与信息工程学院",
            source_published_at=dt.datetime(2026, 12, 22, 8, 0, tzinfo=dt.UTC),
            review_status="pending",
            index_status="pending",
            structured_fields=v2_stored,
        )
        session.add(lecture_v2)
        session.flush()
        versions_created += 1

        session.add(
            SourceSnapshot(
                version_id=lecture_v2.id,
                source_url=FRIDAY_LECTURE_URL,
                media_type="text/markdown",
                storage_uri=f"s3://campus-snapshots/demo/{lecture_entry.id}/v2.md",
                captured_at=utcnow(),
            )
        )
        lecture_entry.pending_fields = ["location"]

    # 3. Tongji Library & Campus Card Guide (clean complete Q&A demo with markdown table)
    library_body = (
        "# 同济大学图书馆开放时间与校园一卡通办理指南\n\n"
        "同济大学图书馆常规开放时间为每日 08:00-22:30，节假日开放安排以馆方公告为准。\n\n"
        "主要服务地点位于四平路校区图书馆总馆与嘉定校区德文图书馆。\n\n"
        "| 馆区 | 开放时间 | 主要服务 |\n"
        "| --- | --- | --- |\n"
        "| 四平路校区图书馆总馆 | 每日 08:00-22:30 | 图书借阅、自习座位预约 |\n"
        "| 嘉定校区德文图书馆 | 每日 08:00-22:30 | 图书借阅、研习室预约 |\n\n"
        "校园一卡通补办办理方式：携带有效证件至综合服务大厅一卡通窗口或自助补卡机现场办理，即时领取新卡。"
    )
    _, _, e3, v3, c3 = _ensure_published_entry(
        session,
        source_url=LIBRARY_GUIDE_URL,
        scene="guide",
        title="同济大学图书馆开放时间与校园一卡通办理指南",
        publisher_unit="同济大学图书馆与一卡通中心",
        source_published_at=dt.datetime(2026, 9, 5, 1, 0, tzinfo=dt.UTC),
        valid_until=None,
        body_text=library_body,
        structured_fields={
            "time": "每日 08:00-22:30",
            "location": "四平路校区图书馆总馆与嘉定校区德文图书馆",
            "registration": "携带有效证件至综合服务大厅一卡通窗口或自助补卡机现场办理",
        },
        builder=builder,
        gateway=gateway,
    )
    entries_created += e3
    versions_created += v3
    chunks_created += c3

    session.commit()
    return {
        "entries_created": entries_created,
        "versions_created": versions_created,
        "chunks_created": chunks_created,
        "total_entries": 3,
    }
