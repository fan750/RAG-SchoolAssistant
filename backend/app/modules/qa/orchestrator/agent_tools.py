"""DES-05 / ADR-004 agentic campus tool dispatcher with strict whitelist and offline fallback.

Dispatches campus questions to at most 3 whitelisted read-only Tongji tools:
- Enforces ADR-004 boundaries: rejects any tool outside `available_tools`, strips personal
  (`requires_auth=True`) tools when `include_personal=False`, deduplicates tool names, and
  enforces a hard cap of `min(max_tools, 3)`.
- Uses an OpenAI-compatible `/chat/completions` JSON planner when `LLM_PROVIDER=openai_compatible`.
- Deterministically falls back to multi-signal keyword scoring whenever the LLM provider is not
  `openai_compatible`, HTTP requests fail/time out, or the LLM returns malformed JSON.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from app.external_gateways.llm_client import LlmRuntimeConfig, load_llm_config

SourceKind = Literal["official_tongji", "community_yourtj"]
PlannerMode = Literal["llm", "deterministic"]

MAX_TOOLS_HARD_CAP = 3
MIN_DETERMINISTIC_SCORE = 2.0

_QUOTED_QUERY_RE = re.compile(r"[《「“\"【]([^》」”\"】]{1,60})[》」”\"】]")
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)

_SEARCH_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "library_search",
        "service_find",
        "notices_search",
        "yourtj_courses",
        "yourtj_wiki",
    }
)


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Declarative metadata for a whitelisted read-only campus tool."""

    name: str
    description: str
    requires_auth: bool
    source_kind: SourceKind
    keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlannedToolInvocation:
    """Validated, whitelisted tool call selected by either LLM or deterministic planner."""

    tool_name: str
    query: str
    reason: str
    planner_mode: PlannerMode


