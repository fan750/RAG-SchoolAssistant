"""Discussion statistics for a bounded sample of public YourTJ new topics."""

from typing import TypedDict

from app.modules.campus_adapter.parsing import extract_block, first_non_empty_str
from app.modules.campus_adapter.runner import TongjiCliRunner, get_runner
from app.modules.campus_adapter.schemas import OFFICIAL_PORTAL_URLS, CampusServiceEnvelope

_SOURCE = OFFICIAL_PORTAL_URLS["yourtj"] + "?sort=new"
_MAX_PAGES = 3
_MAX_TOPICS = 60


class _Topic(TypedDict):
    id: str
    title: str
    category: str
    reply_count: int
    view_count: int | None
    like_count: int | None
    url: str


def fetch_community_stats(
    runner: TongjiCliRunner | None = None, *, refresh: bool = False
) -> CampusServiceEnvelope:
    """Reuse the runner's per-page cache. The CLI's updated_at is not a publication time."""
    cli = runner or get_runner()
    topics: dict[str, _Topic] = {}
    timestamps: list[str] = []
    partial = False
    for page in range(1, _MAX_PAGES + 1):
        args = ["yourtj", "topics", "--sort", "new"]
        if page > 1:
            args.extend(["--page", str(page)])
        result = cli.run(args, timeout=4, force_refresh=refresh)
        block = extract_block(result.payload, "yourtj")
        items = block.get("items")
        if result.status not in ("ok", "partial") or not isinstance(items, list):
            partial = True
            break
        timestamps.append(result.fetched_at)
        partial |= result.status == "partial"
        for row in items:
            topic = _parse_topic(row)
            if topic is None:
                partial = True
                continue
            topics.setdefault(topic["id"], topic)
            if len(topics) == _MAX_TOPICS:
                break
        if len(topics) == _MAX_TOPICS or not items or not block.get("has_next"):
            break

    if not topics and partial:
        return CampusServiceEnvelope(
            status="unavailable",
            fetched_at=result.fetched_at,
            official_portal_url=_SOURCE,
            notice="暂时无法读取 YourTJ 新主题",
        )

    pages = len(timestamps)
    scope = f"YourTJ 新主题前 {pages} 页，去重后 {len(topics)} 条，按首个板块归类"
    return CampusServiceEnvelope(
        status="partial" if partial else "ok",
        fetched_at=min(timestamps),
        official_portal_url=_SOURCE,
        data={"pages_fetched": pages, "topics": list(topics.values())},
        notice=scope + ("，部分数据暂不可用" if partial else ""),
    )


def _parse_topic(row: object) -> _Topic | None:
    if not isinstance(row, dict):
        return None
    topic_id = str(row.get("id", ""))
    replies = _count(row.get("reply_count"))
    if not topic_id.isdecimal() or replies is None:
        return None
    categories = row.get("categories")
    category = categories[0] if isinstance(categories, list) and categories else ""
    return {
        "id": topic_id,
        "title": first_non_empty_str(row, ("title",)) or f"无标题话题 #{topic_id}",
        "category": (category.strip() if isinstance(category, str) else "") or "未分类",
        "reply_count": replies,
        "view_count": _count(row.get("view_count")),
        "like_count": _count(row.get("like_count")),
        "url": f"{OFFICIAL_PORTAL_URLS['yourtj']}p/post/{topic_id}",
    }


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None
