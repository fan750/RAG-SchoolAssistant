"""Read public YourTJ discussion titles by publication period, without post bodies."""

import datetime as dt
import re
import xml.etree.ElementTree as ET
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from time import sleep

import httpx

from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.campus_adapter.schemas import OFFICIAL_PORTAL_URLS

_SOURCE = OFFICIAL_PORTAL_URLS["yourtj"]
_CLIENT = httpx.Client(base_url=_SOURCE, headers={"User-Agent": "tongji-cli"}, timeout=5.0)
_TOPIC = re.compile(
    r"^- \[(.*?)\]\(https://f\.yourtj\.de/p/posts/([0-9]+)\.md\)"
    r"(?:: Categories: ([^,.\n]+))?"
)
_PUBLISHED = re.compile(rb'<meta\s+property="article:published_time"\s+content="([^"]+)"')


class CommunityHistoryUnavailable(Exception):
    """The public index or its publication boundaries could not be verified."""


@dataclass(frozen=True, slots=True)
class HistoryTopic:
    id: str
    title: str
    category: str


@dataclass(frozen=True, slots=True)
class HistoryWindow:
    days: int
    start_date: dt.date
    end_date: dt.date
    previous_start_date: dt.date
    current: tuple[HistoryTopic, ...]
    previous: tuple[HistoryTopic, ...] | None
    partial: bool


@dataclass(frozen=True, slots=True)
class CommunityHistory:
    fetched_at: str
    windows: tuple[HistoryWindow, ...]


@dataclass(frozen=True, slots=True)
class _Boundary:
    count: int
    start_date: dt.date
    complete: bool


def read_community_history(*, refresh: bool = False) -> CommunityHistory:
    now = dt.datetime.now(dt.UTC)
    today = now.astimezone(SHANGHAI_TZ).date()
    with ThreadPoolExecutor(max_workers=2) as pool:
        sitemap = pool.submit(_daily_hints, today)
        try:
            topics = parse_index(_read("llms.txt", refresh=refresh).decode())
            modified = sitemap.result()
        except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
            raise CommunityHistoryUnavailable("未能读取 YourTJ 公开索引") from exc
        checks = {
            days: pool.submit(_boundary, topics, modified, today - dt.timedelta(days=days - 1))
            for days in (7, 14, 30, 60)
        }
        bounds = {days: job.result() for days, job in checks.items()}
    windows = []
    for days in (7, 30):
        current, previous = bounds[days], bounds[2 * days]
        if current is None:
            continue
        previous_start = today - dt.timedelta(days=2 * days - 1)
        prior = None
        if current.complete and previous and previous.complete:
            prior = topics[current.count : previous.count]
        windows.append(
            HistoryWindow(
                days=days,
                start_date=current.start_date,
                end_date=today,
                previous_start_date=previous_start,
                current=topics[: current.count],
                previous=prior,
                partial=not current.complete,
            )
        )
    if not windows:
        raise CommunityHistoryUnavailable("无法核实 YourTJ 发帖日期")
    return CommunityHistory(now.isoformat().replace("+00:00", "Z"), tuple(windows))


def parse_index(text: str) -> tuple[HistoryTopic, ...]:
    """The new-topic index is ordered by descending ID. Ignore the synopsis after categories."""
    topics: list[HistoryTopic] = []
    for line in text.splitlines():
        if not line.startswith("- ["):
            continue
        row = _TOPIC.match(line)
        if not row or (topics and int(row[2]) >= int(topics[-1].id)):
            raise CommunityHistoryUnavailable("YourTJ 索引格式或顺序变化")
        title, topic_id, category = row.groups()
        topics.append(
            HistoryTopic(
                topic_id, title.strip() or f"#{topic_id}", (category or "").strip() or "未分类"
            )
        )
    if not topics:
        raise CommunityHistoryUnavailable("YourTJ 无可验证索引")
    return tuple(topics)


def _read(path: str, *, refresh: bool = False, head_only: bool = False) -> bytes:
    headers = {"Cache-Control": "no-cache"} if refresh else {}
    if head_only:
        headers["Accept"] = "text/html"

    def download() -> bytes:
        with _CLIENT.stream("GET", path, headers=headers) as response:
            response.raise_for_status()
            if not head_only:
                return response.read()
            head = b""
            for chunk in response.iter_bytes():
                head += chunk
                if b"</head>" in head:
                    break
            return head.partition(b"</head>")[0]

    try:
        return download()
    except (httpx.ReadTimeout, httpx.ReadError):
        sleep(0.5)
        return download()


# Both dates and daily search hints are public. Authentication changes do not invalidate them.
@lru_cache(maxsize=1)
def _daily_hints(today: dt.date) -> dict[str, dt.date]:
    dates = {}
    for url in ET.fromstring(_read("sitemap.xml")):
        location = url.findtext("{*}loc") or ""
        modified = url.findtext("{*}lastmod")
        if location.startswith(_SOURCE + "p/post/") and modified:
            dates[location.rsplit("/", 1)[1]] = _shanghai_date(modified)
    if not dates:
        raise CommunityHistoryUnavailable("YourTJ 站点地图无时间信息")
    return dates


def _shanghai_date(timestamp: str) -> dt.date:
    instant = dt.datetime.fromisoformat(timestamp)
    if instant.tzinfo is None:
        raise ValueError("YourTJ 时间缺少时区")
    return instant.astimezone(SHANGHAI_TZ).date()


@lru_cache(maxsize=128)
def _publication_date(topic_id: str) -> dt.date:
    head = _read(f"p/post/{topic_id}", head_only=True)
    match = _PUBLISHED.search(head)
    if not match:
        raise CommunityHistoryUnavailable("YourTJ 未标明发帖时间")
    return _shanghai_date(match[1].decode())


def _boundary(
    topics: tuple[HistoryTopic, ...], modified: dict[str, dt.date], cutoff: dt.date
) -> _Boundary | None:
    # A reply can move lastmod forward. Use it only to seek, then verify both sides
    # of the cut using article:published_time, never by assigning lastmod to a post.
    high = next(
        (i for i, row in enumerate(topics) if modified.get(row.id, cutoff) < cutoff),
        len(topics) - 1,
    )
    try:
        oldest = _publication_date(topics[high].id)
        if oldest >= cutoff:
            return _Boundary(len(topics), oldest, False) if high == len(topics) - 1 else None
        step = 1
        low = high - step
        while low >= 0 and _publication_date(topics[low].id) < cutoff:
            high = low
            step *= 2
            low = high - step
        cut = bisect_left(
            topics,
            True,
            lo=max(0, low + 1),
            hi=high,
            key=lambda row: _publication_date(row.id) < cutoff,
        )
        return _Boundary(cut, cutoff, True)
    except (httpx.HTTPError, CommunityHistoryUnavailable, ValueError):
        return None