DEFAULT_CAMPUS_TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="calendar_week",
        description="查询同济大学当前学期、教学周次、校历工作日及放假调休安排",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "第几周",
            "教学周",
            "校历",
            "当前学期",
            "哪一学期",
            "放假",
            "调休",
            "学期日历",
            "calendar",
        ),
    ),
    ToolSpec(
        name="today_schedule",
        description="查询本人今日课表、上课时间地点与当日待办日程（需同济统一认证）",
        requires_auth=True,
        source_kind="official_tongji",
        keywords=(
            "今日课表",
            "今天课表",
            "今天有课",
            "今天有什么课",
            "今日安排",
            "今日日程",
            "今天日程",
            "几点上课",
            "今天上课",
            "今日待办",
        ),
    ),
    ToolSpec(
        name="week_digest",
        description="查询本人本周、下周及未来七天课表与作业汇总安排（需同济统一认证）",
        requires_auth=True,
        source_kind="official_tongji",
        keywords=(
            "本周课表",
            "这周课表",
            "下周课表",
            "未来七天",
            "未来一周",
            "未来7天",
            "这周安排",
            "本周安排",
            "一周安排",
            "下周安排",
            "周课表",
            "排课",
            "下周有课",
        ),
    ),
    ToolSpec(
        name="canvas_assignments",
        description="查询本人 Canvas 课程作业列表、即将截止 DDL 与逾期作业（需同济统一认证）",
        requires_auth=True,
        source_kind="official_tongji",
        keywords=(
            "作业",
            "ddl",
            "截止",
            "canvas",
            "逾期",
            "欠交",
            "没交",
            "实验报告",
            "课程作业",
            "待提交",
        ),
    ),
    ToolSpec(
        name="jw_grades",
        description="查询本人教务系统课程成绩、绩点 GPA 与学分修读情况（需同济统一认证）",
        requires_auth=True,
        source_kind="official_tongji",
        keywords=(
            "成绩",
            "绩点",
            "gpa",
            "总评",
            "考试分数",
            "学分",
            "修读情况",
            "培养计划",
            "挂科",
            "考试成绩",
        ),
    ),
    ToolSpec(
        name="jw_notices",
        description="查询同济教务系统选课、考试、补考缓考及学籍管理通知（需同济统一认证）",
        requires_auth=True,
        source_kind="official_tongji",
        keywords=(
            "教务通知",
            "教务处",
            "教务公告",
            "选课通知",
            "考试安排",
            "补考",
            "缓考",
            "重修",
            "学籍通知",
            "教务系统通知",
        ),
    ),
    ToolSpec(
        name="library_hours",
        description="查询同济大学四平路、嘉定、沪北等各校区图书馆开放与闭馆时间",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "图书馆开放",
            "图书馆时间",
            "闭馆",
            "开馆",
            "图书馆几点",
            "图书馆开门",
            "图书馆关门",
        ),
    ),
    ToolSpec(
        name="library_search",
        description="检索同济大学图书馆馆藏书目、作者、索书号与在馆状态",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "找书",
            "查书",
            "馆藏",
            "图书检索",
            "书目",
            "借书",
            "有没有这本书",
            "索书号",
            "馆藏查询",
        ),
    ),
    ToolSpec(
        name="clinic_guide",
        description="查询同济大学校医院就医指南、门诊科室开放时间、挂号与报销流程",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "校医院",
            "门诊",
            "看病",
            "挂号",
            "医务室",
            "就医",
            "内科",
            "外科",
            "口腔科",
            "眼科",
            "皮肤科",
            "医保报销",
            "体检",
        ),
    ),
    ToolSpec(
        name="service_find",
        description="检索同济大学一网通办办事指南、证明开具、补办与事务办理流程",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "怎么办",
            "办理",
            "证明",
            "在读证明",
            "补办",
            "一网通办",
            "成绩单",
            "转专业",
            "办事指南",
            "办事流程",
            "办理流程",
            "手续",
        ),
    ),
    ToolSpec(
        name="notices_search",
        description="检索同济大学公开校园通知、学术讲座公告与官方活动新闻",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "通知",
            "公告",
            "校园通知",
            "学术讲座",
            "宣讲会",
            "学术报告",
            "竞赛通知",
            "活动公告",
            "官方通知",
        ),
    ),
    ToolSpec(
        name="yourtj_courses",
        description="检索 YourTJ 学生社区课程评价、教师口碑与给分参考（非官方教务结论）",
        requires_auth=False,
        source_kind="community_yourtj",
        keywords=(
            "评课",
            "评价",
            "给分",
            "选课推荐",
            "老师怎么样",
            "课怎么样",
            "yourtj",
            "水课",
            "口碑",
            "避雷",
            "课程评价",
        ),
    ),
    ToolSpec(
        name="yourtj_wiki",
        description="检索 YourTJ 学生社区同济校园生活百科与新生攻略（非官方指南）",
        requires_auth=False,
        source_kind="community_yourtj",
        keywords=(
            "攻略",
            "百科",
            "wiki",
            "新生指南",
            "生活经验",
            "新生攻略",
            "校园攻略",
            "吃住行",
            "食堂推荐",
        ),
    ),
    ToolSpec(
        name="bus_shuttle",
        description="查询同济跨校区校车班车与嘉定校区 11/14 号线地铁短驳车时刻表",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "短驳",
            "校车",
            "班车",
            "11号线",
            "14号线",
            "封浜",
            "汽车城",
            "地铁接驳",
            "嘉定到四平",
            "四平到嘉定",
            "班车时刻",
            "发车时间",
        ),
    ),
    ToolSpec(
        name="rooms_search",
        description="查询同济大学各校区教学楼空教室、自习室及空闲时段",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "空教室",
            "自习室",
            "空闲教室",
            "哪有教室",
            "空自习室",
            "查空教室",
            "自习教室",
        ),
    ),
    ToolSpec(
        name="sports_hours",
        description="查询同济大学体育馆、游泳馆、羽毛球馆、健身房等体育场馆开放时间与收费",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=(
            "体育馆",
            "游泳馆",
            "羽毛球",
            "篮球场",
            "网球场",
            "乒乓球",
            "健身房",
            "体育场馆",
            "运动场",
            "场馆开放",
            "操场",
            "排球馆",
        ),
    ),
)


def _keyword_weight(keyword: str) -> float:
    length = len(keyword)
    if length >= 4:
        return 3.0
    if length == 3:
        return 2.5
    if length == 2:
        return 2.0
    return 1.0


