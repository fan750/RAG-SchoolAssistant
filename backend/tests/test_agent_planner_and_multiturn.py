"""Unit tests for DES-05 multi-turn query planner and ADR-004 agentic campus tool dispatcher."""

from __future__ import annotations

import json
from dataclasses import fields
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.modules.qa.orchestrator.agent_tools import (
    DEFAULT_CAMPUS_TOOL_SPECS,
    AgenticToolDispatcher,
    PlannedToolInvocation,
    ToolSpec,
)
from app.modules.qa.orchestrator.planner import (
    MAX_HISTORY_TURNS,
    MultiTurnQueryPlanner,
    PlannedQuery,
    PriorTurnContext,
)

# ---------------------------------------------------------------------------
# 1. MultiTurnQueryPlanner (#74 §4.1)
# ---------------------------------------------------------------------------


def test_prior_turn_context_structurally_excludes_assistant_answer_prose() -> None:
    """#74 §4.1: PriorTurnContext must never store or expose assistant answer prose."""
    field_names = {f.name for f in fields(PriorTurnContext)}
    assert field_names == {"turn_index", "question", "result_type", "entity_titles", "scenes"}
    forbidden_answer_fields = {"answer", "answer_text", "assistant_answer", "response", "summary"}
    assert field_names.isdisjoint(forbidden_answer_fields)


@pytest.mark.parametrize(
    ("followup_question", "expected_aspect"),
    [
        ("它几点开始？", "time"),
        ("这个怎么报名？", "registration"),
        ("那个要收费吗？", "fee"),
        ("还是在衷和楼A报告厅吗？", "location"),
        ("还在四平路校区吗？", "location"),
        ("那地点呢？", "location"),
        ("那时间呢？", "time"),
        ("改到哪了？", "location"),
        ("变了吗？", None),
        ("怎么报名？", "registration"),
        ("几点开始？", "time"),
        ("在哪举办？", "location"),
        ("费用呢？", "fee"),
        ("那它改到哪了？", "location"),
    ],
)
def test_planner_resolves_all_followup_pronouns_and_ellipses(
    followup_question: str,
    expected_aspect: str | None,
) -> None:
    planner = MultiTurnQueryPlanner()
    history = [
        PriorTurnContext(
            turn_index=1,
            question="周五人工智能前沿讲座在哪个报告厅？",
            result_type="complete",
            entity_titles=("人工智能前沿讲座",),
            scenes=("lecture",),
        )
    ]

    planned = planner.resolve_followup_query(followup_question, history)
    assert isinstance(planned, PlannedQuery)
    assert planned.original_question == followup_question
    assert planned.is_followup is True
    assert planned.carried_entities == ("人工智能前沿讲座",)
    assert "人工智能前沿讲座" in planned.resolved_query
    if expected_aspect is not None:
        assert expected_aspect in planned.requested_aspects
    assert planned.notes


def test_planner_extracts_all_eight_requested_aspects() -> None:
    planner = MultiTurnQueryPlanner()
    cases: list[tuple[str, str]] = [
        ("图书馆周末几点开门？", "time"),
        ("学术报告在哪个报告厅举办？", "location"),
        ("这个比赛怎么报名预约？", "registration"),
        ("游泳馆门票收费多少钱？", "fee"),
        ("今天课表和校历第几周安排？", "schedule"),
        ("软件工程这门课评课和给分怎么样？", "review"),
        ("嘉定11号线短驳车和校车班次？", "shuttle"),
        ("四平路教学楼现在哪里有空教室自习？", "room"),
    ]
    for question, aspect in cases:
        planned = planner.resolve_followup_query(question, [])
        assert aspect in planned.requested_aspects, f"Expected {aspect!r} in {planned}"


