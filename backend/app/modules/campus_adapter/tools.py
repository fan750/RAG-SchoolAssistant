"""Natural-language intent router bridging DES-05 Q&A turns to read-only tongji-cli tools."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.modules.campus_adapter.runner import CliRunResult, TongjiCliRunner, get_runner
from app.modules.campus_adapter.schemas import OFFICIAL_PORTAL_URLS, YOURTJ_COMMUNITY_NOTICE

SourceKind = Literal["official_tongji", "community_yourtj"]

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
MAX_TOOLS_PER_QUESTION = 3
MAX_TRACE_ITEMS = 10

_QUOTED_PHRASE_RE = re.compile(r"[《「“\"]([^》」”\"]{1,40})[》」”\"]")
_PUNCT_RE = re.compile(r"[？?！!。，,、；;：:（）()\[\]【】\s]+")

_STOP_PHRASES: tuple[str, ...] = (
    "请问一下",
    "帮我查一下",
    "帮我看看",
    "麻烦查一下",
    "帮忙查一下",
    "请帮我",
    "帮我查",
    "查一下",
    "搜一下",
    "找一下",
    "请问",
    "想问",
    "想知道",
    "同济大学",
    "同济",
    "有没有",
    "有什么",
    "有哪些",
    "怎么样",
    "好不好",
    "怎么办理",
    "怎么办",
    "如何办理",
    "如何申请",
    "怎么申请",
    "怎么查",
    "在哪查",
    "这本书",
    "这门课",
    "课程评价",
    "选课推荐",
    "评课",
    "评价",
    "给分",
    "口碑",
    "水课",
    "图书馆",
    "馆藏",
    "借书",
    "找书",
    "查书",
    "办事指南",
    "一网通办",
    "流程",
    "指南",
    "通知",
    "公告",
    "攻略",
    "百科",
    "yourtj",
    "YourTJ",
    "YOURTJ",
    "wiki",
    "Wiki",
    "WIKI",
    "的",
    "吗",
    "呢",
    "吧",
    "啊",
)


@dataclass(frozen=True, slots=True)
class CampusToolTrace:
    """Compact structured trace of a single read-only tongji-cli tool execution."""

    tool_name: str
    source_kind: SourceKind
    status: str
    summary_text: str
    official_url: str
    fetched_at: str
    items: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class _PlannedToolCall:
    tool_name: str
    args: tuple[str, ...]
    source_kind: SourceKind
    payload_key: str
    official_url: str
    is_personal: bool


def _extract_keyword(question: str, fallback: str) -> str:
    quoted = _QUOTED_PHRASE_RE.search(question)
    if quoted:
        phrase = quoted.group(1).strip()
        if phrase:
            return phrase[:60]

    cleaned = question.strip()
    for phrase in _STOP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")
    cleaned = _PUNCT_RE.sub(" ", cleaned).strip()
    tokens = [tok for tok in cleaned.split() if len(tok) >= 2]
    if tokens:
        return " ".join(tokens[:3])[:60]
    compact = cleaned.replace(" ", "")
    return compact[:60] if compact else fallback


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in text for kw in keywords)


def _plan_tool_calls(question: str, allow_personal: bool) -> list[_PlannedToolCall]:
    q = question.strip()
    if not q:
        return []
    q_lower = q.lower()
    planned: list[_PlannedToolCall] = []
    seen_tools: set[str] = set()

    def add_plan(call: _PlannedToolCall) -> None:
        if call.is_personal and not allow_personal:
            return
        if call.tool_name in seen_tools or len(planned) >= MAX_TOOLS_PER_QUESTION:
            return
        seen_tools.add(call.tool_name)
        planned.append(call)

    # 1. Teaching week / school calendar (public)
    if _contains_any(q, ("第几周", "教学周", "校历", "当前学期", "哪一学期", "放假", "调休")):
        add_plan(
            _PlannedToolCall(
                tool_name="calendar_week",
                args=("calendar", "week"),
                source_kind="official_tongji",
                payload_key="calendar",
                official_url=OFFICIAL_PORTAL_URLS["calendar"],
                is_personal=False,
            )
        )

    # 2. Today schedule / weekly timetable (personal)
    wants_today = _contains_any(q, ("今天", "今日")) and _contains_any(
        q, ("课表", "有课", "有什么课", "上课", "安排", "日程", "作业", "待办")
    )
    wants_next_week = _contains_any(q, ("下周", "下星期")) and _contains_any(
        q, ("课表", "有课", "有什么课", "排课", "上课", "课程")
    )
    wants_seven_days = _contains_any(q, ("未来七天", "未来一周", "未来7天", "这周安排"))
    wants_this_week = _contains_any(q, ("课表", "排课", "有什么课", "几点上课", "本周课"))

    if wants_today:
        add_plan(
            _PlannedToolCall(
                tool_name="today_schedule",
                args=("today",),
                source_kind="official_tongji",
                payload_key="today",
                official_url=OFFICIAL_PORTAL_URLS["jw"],
                is_personal=True,
            )
        )
    elif wants_seven_days:
        add_plan(
            _PlannedToolCall(
                tool_name="week_schedule",
                args=("week",),
                source_kind="official_tongji",
                payload_key="week",
                official_url=OFFICIAL_PORTAL_URLS["jw"],
                is_personal=True,
            )
        )
    elif wants_next_week:
        add_plan(
            _PlannedToolCall(
                tool_name="jw_timetable_next",
                args=("jw", "timetable", "--week", "next"),
                source_kind="official_tongji",
                payload_key="jw",
                official_url=OFFICIAL_PORTAL_URLS["jw"],
                is_personal=True,
            )
        )
    elif wants_this_week:
        add_plan(
            _PlannedToolCall(
                tool_name="jw_timetable_this",
                args=("jw", "timetable", "--week", "this"),
                source_kind="official_tongji",
                payload_key="jw",
                official_url=OFFICIAL_PORTAL_URLS["jw"],
                is_personal=True,
            )
        )

    # 3. Canvas assignments / deadlines (personal)
    if _contains_any(q_lower, ("作业", "ddl", "截止", "canvas")):
        if _contains_any(q, ("逾期", "过期", "欠交", "没交")):
            add_plan(
                _PlannedToolCall(
                    tool_name="canvas_assignments_overdue",
                    args=("canvas", "assignments", "--overdue"),
                    source_kind="official_tongji",
                    payload_key="canvas",
                    official_url=OFFICIAL_PORTAL_URLS["canvas"],
                    is_personal=True,
                )
            )
        elif not wants_today and not wants_seven_days:
            add_plan(
                _PlannedToolCall(
                    tool_name="canvas_assignments_upcoming",
                    args=("canvas", "assignments", "--next", "7d"),
                    source_kind="official_tongji",
                    payload_key="canvas",
                    official_url=OFFICIAL_PORTAL_URLS["canvas"],
                    is_personal=True,
                )
            )

    # 4. Grades & credits (personal)
    if _contains_any(q_lower, ("成绩", "绩点", "gpa", "总评", "考试分数")):
        add_plan(
            _PlannedToolCall(
                tool_name="jw_grades",
                args=("jw", "grades"),
                source_kind="official_tongji",
                payload_key="jw",
                official_url=OFFICIAL_PORTAL_URLS["jw"],
                is_personal=True,
            )
        )
    if _contains_any(q, ("学分", "修读情况", "培养计划")):
        add_plan(
            _PlannedToolCall(
                tool_name="jw_credits",
                args=("jw", "credits"),
                source_kind="official_tongji",
                payload_key="jw",
                official_url=OFFICIAL_PORTAL_URLS["jw"],
                is_personal=True,
            )
        )

    # 5. Library: hours (public), books (public), loans (personal), seats (personal)
    if "图书馆" in q and _contains_any(q, ("几点", "开放", "闭馆", "开门", "关门", "时间")):
        campus = "嘉定" if "嘉定" in q else ("沪北" if "沪北" in q else "四平")
        add_plan(
            _PlannedToolCall(
                tool_name="library_hours",
                args=("library", "hours", campus),
                source_kind="official_tongji",
                payload_key="library",
                official_url=OFFICIAL_PORTAL_URLS["library"],
                is_personal=False,
            )
        )
    if _contains_any(q, ("找书", "馆藏", "图书检索", "有没有这本书", "查书", "借这本书")):
        kw = _extract_keyword(q, fallback="计算机")
        add_plan(
            _PlannedToolCall(
                tool_name="library_search",
                args=("library", "search", kw),
                source_kind="official_tongji",
                payload_key="library",
                official_url=OFFICIAL_PORTAL_URLS["library"],
                is_personal=False,
            )
        )
    if _contains_any(q, ("在借", "借阅", "借了哪些书", "还书", "到期图书")):
        add_plan(
            _PlannedToolCall(
                tool_name="library_loans",
                args=("library", "loans"),
                source_kind="official_tongji",
                payload_key="library",
                official_url=OFFICIAL_PORTAL_URLS["library"],
                is_personal=True,
            )
        )
    if _contains_any(q, ("余座", "空座", "座位", "自习位")) and _contains_any(
        q, ("图书馆", "座位", "余座", "空座", "自习")
    ):
        today_iso = dt.datetime.now(SHANGHAI_TZ).date().isoformat()
        add_plan(
            _PlannedToolCall(
                tool_name="library_seats",
                args=("library", "seats", "availability", "--date", today_iso),
                source_kind="official_tongji",
                payload_key="library",
                official_url=OFFICIAL_PORTAL_URLS["space"],
                is_personal=True,
            )
        )

    # 6. Shuttle bus / metro shuttle (public schedule via bus commands)
    if _contains_any(q, ("短驳", "11号线", "14号线", "封浜", "汽车城", "地铁接驳")):
        line = "14" if ("14" in q or "封浜" in q) else "11"
        shuttle_args: list[str] = ["bus", "shuttle", "--line", line]
        if "封浜" in q:
            shuttle_args.extend(["--from", "封浜"])
        elif "汽车城" in q:
            shuttle_args.extend(["--from", "上海汽车城"])
        elif "嘉定" in q:
            shuttle_args.extend(["--from", "嘉定"])
        add_plan(
            _PlannedToolCall(
                tool_name="bus_shuttle",
                args=tuple(shuttle_args),
                source_kind="official_tongji",
                payload_key="bus",
                official_url=OFFICIAL_PORTAL_URLS["bus"],
                is_personal=False,
            )
        )
    elif _contains_any(q, ("校车", "班车", "嘉定到四平", "四平到嘉定")):
        idx_jd = q.find("嘉定")
        idx_sp = q.find("四平")
        if idx_sp != -1 and (idx_jd == -1 or idx_sp < idx_jd):
            from_campus, to_campus = "四平", "嘉定"
        else:
            from_campus, to_campus = "嘉定", "四平"
        add_plan(
            _PlannedToolCall(
                tool_name="bus_next",
                args=("bus", "next", "--from", from_campus, "--to", to_campus),
                source_kind="official_tongji",
                payload_key="bus",
                official_url=OFFICIAL_PORTAL_URLS["bus"],
                is_personal=False,
            )
        )

    # 7. Campus card balance (personal)
    if _contains_any(q, ("一卡通", "校园卡", "饭卡")) and _contains_any(
        q, ("余额", "多少钱", "还有", "查")
    ):
        add_plan(
            _PlannedToolCall(
                tool_name="card_balance",
                args=("card", "balance"),
                source_kind="official_tongji",
                payload_key="card",
                official_url=OFFICIAL_PORTAL_URLS["card"],
                is_personal=True,
            )
        )

    # 8. Clinic guide / hours (public)
    if _contains_any(q, ("校医院", "门诊", "看病", "挂号", "医务室")):
        departments = ("内科", "外科", "全科", "妇科", "中医科", "口腔科", "眼科", "皮肤科")
        matched_dept = next((dept for dept in departments if dept in q), None)
        if matched_dept is not None:
            add_plan(
                _PlannedToolCall(
                    tool_name="clinic_hours",
                    args=("clinic", "hours", "--department", matched_dept),
                    source_kind="official_tongji",
                    payload_key="clinic",
                    official_url=OFFICIAL_PORTAL_URLS["clinic"],
                    is_personal=False,
                )
            )
        else:
            add_plan(
                _PlannedToolCall(
                    tool_name="clinic_guide",
                    args=("clinic", "guide"),
                    source_kind="official_tongji",
                    payload_key="clinic",
                    official_url=OFFICIAL_PORTAL_URLS["clinic"],
                    is_personal=False,
                )
            )

    # 9. YourTJ course reviews & campus wiki (public community)
    if _contains_any(
        q_lower,
        ("评课", "评价", "给分", "选课推荐", "老师怎么样", "课怎么样", "yourtj", "水课"),
    ):
        kw = _extract_keyword(q, fallback="软件工程")
        add_plan(
            _PlannedToolCall(
                tool_name="yourtj_courses",
                args=(
                    "yourtj",
                    "courses",
                    "--keyword",
                    kw,
                    "--with-reviews",
                    "--sort",
                    "rating",
                    "--size",
                    "5",
                ),
                source_kind="community_yourtj",
                payload_key="yourtj",
                official_url=OFFICIAL_PORTAL_URLS["yourtj_courses"],
                is_personal=False,
            )
        )
    if _contains_any(q_lower, ("攻略", "百科", "wiki", "新生指南", "生活经验")):
        kw = _extract_keyword(q, fallback="同济")
        add_plan(
            _PlannedToolCall(
                tool_name="yourtj_wiki",
                args=("yourtj", "wiki", "search", kw, "--limit", "5"),
                source_kind="community_yourtj",
                payload_key="yourtj",
                official_url=OFFICIAL_PORTAL_URLS["yourtj_wiki"],
                is_personal=False,
            )
        )

    # 10. Official service guides & campus notices (public)
    if _contains_any(q, ("怎么办", "办理", "证明", "补办", "一网通办", "成绩单", "转专业")):
        kw = _extract_keyword(q, fallback="在读证明")
        add_plan(
            _PlannedToolCall(
                tool_name="service_find",
                args=("service", "find", kw),
                source_kind="official_tongji",
                payload_key="service",
                official_url=OFFICIAL_PORTAL_URLS["service"],
                is_personal=False,
            )
        )
    if _contains_any(q, ("通知", "公告")) and not _contains_any(q, ("课表", "成绩")):
        kw = _extract_keyword(q, fallback="通知")
        add_plan(
            _PlannedToolCall(
                tool_name="notices_search",
                args=("notices", "search", kw, "--pages", "1"),
                source_kind="official_tongji",
                payload_key="notices",
                official_url=OFFICIAL_PORTAL_URLS["notices"],
                is_personal=False,
            )
        )

    return planned


def _extract_trace_items(
    result: CliRunResult,
    payload_key: str,
) -> list[dict[str, Any]]:
    payload = result.payload
    if not payload:
        return []
    if payload_key == "today":
        combined: list[dict[str, Any]] = []
        for src in ("jw", "canvas"):
            block = payload.get(src)
            if isinstance(block, dict) and isinstance(block.get("items"), list):
                for item in block["items"]:
                    if isinstance(item, dict):
                        combined.append({"source": src, **item})
        return combined[:MAX_TRACE_ITEMS]
    block = payload.get(payload_key)
    if isinstance(block, dict) and isinstance(block.get("items"), list):
        return [item for item in block["items"] if isinstance(item, dict)][:MAX_TRACE_ITEMS]
    return []


def _format_item_brief(item: dict[str, Any]) -> str:
    for keys in (
        ("semester", "week", "date"),
        ("title", "rating_avg", "teacher"),
        ("title", "course", "due"),
        ("title", "period", "locations_as_listed"),
        ("branch", "available", "total"),
        ("from", "to", "departure"),
        ("title", "date"),
        ("course", "grade"),
        ("title",),
        ("name",),
    ):
        parts = [
            f"{item[k]}" for k in keys if k in item and item[k] is not None and str(item[k]).strip()
        ]
        if len(parts) == len(keys):
            return " · ".join(parts)
    pairs = [
        f"{k}={v}"
        for k, v in list(item.items())[:3]
        if v is not None and not isinstance(v, (dict, list))
    ]
    return ", ".join(pairs) if pairs else "已返回结构化条目"


def _build_summary_text(
    plan: _PlannedToolCall,
    result: CliRunResult,
    items: list[dict[str, Any]],
) -> str:
    prefix = "[学生社区参考 · YourTJ] " if plan.source_kind == "community_yourtj" else ""
    if result.status == "login_required":
        return f"{prefix}需要完成同济统一身份认证后方可查询该项个人数据。"
    if result.status in ("unavailable", "unverified"):
        return f"{prefix}{result.notice or '该校园服务暂未返回可核实数据，请前往官方门户查看。'}"
    if not items:
        return f"{prefix}本次实时查询成功，但当前条件或时间窗口内返回 0 条记录。"
    preview = "；".join(_format_item_brief(item) for item in items[:4])
    suffix = f"（{YOURTJ_COMMUNITY_NOTICE}）" if plan.source_kind == "community_yourtj" else ""
    return f"{prefix}共查到 {len(items)} 条结果：{preview}{suffix}"


def route_and_execute_tongji_tools(
    question: str,
    allow_personal: bool = True,
    *,
    runner: TongjiCliRunner | None = None,
) -> list[CampusToolTrace]:
    """Route natural-language campus question to whitelisted read-only tongji-cli tools."""
    plans = _plan_tool_calls(question, allow_personal=allow_personal)
    if not plans:
        return []

    cli = runner or get_runner()
    traces: list[CampusToolTrace] = []
    for plan in plans:
        result = cli.run(plan.args)
        items = _extract_trace_items(result, plan.payload_key)
        summary = _build_summary_text(plan, result, items)
        traces.append(
            CampusToolTrace(
                tool_name=plan.tool_name,
                source_kind=plan.source_kind,
                status=result.status,
                summary_text=summary,
                official_url=plan.official_url,
                fetched_at=result.fetched_at,
                items=items,
            )
        )
    return traces