def _compound_signal_boost(tool_name: str, q_lower: str) -> tuple[float, str | None]:
    """Compute contextual co-occurrence boost for campus tool disambiguation."""
    if tool_name == "today_schedule":
        if any(day in q_lower for day in ("今天", "今日")) and any(
            sched in q_lower
            for sched in ("课表", "有课", "有什么课", "上课", "安排", "日程", "待办")
        ):
            return 4.0, "今日+课表日程"
        return 0.0, None

    if tool_name == "week_digest":
        if any(
            w in q_lower
            for w in ("本周", "这周", "下周", "下星期", "未来七天", "未来一周", "未来7天")
        ) and any(
            s in q_lower for s in ("课表", "有课", "有什么课", "上课", "排课", "安排", "日程")
        ):
            return 4.0, "周度+课表安排"
        if ("课表" in q_lower or "课程表" in q_lower) and not any(
            day in q_lower for day in ("今天", "今日")
        ):
            return 2.5, "课表"
        return 0.0, None

    if tool_name == "library_hours":
        if "图书馆" in q_lower and any(
            h in q_lower for h in ("几点", "开放", "闭馆", "开门", "关门", "时间", "周末", "节假日")
        ):
            return 4.0, "图书馆+开放时间"
        return 0.0, None

    if tool_name == "library_search":
        without_library_word = q_lower.replace("图书馆", "")
        if "图书馆" in q_lower and any(
            b in without_library_word
            for b in ("书", "馆藏", "借阅", "检索", "作者", "索书号", "教材", "文献")
        ):
            return 3.5, "图书馆+馆藏检索"
        return 0.0, None

    if tool_name == "jw_notices":
        if "教务" in q_lower and any(
            n in q_lower for n in ("通知", "公告", "选课", "考试", "补考", "缓考", "重修")
        ):
            return 3.5, "教务+通知"
        return 0.0, None

    if tool_name == "rooms_search":
        if any(r in q_lower for r in ("教室", "教学楼")) and any(
            c in q_lower
            for c in ("空", "自习", "空闲", "可用", "南楼", "北楼", "衷和楼", "博楼", "济事楼")
        ):
            return 3.5, "教学楼+空教室自习"
        return 0.0, None

    if tool_name == "sports_hours":
        if any(
            v in q_lower
            for v in (
                "体育馆",
                "游泳馆",
                "羽毛球",
                "篮球场",
                "网球场",
                "乒乓球",
                "健身房",
                "体育场馆",
                "运动场",
                "操场",
            )
        ) and any(h in q_lower for h in ("几点", "开放", "时间", "收费", "预约", "开门", "关门")):
            return 2.5, "体育场馆+开放时间"
        return 0.0, None

    return 0.0, None


def _extract_tool_query(tool_name: str, clean_question: str) -> str:
    if tool_name in _SEARCH_TOOL_NAMES:
        quoted = _QUOTED_QUERY_RE.search(clean_question)
        if quoted is not None:
            phrase = quoted.group(1).strip()
            if phrase:
                return phrase
    return clean_question


def _strip_optional_code_fence(raw_content: str) -> str:
    cleaned = raw_content.strip()
    match = _CODE_FENCE_RE.match(cleaned)
    if match is not None:
        return match.group(1).strip()
    return cleaned


def _build_llm_system_prompt(allowed_specs: Sequence[ToolSpec], max_tools: int) -> str:
    catalog_lines = [
        f"- {spec.name} (source={spec.source_kind}, requires_auth={spec.requires_auth}): "
        f"{spec.description}"
        for spec in allowed_specs
    ]
    catalog = "\n".join(catalog_lines)
    return (
        "你是同济大学校园信息助手的只读工具规划器（ADR-004）。\n"
        f"请根据用户问题，从下列允许的只读工具中选择最相关的 0 到 {max_tools} 个工具。\n"
        "严格约束：\n"
        "1. 只能选择下方白名单中的 tool_name，禁止发明新工具或任何写操作；\n"
        f"2. 最多返回 {max_tools} 个不重复工具；若无匹配工具请返回空列表；\n"
        '3. 仅输出严格 JSON：{"tools": [{"tool_name": "...", "query": "...", "reason": "..."}]}，'
        "不得输出多余解释文字。\n\n"
        f"允许的工具白名单：\n{catalog}"
    )


def _parse_and_validate_llm_json(
    raw_content: str,
    clean_question: str,
    allowed_by_name: dict[str, ToolSpec],
    effective_max: int,
) -> list[PlannedToolInvocation] | None:
    """Parse strict JSON tool plan and enforce ADR-004 whitelist, dedupe, and cap.

    Returns `None` only when JSON is malformed or violates the expected top-level schema
    so the caller falls back deterministically. Valid JSON whose items are all rejected
    by the ADR-004 whitelist returns `[]` without leaking any disallowed tool.
    """
    try:
        parsed = json.loads(_strip_optional_code_fence(raw_content))
    except ValueError:
        return None

    if not isinstance(parsed, dict):
        return None
    raw_tools = parsed.get("tools")
    if not isinstance(raw_tools, list):
        return None

    validated: list[PlannedToolInvocation] = []
    seen_names: set[str] = set()

    for entry in raw_tools:
        if not isinstance(entry, dict):
            continue
        raw_name = entry.get("tool_name")
        if not isinstance(raw_name, str):
            continue
        tool_name = raw_name.strip()
        if not tool_name or tool_name not in allowed_by_name or tool_name in seen_names:
            continue

        raw_query = entry.get("query")
        query = (
            raw_query.strip()
            if isinstance(raw_query, str) and raw_query.strip()
            else clean_question
        )
        raw_reason = entry.get("reason")
        reason = (
            raw_reason.strip()
            if isinstance(raw_reason, str) and raw_reason.strip()
            else f"LLM selected whitelisted tool {tool_name}"
        )

        seen_names.add(tool_name)
        validated.append(
            PlannedToolInvocation(
                tool_name=tool_name,
                query=query,
                reason=reason,
                planner_mode="llm",
            )
        )
        if len(validated) >= effective_max:
            break

    return validated