def test_planner_across_1_to_6_turns_and_5_turn_window_truncation() -> None:
    """Verify follow-up entity carry works across 1..5 prior turns and truncates turn 1 at 6."""
    planner = MultiTurnQueryPlanner()

    anchor = PriorTurnContext(
        turn_index=1,
        question="周五《量子计算前沿讲座》在哪个报告厅？",
        result_type="complete",
        entity_titles=(),
        scenes=("lecture",),
    )

    # 1..5 prior turns (anchor + 0..4 bare follow-ups): anchor remains inside the 5-turn window.
    bare_followups = [
        PriorTurnContext(turn_index=2, question="它几点开始？", result_type="complete"),
        PriorTurnContext(turn_index=3, question="还是在A报告厅吗？", result_type="pending_only"),
        PriorTurnContext(turn_index=4, question="那时间变了吗？", result_type="partial_missing"),
        PriorTurnContext(turn_index=5, question="要收费吗？", result_type="complete"),
    ]
    for prior_count in range(1, MAX_HISTORY_TURNS + 1):
        history = [anchor, *bare_followups[: prior_count - 1]]
        planned = planner.resolve_followup_query("怎么报名？", history)
        assert planned.is_followup is True
        assert planned.carried_entities == ("量子计算前沿讲座",)
        assert "量子计算前沿讲座" in planned.resolved_query
        assert "registration" in planned.requested_aspects

    # 6 prior turns: turn 1 ("量子计算前沿讲座") falls OUTSIDE the 5-turn window (turns 2..6).
    sixth_turn = PriorTurnContext(turn_index=6, question="费用呢？", result_type="refused")
    six_turn_history = [anchor, *bare_followups, sixth_turn]
    planned_after_six = planner.resolve_followup_query("怎么报名？", six_turn_history)
    assert planned_after_six.is_followup is True
    assert "量子计算前沿讲座" not in planned_after_six.carried_entities
    assert "量子计算前沿讲座" not in planned_after_six.resolved_query
    assert planned_after_six.carried_entities == ()
    assert planned_after_six.resolved_query == "怎么报名？"

    # Even if caller passes max_history > 5, hard 5-turn cap still truncates turn 1.
    planned_capped = planner.resolve_followup_query(
        "怎么报名？",
        six_turn_history,
        max_history=10,
    )
    assert planned_capped.carried_entities == ()
    assert "量子计算前沿讲座" not in planned_capped.resolved_query


def test_planner_ignores_incomplete_turns_and_switches_to_newest_topic() -> None:
    planner = MultiTurnQueryPlanner()
    history = [
        PriorTurnContext(
            turn_index=1,
            question="周五人工智能讲座在哪？",
            result_type="complete",
            entity_titles=("人工智能讲座",),
        ),
        PriorTurnContext(
            turn_index=2,
            question="同济数学建模竞赛什么时候截止？",
            result_type="partial_pending_change",
            entity_titles=("同济数学建模竞赛",),
        ),
        PriorTurnContext(
            turn_index=3,
            question="未完成的查询",
            result_type="processing",
            entity_titles=("不应被采纳的草稿实体",),
        ),
        PriorTurnContext(
            turn_index=4,
            question="敏感拦截轮次",
            result_type="pending_moderation",
            entity_titles=("被拦截实体",),
        ),
    ]

    planned = planner.resolve_followup_query("它怎么报名？", history)
    assert planned.is_followup is True
    assert planned.carried_entities == ("同济数学建模竞赛",)
    assert "同济数学建模竞赛" in planned.resolved_query
    assert "不应被采纳的草稿实体" not in planned.resolved_query
    assert "被拦截实体" not in planned.resolved_query


@pytest.mark.parametrize(
    "standalone_question",
    [
        "同济大学四平路校区图书馆周末几点开门呢？",
        "全国大学生数学建模竞赛怎么报名？",
        "2026年校园马拉松几点开始？",
        "校庆晚会在哪举办？",
        "这个学期校历第几周？",
        "嘉定校区11号线短驳车几点发车？",
        "校医院口腔科怎么挂号？",
        "今天有什么课？",
    ],
)
def test_planner_leaves_standalone_questions_unmodified(standalone_question: str) -> None:
    planner = MultiTurnQueryPlanner()
    history = [
        PriorTurnContext(
            turn_index=1,
            question="周五人工智能前沿讲座在哪个报告厅？",
            result_type="complete",
            entity_titles=("人工智能前沿讲座",),
            scenes=("lecture",),
        )
    ]

    planned = planner.resolve_followup_query(standalone_question, history)
    assert planned.is_followup is False
    assert planned.original_question == standalone_question
    assert planned.resolved_query == standalone_question
    assert planned.carried_entities == ()
    assert "人工智能前沿讲座" not in planned.resolved_query


