"""Unit tests for DES-05 multi-turn query planner and ADR-004 agentic campus tool dispatcher."""

from __future__ import annotations

from dataclasses import fields

import pytest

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