def _plan_with_llm(
    cfg: LlmRuntimeConfig,
    clean_question: str,
    allowed_specs: Sequence[ToolSpec],
    allowed_by_name: dict[str, ToolSpec],
    effective_max: int,
    llm_timeout_seconds: float,
) -> list[PlannedToolInvocation] | None:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"

    payload: dict[str, Any] = {
        "model": cfg.model,
        "temperature": 0.0,
        "messages": [
            {
                "role": "system",
                "content": _build_llm_system_prompt(allowed_specs, effective_max),
            },
            {"role": "user", "content": clean_question},
        ],
    }

    try:
        response = httpx.post(
            f"{cfg.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=llm_timeout_seconds,
        )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            return None
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            return None
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            return None
        message = first_choice.get("message")
        if not isinstance(message, dict):
            return None
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            return None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        return None

    return _parse_and_validate_llm_json(
        raw_content=content,
        clean_question=clean_question,
        allowed_by_name=allowed_by_name,
        effective_max=effective_max,
    )


def _plan_deterministically(
    clean_question: str,
    allowed_specs: Sequence[ToolSpec],
    effective_max: int,
) -> list[PlannedToolInvocation]:
    q_lower = clean_question.lower()
    scored: list[tuple[float, int, int, ToolSpec, list[str]]] = []

    for index, spec in enumerate(allowed_specs):
        score = 0.0
        matched_signals: list[str] = []

        for keyword in spec.keywords:
            kw_lower = keyword.lower()
            if kw_lower and kw_lower in q_lower:
                score += _keyword_weight(kw_lower)
                matched_signals.append(keyword)

        boost, boost_label = _compound_signal_boost(spec.name, q_lower)
        if boost > 0.0:
            score += boost
            if boost_label is not None:
                matched_signals.append(boost_label)

        if score >= MIN_DETERMINISTIC_SCORE and matched_signals:
            scored.append((score, len(matched_signals), index, spec, matched_signals))

    scored.sort(key=lambda row: (-row[0], -row[1], row[2]))

    planned: list[PlannedToolInvocation] = []
    seen_names: set[str] = set()
    for _score, _count, _idx, spec, signals in scored:
        if spec.name in seen_names:
            continue
        seen_names.add(spec.name)
        reason_signals = ", ".join(signals[:4])
        planned.append(
            PlannedToolInvocation(
                tool_name=spec.name,
                query=_extract_tool_query(spec.name, clean_question),
                reason=f"Deterministic multi-signal match: {reason_signals}",
                planner_mode="deterministic",
            )
        )
        if len(planned) >= effective_max:
            break

    return planned


class AgenticToolDispatcher:
    """ADR-004 read-only campus tool dispatcher with LLM + deterministic fallback."""

    def plan_tool_calls(
        self,
        question: str,
        *,
        include_personal: bool = False,
        available_tools: Sequence[ToolSpec] = DEFAULT_CAMPUS_TOOL_SPECS,
        max_tools: int = MAX_TOOLS_HARD_CAP,
        llm_timeout_seconds: float = 8.0,
    ) -> list[PlannedToolInvocation]:
        """Select up to `min(max_tools, 3)` whitelisted read-only tools for `question`.

        Personal (`requires_auth=True`) tools are always stripped when `include_personal=False`.
        """
        clean_question = question.strip()
        effective_max = min(max_tools, MAX_TOOLS_HARD_CAP)
        if not clean_question or effective_max <= 0:
            return []

        allowed_specs: list[ToolSpec] = []
        allowed_by_name: dict[str, ToolSpec] = {}
        for spec in available_tools:
            if spec.requires_auth and not include_personal:
                continue
            if spec.name in allowed_by_name:
                continue
            allowed_specs.append(spec)
            allowed_by_name[spec.name] = spec

        if not allowed_specs:
            return []

        cfg = load_llm_config()
        if cfg.provider == "openai_compatible":
            llm_plan = _plan_with_llm(
                cfg=cfg,
                clean_question=clean_question,
                allowed_specs=allowed_specs,
                allowed_by_name=allowed_by_name,
                effective_max=effective_max,
                llm_timeout_seconds=llm_timeout_seconds,
            )
            if llm_plan is not None:
                return llm_plan

        return _plan_deterministically(
            clean_question=clean_question,
            allowed_specs=allowed_specs,
            effective_max=effective_max,
        )