def test_planner_handles_empty_history_and_contrast_followup() -> None:
    planner = MultiTurnQueryPlanner()

    # No history -> even pronoun phrasing cannot resolve as follow-up.
    first_turn = planner.resolve_followup_query("它几点开始？", [])
    assert first_turn.is_followup is False
    assert first_turn.resolved_query == "它几点开始？"
    assert first_turn.carried_entities == ()

    # Short contrast follow-up ("嘉定校区呢？") carries prior library topic.
    history = [
        PriorTurnContext(
            turn_index=1,
            question="四平路校区图书馆周末几点开门？",
            result_type="complete",
            entity_titles=("四平路校区图书馆",),
            scenes=("venue",),
        )
    ]
    contrast = planner.resolve_followup_query("嘉定校区呢？", history)
    assert contrast.is_followup is True
    assert contrast.carried_entities == ("四平路校区图书馆",)
    assert "四平路校区图书馆" in contrast.resolved_query
    assert "嘉定校区" in contrast.resolved_query


# ---------------------------------------------------------------------------
# 2. AgenticToolDispatcher (ADR-004)
# ---------------------------------------------------------------------------


def _make_chat_response(content: str, status_code: int = 200) -> httpx.Response:
    request = httpx.Request("POST", "http://127.0.0.1:3425/v1/chat/completions")
    return httpx.Response(
        status_code=status_code,
        request=request,
        json={"choices": [{"message": {"content": content}}]},
    )


def test_default_campus_tool_specs_cover_all_16_readonly_tools() -> None:
    names = {spec.name for spec in DEFAULT_CAMPUS_TOOL_SPECS}
    expected = {
        "calendar_week",
        "today_schedule",
        "week_digest",
        "canvas_assignments",
        "jw_grades",
        "jw_notices",
        "library_hours",
        "library_search",
        "clinic_guide",
        "service_find",
        "notices_search",
        "yourtj_courses",
        "yourtj_wiki",
        "bus_shuttle",
        "rooms_search",
        "sports_hours",
    }
    assert names == expected
    assert len(DEFAULT_CAMPUS_TOOL_SPECS) == 16

    by_name = {spec.name: spec for spec in DEFAULT_CAMPUS_TOOL_SPECS}
    assert by_name["yourtj_courses"].source_kind == "community_yourtj"
    assert by_name["yourtj_wiki"].source_kind == "community_yourtj"
    for official_name in expected - {"yourtj_courses", "yourtj_wiki"}:
        assert by_name[official_name].source_kind == "official_tongji"

    auth_tools = {spec.name for spec in DEFAULT_CAMPUS_TOOL_SPECS if spec.requires_auth}
    assert auth_tools == {
        "today_schedule",
        "week_digest",
        "canvas_assignments",
        "jw_grades",
        "jw_notices",
    }


