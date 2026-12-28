"""Compare the number of distinct YourTJ titles mentioning a theme in equal periods."""

import datetime as dt
import re
import unicodedata
from collections import Counter
from typing import Any, TypedDict

from app.modules.campus_adapter.community_history import (
    CommunityHistoryUnavailable,
    HistoryTopic,
    HistoryWindow,
    read_community_history,
)
from app.modules.campus_adapter.parsing import SHANGHAI_TZ
from app.modules.campus_adapter.runner import SwrMemoCache
from app.modules.campus_adapter.schemas import (
    OFFICIAL_PORTAL_URLS,
    CampusServiceEnvelope,
    utc_iso_now,
)

_SOURCE = OFFICIAL_PORTAL_URLS["yourtj"]
_TRENDS = SwrMemoCache(fresh_ttl_seconds=300, stale_ttl_seconds=1800, max_entries=2)

# Campus vocabulary joins alternate spellings. Word boundaries below also let new
# subjects enter the ranking without adding them to this list.
_ALIASES = {
    "选课": r"(?<!专)选课|抢课|踢课|退课|补选|强选|调课|选不上|扩课",
    "选修课": r"选修|通选课",
    "期末考试": r"期末|期考",
    "补考与缓考": r"补考|缓考",
    "排课": r"排课|课表",
    "期中考试": r"期中",
    "大学物理实验": r"物理实验|大物实验|大雾实验|物理虚仿",
    "大学物理": r"(?:大学物理|大物)(?!实验)",
    "高等数学": r"高数|高等数学",
    "线性代数": r"线代|线性代数",
    "普通化学": r"普化|普通化学",
    "数学分析": r"(?<![分人])数分(?!析)|数学分析",
    "体育课": r"体育(?!馆|场)|体测",
    "英语课程": r"英语|大英[一二三四五六1-6]",
    "历年真题": r"真题|往年卷|历年卷",
    "评分标准": r"给分|评分|分数占比",
    "教务": r"教务|一系统|1系统",
    "转专业": r"转专",
    "保研": r"保研|推免",
    "奖学金": r"奖学金|国奖",
    "留校": r"留校",
    "SITP": r"(?<![a-z])sitp(?![a-z])",
    "图书馆": r"图书馆|嘉图|德图|研习室",
    "校园卡": r"校园卡|一卡通|饭卡",
    "校车": r"校车|班车|短驳车",
    "宿舍": r"宿舍|寝室|宿管",
    "食堂": r"食堂|小北苑|饮食广场",
    "校园网": r"校园网|校园无线|eduroam",
    "人工智能工具": r"(?<![a-z])(?:gpt|chatgpt|claude|gemini|deepseek|ai)(?![a-z])|人工智能服务",
}
_PATTERNS = {name: re.compile(pattern) for name, pattern in _ALIASES.items()}
_SEPARATORS = re.compile(
    r"[^a-z0-9一-鿿]+|有没有人|有没有|请问|求助|求问|想问|求推荐|有人知道|怎么样|怎么|什么时候|如何|可以|"
    r"关于|好像|推荐|求教|求|问题|相关|老师|大家|今年|是否|那个|这个|为什么|时候|使用体验|"
    r"[的了吗呢呀啊吧是和与在有想问能我你他她]"
)


def fetch_community_trends(*, refresh: bool = False) -> CampusServiceEnvelope:
    """A new Shanghai day changes all four publication boundaries."""
    key = (dt.datetime.now(SHANGHAI_TZ).date(),)
    return _TRENDS.get_or_compute(
        key,
        lambda: _load_trends(refresh, _TRENDS.peek(key)),
        active=True,
        force=refresh,
        should_cache=lambda value: value.data is not None,
    )


def _load_trends(refresh: bool, cached: CampusServiceEnvelope | None) -> CampusServiceEnvelope:
    try:
        history = read_community_history(refresh=refresh)
    except CommunityHistoryUnavailable:
        return CampusServiceEnvelope(
            status="unavailable",
            fetched_at=utc_iso_now(),
            official_portal_url=_SOURCE,
            notice="未能核实 YourTJ 公开帖子或发帖日期",
        )

    incomplete = len(history.windows) != 2 or any(
        w.partial or w.previous is None for w in history.windows
    )
    # Keep the two periods on the same snapshot if a new cutoff cannot be checked.
    if incomplete and cached and isinstance(cached.data, dict):
        if cached.status == "ok" or cached.data.get("stale"):
            return cached.model_copy(
                update={
                    "status": "partial",
                    "notice": "日期边界未能全部核实，沿用上次完整统计",
                    "data": {**cached.data, "stale": True},
                }
            )
    return CampusServiceEnvelope(
        status="partial" if incomplete else "ok",
        fetched_at=history.fetched_at,
        official_portal_url=_SOURCE,
        data={"windows": [summarize_window(w) for w in history.windows]},
        notice="按标题统计各话题的新帖数，一帖可涉及多个话题。今天统计至更新时间。",
    )


class _Theme(TypedDict):
    name: str
    count: int
    previous_count: int | None
    examples: list[dict[str, str]]


def summarize_window(window: HistoryWindow) -> dict[str, Any]:
    current = _titles(window.current)
    prior = None if window.partial or window.previous is None else _titles(window.previous)
    themes: list[_Theme] = []
    for name, pattern in _theme_patterns(current).items():
        matches = [topic for topic, title in current.items() if pattern.search(title)]
        if len(matches) < 2:
            continue
        themes.append(
            {
                "name": name,
                "count": len(matches),
                "previous_count": None
                if prior is None
                else sum(1 for title in prior.values() if pattern.search(title)),
                "examples": [
                    {
                        "title": row.title,
                        "category": row.category,
                        "url": f"{_SOURCE}p/post/{row.id}",
                    }
                    for row in matches
                ],
            }
        )
    return {
        "days": window.days,
        "start_date": window.start_date.isoformat(),
        "end_date": window.end_date.isoformat(),
        "previous_start_date": window.previous_start_date.isoformat(),
        "partial": window.partial,
        "total": len(current),
        "previous_total": None if prior is None else len(prior),
        "themes": sorted(themes, key=lambda theme: (-theme["count"], theme["name"])),
    }


def _titles(rows: tuple[HistoryTopic, ...]) -> dict[HistoryTopic, str]:
    return {row: unicodedata.normalize("NFKC", row.title).casefold() for row in rows}


def _theme_patterns(current: dict[HistoryTopic, str]) -> dict[str, re.Pattern[str]]:
    phrases = Counter(
        phrase
        for title in current.values()
        for phrase in set(_SEPARATORS.split(title))
        if 3 <= len(phrase) <= 10 and not phrase.isdecimal()
    )
    patterns = _PATTERNS.copy()
    for phrase, count in phrases.items():
        if count < 3 or any(pattern.search(phrase) for pattern in _PATTERNS.values()):
            continue
        label = phrase.upper() if phrase.isascii() else phrase
        patterns[label] = re.compile(re.escape(phrase))
    return patterns
