"""DES-05 multi-turn query planner enforcing #74 §4.1 history-window and evidence isolation.

Resolves elliptical follow-ups and pronouns using ONLY prior user questions and entity titles
within a bounded window of at most 5 completed prior turns. Prior assistant answer prose is
intentionally absent from `PriorTurnContext` so unverified or stale answer text can never be
read, stored, or injected as retrieval evidence.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

MAX_HISTORY_TURNS = 5
MAX_CARRIED_ENTITIES = 3

# Only completed turns participate in follow-up resolution (#74 §4.1 / §4.5).
_INCOMPLETE_RESULT_TYPES: frozenset[str] = frozenset(
    {
        "",
        "processing",
        "pending",
        "pending_moderation",
        "cancelled",
        "canceled",
        "failed",
        "error",
        "interrupted",
    }
)

# Strong anaphoric / back-reference expressions that always refer to prior context
# when completed prior turns exist (excluding temporal demonstratives like "这个学期").
_STRONG_FOLLOWUP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("那它", re.compile(r"那它")),
    ("它", re.compile(r"它")),
    ("这个", re.compile(r"这个(?!学期|星期|周末|周[一二三四五六日天]|月)")),
    ("那个", re.compile(r"那个(?!学期|星期|周末|周[一二三四五六日天]|月)")),
    ("还是在", re.compile(r"还是在")),
    ("还在", re.compile(r"还在")),
    ("那地点", re.compile(r"那地点")),
    ("那时间", re.compile(r"那时间")),
    ("改到哪", re.compile(r"改到哪")),
    ("变了吗", re.compile(r"变了吗")),
    ("那费用", re.compile(r"那费用")),
    ("那报名", re.compile(r"那报名")),
    ("这门", re.compile(r"这门")),
    ("那门", re.compile(r"那门")),
    ("这场", re.compile(r"这场")),
    ("那场", re.compile(r"那场")),
    ("该讲座", re.compile(r"该讲座")),
    ("该活动", re.compile(r"该活动")),
    ("该课程", re.compile(r"该课程")),
)

# Elliptical markers that signal a follow-up when the question lacks its own new entity.
_ELLIPTICAL_MARKERS: tuple[str, ...] = (
    "怎么报名",
    "如何报名",
    "几点开始",
    "在哪举办",
    "在哪里举办",
    "在哪里办",
    "要收费吗",
    "收费吗",
    "免费吗",
    "需要预约吗",
    "呢",
)

# Substitutable pronouns/demonstratives (longest first) for clean query rewriting.
_PRONOUN_REPLACE_RE = re.compile(
    r"(?:那它|它们|它|"
    r"(?:这个|那个|这场|那场|这门|那门)(?:讲座|活动|课程|课|比赛|竞赛|报告|宣讲会|场馆)?|"
    r"该讲座|该活动|该课程)"
    r"(?!学期|星期|周末|周[一二三四五六日天]|月)"
)

_QUOTED_ENTITY_RE = re.compile(r"[《「“\"【]([^》」”\"】]{2,40})[》」”\"】]")
_PUNCT_SPLIT_RE = re.compile(r"[？?！!。，,、；;：:（）()\[\]\s]+")
_TRAILING_NE_RE = re.compile(r"^([^？?！!。，,；;]{1,8})呢[？?！!。]*$")

_PREDICATE_CUES: tuple[str, ...] = (
    "几点",
    "什么时候",
    "何时",
    "在哪",
    "哪里",
    "哪儿",
    "怎么",
    "如何",
    "是否",
    "有没有",
    "有什么",
    "有哪些",
    "多少",
    "要钱",
    "收费",
    "免费",
    "开门",
    "关门",
    "开放",
    "闭馆",
    "发车",
    "给分",
    "评课",
    "评价",
    "预约",
    "报名",
    "挂号",
    "办理",
)

_STRIP_PHRASES: tuple[str, ...] = (
    "请问一下",
    "帮我查一下",
    "帮我看看",
    "麻烦查一下",
    "帮忙查一下",
    "麻烦问一下",
    "想问一下",
    "能告诉我",
    "请帮我",
    "帮我查",
    "查一下",
    "搜一下",
    "找一下",
    "告诉我",
    "请问",
    "想问",
    "想知道",
    "在哪里举办",
    "在哪举办",
    "在哪里办",
    "在哪个报告厅",
    "在哪个教室",
    "在哪个楼",
    "在哪个校区",
    "在哪个地方",
    "哪个报告厅",
    "哪个教室",
    "什么时候开始",
    "什么时候结束",
    "什么时候开放",
    "什么时候闭馆",
    "什么时候开门",
    "什么时候关门",
    "什么时候",
    "几点开始",
    "几点结束",
    "几点开门",
    "几点关门",
    "几点闭馆",
    "几点开放",
    "几点上课",
    "几点发车",
    "怎么报名",
    "如何报名",
    "怎么预约",
    "如何预约",
    "怎么参加",
    "如何参加",
    "怎么办理",
    "如何办理",
    "怎么申请",
    "如何申请",
    "怎么挂号",
    "怎么查",
    "怎么办",
    "怎么样",
    "好不好",
    "要收费吗",
    "需要预约吗",
    "要预约吗",
    "要钱吗",
    "收费吗",
    "免费吗",
    "多少钱",
    "变了吗",
    "改到哪了",
    "改到哪儿了",
    "改到哪",
    "还是在",
    "还在",
    "那地点",
    "那时间",
    "那费用",
    "那报名",
    "那它",
    "有没有",
    "有什么",
    "有哪些",
    "是什么",
    "在哪里",
    "在哪儿",
    "在哪",
    "哪里",
    "几点",
    "何时",
    "时间",
    "地点",
    "地址",
    "场地",
    "报名方式",
    "参加方式",
    "报名",
    "预约",
    "费用",
    "收费",
    "票价",
    "门票",
    "价格",
    "这个",
    "那个",
    "这门",
    "那门",
    "这场",
    "那场",
    "该讲座",
    "该活动",
    "该课程",
    "它们",
    "它",
)

_GENERIC_STOP_TOKENS: frozenset[str] = frozenset(
    {
        "的",
        "了",
        "吗",
        "呢",
        "啊",
        "吧",
        "呀",
        "嘛",
        "那",
        "这",
        "和",
        "与",
        "或",
        "是",
        "在",
        "有",
        "要",
        "会",
        "能",
        "还",
        "也",
        "都",
        "就",
        "再",
        "很",
        "太",
        "一下",
        "目前",
        "现在",
        "当前",
        "最近",
        "这里",
        "那里",
        "原地点",
        "原来",
        "之前",
        "刚才",
        "上面",
        "请问",
        "麻烦",
        "帮我",
        "老师",
        "同学",
        "讲座",
        "活动",
        "课程",
        "这门课",
        "那门课",
        "比赛",
        "竞赛",
        "通知",
        "公告",
        "会议",
        "报告",
        "宣讲会",
        "场馆",
        "教室",
        "报告厅",
        "地方",
        "方式",
        "流程",
        "指南",
        "情况",
        "信息",
        "安排",
        "变动",
        "变化",
        "今天",
        "今日",
        "明天",
        "明日",
        "后天",
        "昨天",
        "本周",
        "这周",
        "下周",
        "上周",
        "周末",
        "周一",
        "周二",
        "周三",
        "周四",
        "周五",
        "周六",
        "周日",
        "周天",
        "星期一",
        "星期二",
        "星期三",
        "星期四",
        "星期五",
        "星期六",
        "星期日",
        "星期天",
        "上午",
        "中午",
        "下午",
        "晚上",
        "今晚",
    }
)

_ASPECT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "time",
        (
            "几点",
            "什么时候",
            "何时",
            "时间",
            "几号",
            "哪天",
            "周几",
            "星期几",
            "开放时间",
            "闭馆",
            "开门",
            "关门",
            "截止",
            "ddl",
            "多久",
            "开始",
            "结束",
            "发车",
            "末班",
            "首班",
            "时段",
            "那时间",
        ),
    ),
    (
        "location",
        (
            "在哪",
            "地点",
            "哪里",
            "哪儿",
            "哪栋",
            "报告厅",
            "地址",
            "场地",
            "会场",
            "礼堂",
            "还是在",
            "还在",
            "改到哪",
            "那地点",
            "位置",
            "举办地",
        ),
    ),
    (
        "registration",
        (
            "报名",
            "预约",
            "登记",
            "参加方式",
            "怎么参加",
            "如何参加",
            "申请",
            "办理",
            "名额",
            "抢票",
            "领票",
            "挂号",
        ),
    ),
    (
        "fee",
        (
            "费用",
            "收费",
            "多少钱",
            "门票",
            "免费",
            "要钱",
            "价格",
            "票价",
            "缴费",
            "学费",
            "押金",
            "贵不贵",
        ),
    ),
    (
        "schedule",
        (
            "课表",
            "日程",
            "排课",
            "安排",
            "赛程",
            "议程",
            "校历",
            "第几周",
            "教学周",
            "课程表",
            "作息",
            "时刻表",
            "值班表",
        ),
    ),
    (
        "review",
        (
            "评课",
            "评价",
            "口碑",
            "给分",
            "怎么样",
            "好不好",
            "推荐",
            "水课",
            "难度",
            "老师怎么样",
            "yourtj",
            "避雷",
        ),
    ),
    (
        "shuttle",
        (
            "短驳",
            "校车",
            "班车",
            "接驳",
            "11号线",
            "14号线",
            "封浜",
            "汽车城",
            "大巴",
            "通勤车",
        ),
    ),
    (
        "room",
        (
            "空教室",
            "教室",
            "自习室",
            "研讨间",
            "会议室",
            "琴房",
            "房间",
            "余座",
            "座位",
            "自习位",
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class PriorTurnContext:
    """Bounded prior-turn metadata strictly excluding prior assistant answer prose (#74 §4.1)."""

    turn_index: int
    question: str
    result_type: str
    entity_titles: tuple[str, ...] = ()
    scenes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlannedQuery:
    """Structured result of multi-turn query planning for downstream RAG retrieval."""

    original_question: str
    resolved_query: str
    is_followup: bool
    carried_entities: tuple[str, ...]
    requested_aspects: tuple[str, ...]
    notes: str


def _is_completed_turn(turn: PriorTurnContext) -> bool:
    return turn.result_type.strip().lower() not in _INCOMPLETE_RESULT_TYPES


def _extract_requested_aspects(question: str) -> tuple[str, ...]:
    q_lower = question.lower()
    aspects: list[str] = []
    for aspect, keywords in _ASPECT_KEYWORDS:
        if any(kw in q_lower for kw in keywords):
            aspects.append(aspect)
    return tuple(aspects)


def _match_strong_followup_triggers(question: str) -> list[str]:
    matched: list[str] = []
    for label, pattern in _STRONG_FOLLOWUP_PATTERNS:
        if pattern.search(question) is not None:
            matched.append(label)
    return matched


def _extract_topic_phrases_from_question(question: str) -> tuple[str, ...]:
    """Extract substantive entity/topic noun phrases from a user question."""
    cleaned_q = question.strip()
    if not cleaned_q:
        return ()

    candidates: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        item = raw.strip("的了呢吗啊吧呀嘛那这 \t\r\n")
        if len(item) < 2 or item in _GENERIC_STOP_TOKENS:
            return
        if item not in seen:
            seen.add(item)
            candidates.append(item)

    for quoted in _QUOTED_ENTITY_RE.findall(cleaned_q):
        _add(quoted)
    if candidates:
        return tuple(candidates[:MAX_CARRIED_ENTITIES])

    remainder = _QUOTED_ENTITY_RE.sub(" ", cleaned_q)
    for phrase in _STRIP_PHRASES:
        remainder = remainder.replace(phrase, " ")

    for piece in _PUNCT_SPLIT_RE.split(remainder):
        _add(piece)

    return tuple(candidates[:MAX_CARRIED_ENTITIES])


def _is_short_contrast_ne(question: str) -> bool:
    """Detect short elliptical contrast questions ending with '呢' (e.g. '嘉定校区呢？')."""
    match = _TRAILING_NE_RE.match(question)
    if match is None:
        return False
    stem = match.group(1).strip()
    if not stem:
        return False
    return not any(cue in stem for cue in _PREDICATE_CUES)


def _detect_followup_triggers(question: str) -> tuple[bool, list[str]]:
    """Determine whether `question` contains follow-up pronouns or elliptical references."""
    strong_triggers = _match_strong_followup_triggers(question)
    if strong_triggers:
        return True, strong_triggers

    elliptical_hits = [marker for marker in _ELLIPTICAL_MARKERS if marker in question]
    if not elliptical_hits:
        return False, []

    if _is_short_contrast_ne(question):
        return True, ["呢"]

    # Elliptical markers like "怎么报名" / "几点开始" / "在哪举办" / "呢" are follow-ups
    # only when the current question does not introduce its own standalone subject/entity.
    own_entities = _extract_topic_phrases_from_question(question)
    if not own_entities:
        return True, elliptical_hits

    return False, []


def _collect_carried_entities(
    window: Sequence[PriorTurnContext],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Walk backwards within the bounded window to recover entities from titles or questions."""
    for turn in reversed(window):
        cleaned_titles: list[str] = []
        seen: set[str] = set()
        for title in turn.entity_titles:
            item = title.strip()
            if item and item not in seen:
                seen.add(item)
                cleaned_titles.append(item)
        if cleaned_titles:
            return tuple(cleaned_titles[:MAX_CARRIED_ENTITIES]), turn.scenes

        prior_q = turn.question.strip()
        if not prior_q:
            continue
        is_prior_followup, _ = _detect_followup_triggers(prior_q)
        if is_prior_followup:
            # Skip bare follow-up turns lacking entity_titles so we reach the anchor topic.
            continue
        extracted = _extract_topic_phrases_from_question(prior_q)
        if extracted:
            return extracted, turn.scenes

    return (), ()


def _rewrite_query(clean_question: str, carried_entities: tuple[str, ...]) -> str:
    """Combine carried topic/entity nouns with the current follow-up question."""
    if not carried_entities:
        return clean_question

    entity_prefix = " ".join(carried_entities)
    if all(entity in clean_question for entity in carried_entities):
        return clean_question

    if _PRONOUN_REPLACE_RE.search(clean_question) is not None:
        replaced = _PRONOUN_REPLACE_RE.sub(f"{entity_prefix} ", clean_question, count=1)
        normalized = re.sub(r"\s+", " ", replaced).strip()
        return normalized

    return f"{entity_prefix} {clean_question}".strip()


class MultiTurnQueryPlanner:
    """Resolves multi-turn follow-ups from up to 5 completed prior turns (#74 §4.1)."""

    def resolve_followup_query(
        self,
        question: str,
        prior_turns: Sequence[PriorTurnContext],
        *,
        max_history: int = MAX_HISTORY_TURNS,
    ) -> PlannedQuery:
        """Resolve pronouns/ellipses using only prior user questions and entity titles.

        Args:
            question: Current user question.
            prior_turns: Historical turn contexts (never containing assistant prose).
            max_history: Requested lookback limit; strictly capped at 5 completed turns.
        """
        clean_question = question.strip()
        requested_aspects = _extract_requested_aspects(clean_question)

        if not clean_question:
            return PlannedQuery(
                original_question="",
                resolved_query="",
                is_followup=False,
                carried_entities=(),
                requested_aspects=(),
                notes="Empty question; no query rewrite performed.",
            )

        effective_limit = max(0, min(max_history, MAX_HISTORY_TURNS))
        completed_turns = [turn for turn in prior_turns if _is_completed_turn(turn)]
        ordered_completed = sorted(completed_turns, key=lambda turn: turn.turn_index)
        window = ordered_completed[-effective_limit:] if effective_limit > 0 else []

        if not window:
            return PlannedQuery(
                original_question=clean_question,
                resolved_query=clean_question,
                is_followup=False,
                carried_entities=(),
                requested_aspects=requested_aspects,
                notes="Standalone query; no completed prior turns within history window.",
            )

        is_followup, triggers = _detect_followup_triggers(clean_question)
        if not is_followup:
            return PlannedQuery(
                original_question=clean_question,
                resolved_query=clean_question,
                is_followup=False,
                carried_entities=(),
                requested_aspects=requested_aspects,
                notes=(
                    "Standalone query; preserved original wording without carrying "
                    f"context from {len(window)} prior turn(s)."
                ),
            )

        carried_entities, anchor_scenes = _collect_carried_entities(window)
        if not carried_entities:
            return PlannedQuery(
                original_question=clean_question,
                resolved_query=clean_question,
                is_followup=True,
                carried_entities=(),
                requested_aspects=requested_aspects,
                notes=(
                    f"Follow-up phrasing detected ({', '.join(triggers)}), but no "
                    f"recoverable entity found in last {len(window)} completed turn(s)."
                ),
            )

        resolved_query = _rewrite_query(clean_question, carried_entities)
        scene_note = f"; scenes={','.join(anchor_scenes)}" if anchor_scenes else ""
        notes = (
            f"Follow-up resolved ({', '.join(triggers)}) using "
            f"{len(carried_entities)} carried entity(ies) from last {len(window)} "
            f"completed turn(s) (questions/titles only{scene_note})."
        )
        return PlannedQuery(
            original_question=clean_question,
            resolved_query=resolved_query,
            is_followup=True,
            carried_entities=carried_entities,
            requested_aspects=requested_aspects,
            notes=notes,
        )