@pytest.mark.parametrize(
    ("question", "include_personal", "expected_primary_tool"),
    [
        ("现在是第几周？国庆放假调休怎么安排？", False, "calendar_week"),
        ("今天有什么课，几点上课？", True, "today_schedule"),
        ("帮我看看未来七天的本周课表和排课安排", True, "week_digest"),
        ("我有哪些快截止的 Canvas 作业和 DDL？", True, "canvas_assignments"),
        ("帮我查一下这学期成绩和 GPA 绩点", True, "jw_grades"),
        ("教务处最新选课通知和补考公告在哪看？", True, "jw_notices"),
        ("四平路校区图书馆周末几点闭馆？", False, "library_hours"),
        ("帮我查一下图书馆有没有《深入理解计算机系统》馆藏", False, "library_search"),
        ("校医院口腔科门诊挂号和就医指南", False, "clinic_guide"),
        ("在读证明怎么在一网通办办理？", False, "service_find"),
        ("最近学校有哪些学术讲座通知公告？", False, "notices_search"),
        ("《软件工程》评课怎么样，老师给分好吗？", False, "yourtj_courses"),
        ("同济新生生活攻略百科 wiki 在哪查？", False, "yourtj_wiki"),
        ("嘉定校区11号线短驳车和到四平校车班次", False, "bus_shuttle"),
        ("四平路南楼现在有哪些空教室可以自习？", False, "rooms_search"),
        ("游泳馆和羽毛球馆周末几点开放？", False, "sports_hours"),
    ],
)
def test_dispatcher_deterministic_routing_across_all_campus_scenes(
    monkeypatch: pytest.MonkeyPatch,
    question: str,
    include_personal: bool,
    expected_primary_tool: str,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    def _forbid_http(*_args: Any, **_kwargs: Any) -> httpx.Response:
        raise AssertionError("httpx.post must not be called when LLM_PROVIDER != openai_compatible")

    monkeypatch.setattr(httpx, "post", _forbid_http)

    dispatcher = AgenticToolDispatcher()
    invocations = dispatcher.plan_tool_calls(question, include_personal=include_personal)

    assert invocations, f"Expected at least one tool for {question!r}"
    assert invocations[0].tool_name == expected_primary_tool
    assert all(inv.planner_mode == "deterministic" for inv in invocations)
    assert len(invocations) <= 3
    assert len({inv.tool_name for inv in invocations}) == len(invocations)


def test_dispatcher_strips_personal_tools_when_include_personal_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    dispatcher = AgenticToolDispatcher()
    personal_queries = [
        "今天有什么课？",
        "未来七天周课表安排",
        "Canvas 作业 DDL 什么时候截止？",
        "查一下我的成绩和绩点 GPA",
    ]
    for query in personal_queries:
        assert dispatcher.plan_tool_calls(query, include_personal=False) == []

    # Mixed personal + public query only keeps public tools when include_personal=False.
    mixed = dispatcher.plan_tool_calls(
        "查一下今天课表、Canvas作业DDL、四平路图书馆几点闭馆",
        include_personal=False,
    )
    assert [inv.tool_name for inv in mixed] == ["library_hours"]


def test_dispatcher_enforces_max_3_cap_and_deduplication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    dispatcher = AgenticToolDispatcher()
    mega_question = (
        "查一下今天课表、Canvas作业DDL、成绩绩点GPA、四平图书馆几点闭馆、"
        "校医院口腔科挂号、嘉定11号线短驳车、游泳馆开放时间、南楼空教室"
    )

    capped_default = dispatcher.plan_tool_calls(mega_question, include_personal=True)
    assert len(capped_default) == 3
    assert len({inv.tool_name for inv in capped_default}) == 3

    # Even when caller passes max_tools=8, ADR-004 hard ceiling keeps <= 3.
    capped_hard = dispatcher.plan_tool_calls(mega_question, include_personal=True, max_tools=8)
    assert len(capped_hard) == 3

    capped_one = dispatcher.plan_tool_calls(mega_question, include_personal=True, max_tools=1)
    assert len(capped_one) == 1

    assert dispatcher.plan_tool_calls(mega_question, include_personal=True, max_tools=0) == []

    # Duplicate ToolSpec entries in available_tools never cause duplicate invocations.
    dup_specs = [DEFAULT_CAMPUS_TOOL_SPECS[0], DEFAULT_CAMPUS_TOOL_SPECS[0]]
    deduped = dispatcher.plan_tool_calls("现在是第几周？", available_tools=dup_specs)
    assert [inv.tool_name for inv in deduped] == ["calendar_week"]


def test_dispatcher_llm_mode_validates_whitelist_auth_dedupe_and_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:3425/v1")
    monkeypatch.setenv("LLM_MODEL", "test-planner-model")
    get_settings.cache_clear()

    captured_kwargs: dict[str, Any] = {}

    def fake_post(url: str, **kwargs: Any) -> httpx.Response:
        captured_kwargs["url"] = url
        captured_kwargs.update(kwargs)
        llm_payload = {
            "tools": [
                {"tool_name": "canvas_submit_write", "query": "hack", "reason": "unknown write"},
                {"tool_name": "jw_grades", "query": "成绩", "reason": "personal blocked"},
                {"tool_name": "library_hours", "query": "四平图书馆", "reason": "查闭馆时间"},
                {"tool_name": "library_hours", "query": "重复条目", "reason": "duplicate"},
                {"tool_name": "bus_shuttle", "query": "嘉定短驳", "reason": "查短驳班次"},
                {"tool_name": "sports_hours", "query": "游泳馆", "reason": "查开放时间"},
                {"tool_name": "rooms_search", "query": "空教室", "reason": "exceeds cap 3"},
            ]
        }
        return _make_chat_response(f"```json\n{json.dumps(llm_payload, ensure_ascii=False)}\n```")

    monkeypatch.setattr(httpx, "post", fake_post)

    dispatcher = AgenticToolDispatcher()
    result = dispatcher.plan_tool_calls(
        "查图书馆、短驳车、游泳馆和空教室",
        include_personal=False,
        max_tools=5,
        llm_timeout_seconds=4.5,
    )

    assert captured_kwargs["url"] == "http://127.0.0.1:3425/v1/chat/completions"
    assert captured_kwargs["timeout"] == 4.5
    assert [inv.tool_name for inv in result] == ["library_hours", "bus_shuttle", "sports_hours"]
    assert all(isinstance(inv, PlannedToolInvocation) for inv in result)
    assert all(inv.planner_mode == "llm" for inv in result)
    assert result[0].query == "四平图书馆"


def test_dispatcher_llm_mode_rejects_only_unknown_tools_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    get_settings.cache_clear()

    def fake_post(_url: str, **_kwargs: Any) -> httpx.Response:
        return _make_chat_response(
            json.dumps(
                {
                    "tools": [
                        {"tool_name": "rm_rf_shell", "query": "/", "reason": "forbidden"},
                        {"tool_name": "library_seats_reserve", "query": "seat", "reason": "write"},
                    ]
                }
            )
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    dispatcher = AgenticToolDispatcher()
    result = dispatcher.plan_tool_calls("四平路图书馆周末几点闭馆？", include_personal=False)
    assert result == []


@pytest.mark.parametrize(
    "failure_mode",
    ["timeout", "connect_error", "http_503", "malformed_json", "missing_tools_key"],
)
def test_dispatcher_falls_back_deterministically_on_httpx_or_json_errors(
    monkeypatch: pytest.MonkeyPatch,
    failure_mode: str,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    get_settings.cache_clear()

    def fake_post(url: str, **_kwargs: Any) -> httpx.Response:
        req = httpx.Request("POST", url)
        if failure_mode == "timeout":
            raise httpx.ReadTimeout("timed out", request=req)
        if failure_mode == "connect_error":
            raise httpx.ConnectError("connection refused", request=req)
        if failure_mode == "http_503":
            return httpx.Response(status_code=503, request=req, text="service unavailable")
        if failure_mode == "malformed_json":
            return _make_chat_response("{this is not valid json")
        return _make_chat_response(json.dumps({"unexpected": []}))

    monkeypatch.setattr(httpx, "post", fake_post)

    dispatcher = AgenticToolDispatcher()
    result = dispatcher.plan_tool_calls("四平路校区图书馆周末几点闭馆？", include_personal=False)

    assert [inv.tool_name for inv in result] == ["library_hours"]
    assert result[0].planner_mode == "deterministic"


def test_dispatcher_supports_custom_available_tools_subset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    custom_tool = ToolSpec(
        name="custom_canteen_menu",
        description="查询学苑食堂今日菜单",
        requires_auth=False,
        source_kind="official_tongji",
        keywords=("食堂菜单", "学苑食堂", "红烧肉"),
    )
    dispatcher = AgenticToolDispatcher()
    result = dispatcher.plan_tool_calls(
        "今天学苑食堂菜单有红烧肉吗？",
        available_tools=(custom_tool,),
    )
    assert len(result) == 1
    assert result[0].tool_name == "custom_canteen_menu"
    assert result[0].planner_mode == "deterministic"


def test_dispatcher_returns_empty_for_unrelated_chitchat_and_extracts_quoted_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    get_settings.cache_clear()

    dispatcher = AgenticToolDispatcher()
    assert dispatcher.plan_tool_calls("你好，谢谢你！", include_personal=True) == []
    assert dispatcher.plan_tool_calls("   ", include_personal=True) == []

    book_plan = dispatcher.plan_tool_calls(
        "帮我查一下图书馆有没有《深入理解计算机系统》馆藏",
        include_personal=False,
    )
    assert [inv.tool_name for inv in book_plan] == ["library_search"]
    assert book_plan[0].query == "深入理解计算机系统"
