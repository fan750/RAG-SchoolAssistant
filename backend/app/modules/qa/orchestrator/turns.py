"""DES-05 citation-verified QA turns, single-repair verifier, tool hook, and SSE streaming."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.errors import AppError, get_request_id
from app.core.privacy import SanitizedQuestion, sanitize_question
from app.external_gateways.interfaces import ModelGateway
from app.external_gateways.llm_client import (
    can_fast_synthesize_verified_facts,
    is_using_default_httpx_post,
    stream_grounded_response,
    synthesize_grounded_response,
)
from app.modules.auth.guard import AuthenticatedActor, require_authenticated_actor
from app.modules.knowledge.ingest.service import extract_public_structured_fields
from app.modules.knowledge.publish.domain import Claim, EntryView, Evidence, ReadScope
from app.modules.knowledge.publish.read_service import (
    KnowledgeReadService,
    _as_utc,
    _contains_forbidden_value,
    _meaningful_tokens,
)
from app.modules.knowledge.publish.service import get_model_gateway
from app.modules.qa.orchestrator.classifier import ResultType, classify_turn_result
from app.modules.qa.orchestrator.planner import MultiTurnQueryPlanner, PriorTurnContext
from app.persistence.database import get_db
from app.persistence.models import (
    AnswerCitation,
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    ModerationTicket,
    QaAnswer,
    QaConversation,
    QaTurn,
    utcnow,
)

router = APIRouter(tags=["DES-05 QA Orchestrator"])

CampusToolRunner = Callable[[str, bool], list[Any]]
ClaimDrafter = Callable[
    [str, list[str], list[Evidence], dict[uuid.UUID, EntryVersion], int],
    list[Claim],
]
PreCommitHook = Callable[[Session], None]

_CAMPUS_TOOL_RUNNER: CampusToolRunner | None = None
_CLAIM_DRAFTER: ClaimDrafter | None = None
_PRE_COMMIT_HOOK: PreCommitHook | None = None
_MULTI_TURN_PLANNER = MultiTurnQueryPlanner()

_ASK_ROLES: frozenset[str] = frozenset({"user", "organizer", "kb_admin", "sys_admin"})

_TIME_KEYWORDS: tuple[str, ...] = (
    "几点",
    "什么时候",
    "何时",
    "时间",
    "几号",
    "哪天",
    "周几",
    "星期几",
    "日程",
    "开放时间",
)
_LOCATION_KEYWORDS: tuple[str, ...] = (
    "在哪",
    "地点",
    "哪里",
    "哪栋",
    "教室",
    "报告厅",
    "地址",
    "场地",
    "房间",
    "还是在",
)
_REGISTRATION_KEYWORDS: tuple[str, ...] = (
    "报名",
    "预约",
    "登记",
    "怎么参加",
    "参加方式",
    "办理",
    "怎么补办",
)
_MODERATION_TRIGGERS: tuple[str, ...] = (
    "__trigger_moderation__",
    "违禁测试词",
    "制作炸弹",
)
_FOLLOWUP_MARKERS: tuple[str, ...] = (
    "还是在",
    "还在",
    "那地点",
    "那时间",
    "它",
    "这个",
    "那个",
    "改到哪",
    "变了吗",
)
_PERSONAL_OR_LIVE_ONLY_KEYWORDS: tuple[str, ...] = (
    "课表",
    "排课",
    "有课",
    "上课",
    "作业",
    "ddl",
    "成绩",
    "绩点",
    "gpa",
    "学分",
    "一卡通",
    "余额",
    "借阅",
    "空位",
    "座位",
    "空教室",
    "自习室",
    "第几周",
    "教学周",
    "评课",
    "口碑",
    "给分",
    "班车",
    "短驳",
    "下一班",
)
_TIME_VALUE_RE = re.compile(
    r"(?:周[一二三四五六日天]|星期[一二三四五六日天]|每日|每天|\d{1,2}月\d{1,2}日)?"
    r"\s*\d{1,2}[:：]\d{2}(?:\s*[-~—至]\s*\d{1,2}[:：]\d{2})?"
)
_LOCATION_VALUE_RE = re.compile(r"(?:地点(?:为|在|是|：|:)?|位于|在)\s*([^，。；;\n]{1,36})")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？；;\n]+")


def set_campus_tool_runner(runner: CampusToolRunner | None) -> None:
    """Register or clear the optional DES-12 tongji-cli live tool runner."""
    global _CAMPUS_TOOL_RUNNER
    _CAMPUS_TOOL_RUNNER = runner


def get_campus_tool_runner() -> CampusToolRunner | None:
    return _CAMPUS_TOOL_RUNNER


def set_claim_drafter(drafter: ClaimDrafter | None) -> None:
    """Test hook allowing deterministic injection of malformed initial drafts to test repair."""
    global _CLAIM_DRAFTER
    _CLAIM_DRAFTER = drafter


def set_pre_commit_hook(hook: PreCommitHook | None) -> None:
    """Test hook executed right before the final commit re-check to simulate concurrent changes."""
    global _PRE_COMMIT_HOOK
    _PRE_COMMIT_HOOK = hook


class TurnCreateRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    stream: bool = True
    use_tongji_cli: bool = True


class ConfirmedFactItem(BaseModel):
    fact_key: str
    statement: str
    table_payload: dict[str, Any] | None = None


class PendingNoticeItem(BaseModel):
    field: str
    notice: str
    source_url: str


class CitationItem(BaseModel):
    fact_key: str
    chunk_id: uuid.UUID
    version_id: uuid.UUID
    source_title: str
    publisher_unit: str | None = None
    published_at: dt.datetime | None = None
    valid_until: dt.datetime | None = None
    excerpt: str = Field(max_length=200)
    source_url: str
    source_locator: str
    source_status: Literal["published", "pending_change", "expired", "withdrawn"]


class ToolTraceItem(BaseModel):
    tool_name: str
    source_kind: str
    status: str
    summary_text: str
    official_url: str
    fetched_at: str


class TimingMs(BaseModel):
    app_processing_ms: int = Field(ge=0)
    llm_wait_ms: int = Field(ge=0)
    end_to_end_ms: int = Field(ge=0)


class TurnAnswerResponse(BaseModel):
    turn_id: uuid.UUID
    answer_id: uuid.UUID
    result_type: ResultType
    confirmed_facts: list[ConfirmedFactItem] = Field(default_factory=list)
    unconfirmed_items: list[str] = Field(default_factory=list)
    pending_notices: list[PendingNoticeItem] = Field(default_factory=list)
    expired_notices: list[str] = Field(default_factory=list)
    citations: list[CitationItem] = Field(default_factory=list)
    tool_traces: list[ToolTraceItem] = Field(default_factory=list)
    summary_text: str | None = None
    help_entry_url: str | None = None
    pii_sanitized_warning: bool = False
    repair_count: int = Field(default=0, ge=0, le=1)
    timing_ms: TimingMs


class TurnHistoryItem(BaseModel):
    turn_id: uuid.UUID
    turn_index: int
    sanitized_question: str
    verification_status: str
    repair_count: int
    received_at: dt.datetime
    completed_at: dt.datetime | None = None
    answer: TurnAnswerResponse | None = None


def _build_read_scope(actor: AuthenticatedActor, scene_filter: str | None) -> ReadScope:
    if actor.roles.intersection({"kb_admin", "sys_admin"}):
        allowed = frozenset({"public", "campus_only", "internal"})
    else:
        allowed = frozenset({"public", "campus_only"})
    return ReadScope(
        actor_user_id=actor.user_id,
        allowed_visibility=allowed,
        scene_filter=scene_filter,
    )


def _load_owned_conversation(
    db: Session,
    conversation_id: uuid.UUID,
    owner_user_id: uuid.UUID,
) -> QaConversation:
    conv = db.scalar(
        select(QaConversation).where(
            QaConversation.id == conversation_id,
            QaConversation.owner_user_id == owner_user_id,
            QaConversation.deleted_at.is_(None),
        )
    )
    if conv is None:
        raise AppError(404, "CONVERSATION_NOT_FOUND", "问答会话不存在")
    return conv


def _plan_asked_items(question: str) -> list[str]:
    asked: list[str] = []
    if any(kw in question for kw in _TIME_KEYWORDS):
        asked.append("time")
    if any(kw in question for kw in _LOCATION_KEYWORDS):
        asked.append("location")
    if any(kw in question for kw in _REGISTRATION_KEYWORDS):
        asked.append("registration")
    if not asked:
        asked.append("general")
    return asked


def _build_prior_turn_contexts(
    db: Session,
    recent_turns: list[QaTurn],
) -> list[PriorTurnContext]:
    """Collect bounded prior user questions and cited entry titles (never answer prose)."""
    if not recent_turns:
        return []
    turn_ids = [t.id for t in recent_turns]
    answers_by_turn: dict[uuid.UUID, QaAnswer] = {
        ans.turn_id: ans
        for ans in db.scalars(select(QaAnswer).where(QaAnswer.turn_id.in_(turn_ids))).all()
    }
    answer_ids = [ans.id for ans in answers_by_turn.values()]
    titles_by_answer: dict[uuid.UUID, list[str]] = {}
    scenes_by_answer: dict[uuid.UUID, list[str]] = {}
    if answer_ids:
        rows = db.execute(
            select(
                AnswerCitation.answer_id,
                EntryVersion.title,
                KnowledgeEntry.scene,
            )
            .join(DocumentChunk, DocumentChunk.id == AnswerCitation.chunk_id)
            .join(EntryVersion, EntryVersion.id == DocumentChunk.version_id)
            .join(KnowledgeEntry, KnowledgeEntry.id == EntryVersion.entry_id)
            .where(AnswerCitation.answer_id.in_(answer_ids))
        ).all()
        for aid, title, scene in rows:
            t_list = titles_by_answer.setdefault(aid, [])
            if title and title not in t_list:
                t_list.append(title)
            s_list = scenes_by_answer.setdefault(aid, [])
            if scene and scene not in s_list:
                s_list.append(scene)

    contexts: list[PriorTurnContext] = []
    for turn in recent_turns:
        ans = answers_by_turn.get(turn.id)
        aid = ans.id if ans is not None else None
        contexts.append(
            PriorTurnContext(
                turn_index=turn.turn_index,
                question=turn.sanitized_question,
                result_type=ans.result_type if ans is not None else "complete",
                entity_titles=tuple(titles_by_answer.get(aid, ())) if aid is not None else (),
                scenes=tuple(scenes_by_answer.get(aid, ())) if aid is not None else (),
            )
        )
    return contexts


def _rewrite_query_with_history(
    question: str,
    recent_turns: list[QaTurn],
    db: Session | None = None,
) -> str:
    if not recent_turns:
        return question

    lightweight_contexts = [
        PriorTurnContext(
            turn_index=t.turn_index,
            question=t.sanitized_question,
            result_type="complete",
        )
        for t in recent_turns
    ]
    planned = _MULTI_TURN_PLANNER.resolve_followup_query(question, lightweight_contexts)
    if planned.is_followup:
        if db is not None:
            prior_contexts = _build_prior_turn_contexts(db, recent_turns)
            planned = _MULTI_TURN_PLANNER.resolve_followup_query(question, prior_contexts)
        if planned.resolved_query != question.strip():
            return planned.resolved_query

    question_tokens = _meaningful_tokens(question)
    is_short_followup = len(question_tokens) <= 4 or any(
        marker in question for marker in _FOLLOWUP_MARKERS
    )
    if not is_short_followup:
        return question
    # Fallback using ONLY previous question text to recover entity/topic; NEVER answer prose!
    prev_question = recent_turns[-1].sanitized_question
    return f"{prev_question} {question}".strip()


def _normalize_tool_trace(raw: Any) -> ToolTraceItem | None:
    if isinstance(raw, dict):
        tool_name = str(raw.get("tool_name") or "").strip()
        source_kind = str(raw.get("source_kind") or "official_tongji").strip()
        status = str(raw.get("status") or "unavailable").strip()
        summary_text = str(raw.get("summary_text") or "").strip()
        official_url = str(raw.get("official_url") or "").strip()
        fetched_at = str(raw.get("fetched_at") or utcnow().isoformat()).strip()
    else:
        tool_name = str(getattr(raw, "tool_name", "") or "").strip()
        source_kind = str(getattr(raw, "source_kind", "official_tongji") or "official_tongji")
        status = str(getattr(raw, "status", "unavailable") or "unavailable")
        summary_text = str(getattr(raw, "summary_text", "") or "").strip()
        official_url = str(getattr(raw, "official_url", "") or "").strip()
        fetched_at = str(getattr(raw, "fetched_at", "") or utcnow().isoformat()).strip()

    if not tool_name:
        return None
    return ToolTraceItem(
        tool_name=tool_name,
        source_kind=source_kind,
        status=status,
        summary_text=summary_text,
        official_url=official_url,
        fetched_at=fetched_at,
    )


def _hits_moderation_rule(text: str) -> bool:
    lowered = text.lower()
    return any(trigger in lowered for trigger in _MODERATION_TRIGGERS)


def _entry_relevance_score(query: str, title: str, text: str) -> float:
    q_tokens = _meaningful_tokens(query)
    if not q_tokens:
        return 0.0
    doc_tokens = _meaningful_tokens(f"{title} {text}")
    overlap = q_tokens & doc_tokens
    if not overlap:
        return 0.0
    query_multi = {tok for tok in q_tokens if len(tok) >= 2}
    overlap_multi = query_multi & doc_tokens
    if not overlap_multi:
        return 0.0
    coverage = len(overlap_multi) / max(1, len(query_multi))
    if len(overlap_multi) < 2 and coverage < 0.30:
        return 0.0
    return sum(2.5 if len(tok) >= 2 else 0.5 for tok in overlap)


def _evidence_matches_query(query: str, ev: Evidence) -> bool:
    return _entry_relevance_score(query, ev.source_title, ev.chunk_text) >= 2.5


def _extract_continuous_excerpt(chunk_text: str, anchor: str | None, max_len: int = 200) -> str:
    """Return a <=200-char continuous substring from chunk_text supporting the anchor value."""
    text = chunk_text.strip()
    if len(text) <= max_len and not anchor:
        return text

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c.strip()]
    if anchor:
        for clause in clauses:
            if anchor in clause:
                if len(clause) <= max_len:
                    return clause
                pos = clause.find(anchor)
                start = max(0, pos - (max_len - len(anchor)) // 2)
                return clause[start : start + max_len].strip()
        pos = text.find(anchor)
        if pos >= 0:
            start = max(0, pos - (max_len - len(anchor)) // 2)
            return text[start : start + max_len].strip()

    if clauses and len(clauses[0]) <= max_len:
        return clauses[0]
    return text[:max_len].strip()


def _extract_facet_value_and_chunk(
    facet: str,
    evidences: list[Evidence],
    version_map: dict[uuid.UUID, EntryVersion],
) -> tuple[str | None, Evidence | None]:
    """Find a grounded factual value and its supporting Evidence chunk for a requested facet."""
    if facet in ("time", "location", "registration"):
        # First pass: match verified structured_fields value directly inside an Evidence chunk
        for ev in evidences:
            ver = version_map.get(ev.version_id)
            if ver is None:
                continue
            public_fields = extract_public_structured_fields(ver.structured_fields)
            raw_val = public_fields.get(facet)
            if isinstance(raw_val, str) and raw_val.strip():
                val = raw_val.strip()
                if val in ev.chunk_text:
                    return val, ev

        # Second pass: fallback regex extraction strictly from verified chunk_text
        for ev in evidences:
            if facet == "time":
                match = _TIME_VALUE_RE.search(ev.chunk_text)
                if match:
                    return match.group(0).strip(), ev
            elif facet == "location":
                match = _LOCATION_VALUE_RE.search(ev.chunk_text)
                if match:
                    val = match.group(1).strip()
                    if val:
                        return val, ev
            elif facet == "registration":
                if any(kw in ev.chunk_text for kw in _REGISTRATION_KEYWORDS):
                    excerpt = _extract_continuous_excerpt(ev.chunk_text, None, max_len=120)
                    return excerpt, ev
        return None, None

    # General facet: use the highest-ranked relevant chunk
    if evidences:
        top = evidences[0]
        summary = _extract_continuous_excerpt(top.chunk_text, None, max_len=160)
        return summary, top
    return None, None


def _default_draft_claims(
    question: str,
    allowed_items: list[str],
    evidences: list[Evidence],
    version_map: dict[uuid.UUID, EntryVersion],
    attempt: int,
) -> list[Claim]:
    _ = attempt
    relevant = [ev for ev in evidences if _evidence_matches_query(question, ev)]
    if not relevant:
        return []

    # Scope multi-facet claim extraction to the best-matching entry so we never mix
    # time from entry X with location from unrelated entry Y (#74 §4.2).
    entry_scores: dict[uuid.UUID, float] = {}
    by_entry: dict[uuid.UUID, list[Evidence]] = {}
    for ev in relevant:
        by_entry.setdefault(ev.entry_id, []).append(ev)
    for eid, ev_list in by_entry.items():
        combined_text = " ".join(e.chunk_text for e in ev_list)
        entry_scores[eid] = _entry_relevance_score(
            question,
            ev_list[0].source_title,
            combined_text,
        )
    best_entry_id = max(entry_scores, key=lambda eid: (entry_scores[eid], -len(str(eid))))
    target_evidences = by_entry[best_entry_id]

    claims: list[Claim] = []
    for facet in allowed_items:
        value, matched_ev = _extract_facet_value_and_chunk(facet, target_evidences, version_map)
        if not value or matched_ev is None:
            continue
        entry_prefix = f"entry_{str(matched_ev.entry_id)[:8]}"
        if facet == "time":
            statement = f"时间为 {value}。"
        elif facet == "location":
            statement = f"当前地点为 {value}。"
        elif facet == "registration":
            statement = f"办理/报名方式：{value}。"
        else:
            statement = f"{matched_ev.source_title}：{value}"
        claims.append(
            Claim(
                fact_key=f"{entry_prefix}.{facet}",
                statement=statement,
                candidate_chunk_ids=(matched_ev.chunk_id,),
            )
        )
    return claims


def _facet_from_fact_key(fact_key: str) -> str:
    if "." in fact_key:
        return fact_key.rsplit(".", 1)[-1]
    return fact_key


def _chunk_supports_claim(
    claim: Claim,
    facet: str,
    ev: Evidence,
    version_map: dict[uuid.UUID, EntryVersion],
) -> tuple[bool, str | None]:
    """Verify server-side that ev.chunk_text genuinely supports claim (not just keyword overlap)."""
    if not ev.chunk_text.strip() or not ev.locator or not ev.locator.strip():
        return False, None

    ver = version_map.get(ev.version_id)
    public_fields = extract_public_structured_fields(ver.structured_fields) if ver else {}

    if facet in ("time", "location", "registration"):
        expected_val = public_fields.get(facet)
        if isinstance(expected_val, str) and expected_val.strip():
            anchor = expected_val.strip()
            if anchor in claim.statement and anchor in ev.chunk_text:
                return True, anchor
            return False, None

        # When structured field is absent, require an exact value substring extracted from chunk
        if facet == "time":
            m = _TIME_VALUE_RE.search(claim.statement)
            if m and m.group(0).strip() in ev.chunk_text:
                return True, m.group(0).strip()
            return False, None
        if facet == "location":
            m_loc = _LOCATION_VALUE_RE.search(claim.statement)
            if m_loc and m_loc.group(1).strip() in ev.chunk_text:
                return True, m_loc.group(1).strip()
            return False, None
        if facet == "registration":
            claim_tokens = _meaningful_tokens(claim.statement)
            chunk_tokens = _meaningful_tokens(ev.chunk_text)
            overlap = claim_tokens & chunk_tokens
            if len(overlap) >= 2 and any(kw in ev.chunk_text for kw in _REGISTRATION_KEYWORDS):
                return True, None
            return False, None

    # General facet verification: require high substantive overlap between statement and chunk
    claim_tokens = _meaningful_tokens(claim.statement) - _meaningful_tokens(ev.source_title)
    chunk_tokens = _meaningful_tokens(ev.chunk_text)
    if not claim_tokens:
        return False, None
    overlap_ratio = len(claim_tokens & chunk_tokens) / max(1, len(claim_tokens))
    return overlap_ratio >= 0.45, None


@dataclass(slots=True)
class _VerifiedDraft:
    confirmed_facts: list[ConfirmedFactItem]
    citations: list[CitationItem]
    confirmed_facets: set[str]
    gaps: list[str]
    cited_entry_ids: set[uuid.UUID]


def _verify_claims(
    claims: list[Claim],
    allowed_items: set[str],
    pending_keys: set[str],
    evidence_by_id: dict[uuid.UUID, Evidence],
    entry_views: dict[uuid.UUID, EntryView],
    version_map: dict[uuid.UUID, EntryVersion],
    forbidden_by_entry: dict[uuid.UUID, list[str]],
) -> _VerifiedDraft:
    confirmed_facts: list[ConfirmedFactItem] = []
    citations: list[CitationItem] = []
    confirmed_facets: set[str] = set()
    gaps: list[str] = []
    cited_entry_ids: set[uuid.UUID] = set()

    for claim in claims:
        facet = _facet_from_fact_key(claim.fact_key)
        if facet not in allowed_items or facet in pending_keys or facet in confirmed_facets:
            continue

        matched_ev: Evidence | None = None
        matched_anchor: str | None = None
        for cid in claim.candidate_chunk_ids:
            ev = evidence_by_id.get(cid)
            if ev is None:
                continue
            view = entry_views.get(ev.entry_id)
            if view is None or facet in view.pending_fields:
                continue
            forbidden = forbidden_by_entry.get(ev.entry_id, [])
            if any(_contains_forbidden_value(claim.statement, bad) for bad in forbidden):
                continue
            ok, anchor = _chunk_supports_claim(claim, facet, ev, version_map)
            if ok:
                matched_ev = ev
                matched_anchor = anchor
                break

        if matched_ev is None:
            if facet not in gaps:
                gaps.append(facet)
            continue

        excerpt = _extract_continuous_excerpt(matched_ev.chunk_text, matched_anchor, max_len=200)
        forbidden = forbidden_by_entry.get(matched_ev.entry_id, [])
        if not excerpt or any(_contains_forbidden_value(excerpt, bad) for bad in forbidden):
            if facet not in gaps:
                gaps.append(facet)
            continue

        view = entry_views[matched_ev.entry_id]
        source_status: Literal["published", "pending_change", "expired", "withdrawn"] = (
            "pending_change" if view.pending_fields else "published"
        )

        confirmed_facets.add(facet)
        cited_entry_ids.add(matched_ev.entry_id)
        confirmed_facts.append(
            ConfirmedFactItem(
                fact_key=claim.fact_key,
                statement=claim.statement,
                table_payload=matched_ev.table_payload,
            )
        )
        citations.append(
            CitationItem(
                fact_key=claim.fact_key,
                chunk_id=matched_ev.chunk_id,
                version_id=matched_ev.version_id,
                source_title=matched_ev.source_title,
                publisher_unit=matched_ev.publisher_unit,
                published_at=matched_ev.source_published_at,
                valid_until=matched_ev.valid_until,
                excerpt=excerpt,
                source_url=matched_ev.source_url,
                source_locator=matched_ev.locator or "正文",
                source_status=source_status,
            )
        )

    return _VerifiedDraft(
        confirmed_facts=confirmed_facts,
        citations=citations,
        confirmed_facets=confirmed_facets,
        gaps=gaps,
        cited_entry_ids=cited_entry_ids,
    )


def _persist_turn_if_needed(db: Session, turn: QaTurn) -> None:
    """Attach an in-memory QaTurn to db before committing on terminal or hooked paths."""
    state = sa_inspect(turn)
    if state.transient or state.detached or turn not in db:
        db.add(turn)


def _reserve_repair_once(db: Session, turn: QaTurn) -> bool:
    """Atomically increment QaTurn.repair_count from 0 to 1 (BR / #74 §4.3)."""
    if turn.repair_count != 0:
        return False
    state = sa_inspect(turn)
    if state.persistent:
        result = db.execute(
            update(QaTurn)
            .where(QaTurn.id == turn.id, QaTurn.repair_count == 0)
            .values(repair_count=1)
        )
        if isinstance(result, CursorResult) and result.rowcount == 1:
            turn.repair_count = 1
            return True
        return False
    turn.repair_count = 1
    return True


def _collect_forbidden_for_entries(
    db: Session,
    entry_ids: set[uuid.UUID],
    version_map: dict[uuid.UUID, EntryVersion],
    entry_views: dict[uuid.UUID, EntryView] | None = None,
) -> dict[uuid.UUID, list[str]]:
    forbidden_map: dict[uuid.UUID, list[str]] = {}
    candidate_ids: list[uuid.UUID] = []
    for entry_id in entry_ids:
        if entry_views is not None:
            cached_view = entry_views.get(entry_id)
            if cached_view is not None and not cached_view.pending_fields:
                forbidden_map[entry_id] = []
                continue
        candidate_ids.append(entry_id)

    if not candidate_ids:
        return forbidden_map

    entries = list(
        db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.id.in_(candidate_ids))).all()
    )
    entries_by_id = {entry.id: entry for entry in entries}
    pending_entries: list[KnowledgeEntry] = []
    missing_cur_ver_ids: set[uuid.UUID] = set()

    for entry_id in candidate_ids:
        entry = entries_by_id.get(entry_id)
        if entry is None or not entry.pending_fields:
            forbidden_map[entry_id] = []
            continue
        pending_entries.append(entry)
        if entry.current_version_id is not None and entry.current_version_id not in version_map:
            missing_cur_ver_ids.add(entry.current_version_id)

    if not pending_entries:
        return forbidden_map

    if missing_cur_ver_ids:
        for ver in db.scalars(
            select(EntryVersion).where(EntryVersion.id.in_(missing_cur_ver_ids))
        ).all():
            version_map[ver.id] = ver

    pending_entry_ids = [entry.id for entry in pending_entries]
    pending_versions_by_entry: dict[uuid.UUID, list[EntryVersion]] = {}
    for pver in db.scalars(
        select(EntryVersion).where(
            EntryVersion.entry_id.in_(pending_entry_ids),
            EntryVersion.review_status == "pending",
        )
    ).all():
        pending_versions_by_entry.setdefault(pver.entry_id, []).append(pver)

    for entry in pending_entries:
        pending_set = set(entry.pending_fields)
        bad_vals: list[str] = []
        if entry.current_version_id is not None:
            cur_ver = version_map.get(entry.current_version_id)
            if cur_ver is not None:
                for key in pending_set:
                    val = extract_public_structured_fields(cur_ver.structured_fields).get(key)
                    if isinstance(val, str) and val.strip():
                        bad_vals.append(val.strip())
        for pver in pending_versions_by_entry.get(entry.id, ()):
            for key in pending_set:
                val = extract_public_structured_fields(pver.structured_fields).get(key)
                if isinstance(val, str) and val.strip() and val.strip() not in bad_vals:
                    bad_vals.append(val.strip())
        forbidden_map[entry.id] = bad_vals
    return forbidden_map


def _pending_notice_text(field: str) -> str:
    if field == "location":
        return "公告有更新，地点待核实"
    if field == "time":
        return "公告有更新，时间待核实"
    return f"公告有更新，{field}待核实"


@dataclass(slots=True)
class _TurnExecutionSnapshot:
    result_type: ResultType
    confirmed_facts: list[ConfirmedFactItem]
    unconfirmed_items: list[str]
    pending_notices: list[PendingNoticeItem]
    expired_notices: list[str]
    citations: list[CitationItem]
    tool_traces: list[ToolTraceItem]
    summary_text: str | None
    help_entry_url: str | None
    repair_count: int
    llm_called_at: dt.datetime | None
    llm_responded_at: dt.datetime | None
    entry_state_snapshot: dict[uuid.UUID, tuple[uuid.UUID, frozenset[str]]]


_SENTENCE_ENDINGS: tuple[str, ...] = ("。", "！", "？", ".", "!", "?", "）", ")")
_REDUNDANT_YOURTJ_PREFIX = "【社区经验 · YourTJ】[学生社区参考 · YourTJ]"


def _format_fast_grounded_summary(
    confirmed_facts: list[ConfirmedFactItem],
    all_forbidden: Sequence[str] = (),
) -> str | None:
    """Deduplicate and format verified KB + tool facts into concise Chinese prose (<0.08ms)."""
    kb_parts: list[str] = []
    tool_parts: list[str] = []
    seen_keys: set[str] = set()

    for fact in confirmed_facts:
        raw_stmt = fact.statement.strip()
        if not raw_stmt:
            continue
        if any(_contains_forbidden_value(raw_stmt, bad) for bad in all_forbidden):
            continue

        normalized = " ".join(raw_stmt.split())
        if normalized.startswith(_REDUNDANT_YOURTJ_PREFIX):
            rest = normalized[len(_REDUNDANT_YOURTJ_PREFIX) :].lstrip()
            normalized = f"【社区经验 · YourTJ】{rest}"

        dedup_key = normalized.rstrip("。！？.!? ")
        if not dedup_key or dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        sentence = normalized if normalized.endswith(_SENTENCE_ENDINGS) else f"{normalized}。"
        if fact.fact_key.startswith("tool."):
            tool_parts.append(sentence)
        else:
            kb_parts.append(sentence)

    if not kb_parts and not tool_parts:
        return None

    blocks: list[str] = []
    if kb_parts:
        blocks.append("".join(kb_parts))
    if tool_parts:
        blocks.append("\n".join(tool_parts))

    candidate = "\n".join(blocks)
    if any(_contains_forbidden_value(candidate, bad) for bad in all_forbidden):
        return None
    return candidate


def _run_retrieval_and_verification(
    *,
    db: Session,
    turn: QaTurn,
    sanitized_question: str,
    rewritten_query: str,
    scope: ReadScope,
    read_service: KnowledgeReadService,
    tool_traces: list[ToolTraceItem],
    repair_count: int,
    defer_help_channel_error: bool = False,
) -> _TurnExecutionSnapshot:
    asked_items = _plan_asked_items(sanitized_question)
    hits = read_service.search(rewritten_query, scope, k=20)
    top_chunk_ids = [hit.chunk_id for hit in hits[:5]]
    evidences = read_service.read(top_chunk_ids, scope)

    matched_entries = read_service.find_matching_entries(rewritten_query, scope, limit=5)
    entry_views: dict[uuid.UUID, EntryView] = {}
    version_map: dict[uuid.UUID, EntryVersion] = {}

    for view, ver in matched_entries:
        entry_views[view.entry_id] = view
        version_map[ver.id] = ver

    missing_version_ids: set[uuid.UUID] = set()
    for ev in evidences:
        if ev.entry_id not in entry_views:
            cur_view = read_service.current(ev.entry_id, scope)
            if cur_view is not None:
                entry_views[ev.entry_id] = cur_view
        if ev.version_id not in version_map:
            missing_version_ids.add(ev.version_id)

    if missing_version_ids:
        for ver_obj in db.scalars(
            select(EntryVersion).where(EntryVersion.id.in_(missing_version_ids))
        ).all():
            version_map[ver_obj.id] = ver_obj

    # Identify pending fields ONLY for matched entries relevant to this query (#74 §2.2)
    pending_keys: set[str] = set()
    pending_notices: list[PendingNoticeItem] = []
    seen_pending_pairs: set[tuple[str, str]] = set()
    pending_entry_ids: set[uuid.UUID] = set()

    relevant_entry_ids: list[uuid.UUID] = [view.entry_id for view, _ in matched_entries]
    for ev in evidences:
        if _evidence_matches_query(rewritten_query, ev) and ev.entry_id not in relevant_entry_ids:
            relevant_entry_ids.append(ev.entry_id)

    for entry_id in relevant_entry_ids[:2]:
        pending_view = entry_views.get(entry_id)
        if pending_view is None or not pending_view.pending_fields:
            continue
        for field in sorted(pending_view.pending_fields):
            if field in asked_items:
                pending_keys.add(field)
                pending_entry_ids.add(entry_id)
                pair = (field, pending_view.source_url)
                if pair not in seen_pending_pairs:
                    seen_pending_pairs.add(pair)
                    pending_notices.append(
                        PendingNoticeItem(
                            field=field,
                            notice=_pending_notice_text(field),
                            source_url=pending_view.source_url,
                        )
                    )

    # Check archived expired entries for expired_notices (never enters confirmed_facts)
    expired_notices: list[str] = []
    for exp_entry, exp_ver in read_service.find_expired_entries(rewritten_query, scope, limit=2):
        exp_date = (
            exp_entry.valid_until.date().isoformat()
            if exp_entry.valid_until is not None
            else "已过期"
        )
        expired_notices.append(
            f"历史公告《{exp_ver.title}》已于 {exp_date} 过期，仅供参考，原链接："
            f"{exp_entry.source_url}"
        )

    allowed_list = [item for item in asked_items if item not in pending_keys]
    allowed_set = set(allowed_list)
    evidence_by_id = {ev.chunk_id: ev for ev in evidences}
    forbidden_by_entry = _collect_forbidden_for_entries(
        db, set(entry_views.keys()), version_map, entry_views=entry_views
    )

    drafter = _CLAIM_DRAFTER or _default_draft_claims
    confirmed_facts: list[ConfirmedFactItem] = []
    citations: list[CitationItem] = []
    confirmed_facets: set[str] = set()
    cited_entry_ids: set[uuid.UUID] = set()

    if evidences and allowed_list:
        initial_claims = drafter(rewritten_query, allowed_list, evidences, version_map, 0)
        verified = _verify_claims(
            initial_claims,
            allowed_set,
            pending_keys,
            evidence_by_id,
            entry_views,
            version_map,
            forbidden_by_entry,
        )
        confirmed_facts.extend(verified.confirmed_facts)
        citations.extend(verified.citations)
        confirmed_facets.update(verified.confirmed_facets)
        cited_entry_ids.update(verified.cited_entry_ids)

        if verified.gaps and repair_count == 0:
            if _reserve_repair_once(db, turn):
                repair_count = 1
                repaired_claims = drafter(
                    rewritten_query,
                    verified.gaps,
                    evidences,
                    version_map,
                    1,
                )
                repaired = _verify_claims(
                    repaired_claims,
                    set(verified.gaps),
                    pending_keys,
                    evidence_by_id,
                    entry_views,
                    version_map,
                    forbidden_by_entry,
                )
                confirmed_facts.extend(repaired.confirmed_facts)
                citations.extend(repaired.citations)
                confirmed_facets.update(repaired.confirmed_facets)
                cited_entry_ids.update(repaired.cited_entry_ids)

    # Surface live tongji-cli tool answers cleanly without polluting KB tables (ADR-004).
    # Skip 0-result empty summaries so they do not masquerade as confirmed facts (#39).
    _empty_tool_markers = ("未找到", "暂未检索到", "暂无匹配", "0 条", "0 项")
    live_tool_summaries: list[str] = []
    for trace in tool_traces:
        if (
            trace.status in ("ok", "partial")
            and trace.summary_text
            and not any(marker in trace.summary_text for marker in _empty_tool_markers)
        ):
            prefix = (
                "【社区经验 · YourTJ】"
                if trace.source_kind == "community_yourtj"
                else "【校方实时查询】"
            )
            statement = f"{prefix}{trace.summary_text}"
            confirmed_facts.append(
                ConfirmedFactItem(
                    fact_key=f"tool.{trace.tool_name}",
                    statement=statement,
                    table_payload=None,
                )
            )
            live_tool_summaries.append(statement)

    if live_tool_summaries:
        for item in allowed_list:
            if item not in confirmed_facets:
                confirmed_facets.add(item)

    result_type = classify_turn_result(asked_items, confirmed_facets, pending_keys)
    unconfirmed_items = [
        item for item in asked_items if item not in confirmed_facets and item not in pending_keys
    ]

    help_entry_url: str | None = None
    if result_type == "refused":
        help_entry_url = read_service.lookup_help_channel(scope)
        if not help_entry_url and not defer_help_channel_error:
            turn.verification_status = "failed"
            turn.completed_at = utcnow()
            _persist_turn_if_needed(db, turn)
            db.commit()
            raise AppError(
                503,
                "HELP_CHANNEL_UNAVAILABLE",
                "当前知识库未配置有效的官方求助渠道，无法完成拒答引导",
            )

    llm_called_at: dt.datetime | None = None
    llm_responded_at: dt.datetime | None = None
    summary_text: str | None = None

    if confirmed_facts:
        all_forbidden = [val for vals in forbidden_by_entry.values() for val in vals]
        total_fact_chars = sum(len(fact.statement) for fact in confirmed_facts)
        if can_fast_synthesize_verified_facts(
            len(confirmed_facts),
            bool(live_tool_summaries),
            total_fact_chars,
        ):
            summary_text = _format_fast_grounded_summary(confirmed_facts, all_forbidden)
        else:
            kb_snippets = [c.excerpt for c in citations]
            llm_called_at = utcnow()
            if (
                os.environ.get("LLM_ALWAYS_REMOTE", "").strip() == "1"
                and is_using_default_httpx_post()
            ):
                streamed_chunks = list(
                    stream_grounded_response(
                        sanitized_question,
                        kb_snippets,
                        live_tool_summaries,
                    )
                )
                synthesized = "".join(streamed_chunks).strip() or None
            else:
                synthesized = synthesize_grounded_response(
                    sanitized_question,
                    kb_snippets,
                    live_tool_summaries,
                )
            llm_responded_at = utcnow()

            if synthesized and not any(
                _contains_forbidden_value(synthesized, bad) for bad in all_forbidden
            ):
                summary_text = synthesized
            else:
                summary_text = _format_fast_grounded_summary(confirmed_facts, all_forbidden)

    tracked_entry_ids = cited_entry_ids | pending_entry_ids
    entry_state_snapshot: dict[uuid.UUID, tuple[uuid.UUID, frozenset[str]]] = {}
    for eid in sorted(tracked_entry_ids, key=str):
        tracked_view = entry_views.get(eid)
        if tracked_view is not None:
            entry_state_snapshot[eid] = (
                tracked_view.current_version_id,
                tracked_view.pending_fields,
            )

    return _TurnExecutionSnapshot(
        result_type=result_type,
        confirmed_facts=confirmed_facts,
        unconfirmed_items=unconfirmed_items,
        pending_notices=pending_notices,
        expired_notices=expired_notices,
        citations=citations,
        tool_traces=tool_traces,
        summary_text=summary_text,
        help_entry_url=help_entry_url,
        repair_count=repair_count,
        llm_called_at=llm_called_at,
        llm_responded_at=llm_responded_at,
        entry_state_snapshot=entry_state_snapshot,
    )


def _check_entries_unchanged(
    read_service: KnowledgeReadService,
    scope: ReadScope,
    snapshot: dict[uuid.UUID, tuple[uuid.UUID, frozenset[str]]],
) -> bool:
    for entry_id, (expected_version_id, expected_pending) in snapshot.items():
        latest = read_service.current(entry_id, scope)
        if latest is None:
            return False
        if (
            latest.current_version_id != expected_version_id
            or latest.pending_fields != expected_pending
        ):
            return False
    return True


def _format_sse_event(event: str, payload: dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {data}\n\n"


def _split_delta_chunks(text: str, chunk_size: int = 32) -> list[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    return [cleaned[i : i + chunk_size] for i in range(0, len(cleaned), chunk_size)]


def _should_run_campus_tools_upfront(sanitized_question: str) -> bool:
    if _CAMPUS_TOOL_RUNNER is None:
        return False
    is_live_campus_runner = getattr(_CAMPUS_TOOL_RUNNER, "__module__", "") == "app.main"
    if not is_live_campus_runner:
        return True
    lowered = sanitized_question.lower()
    return any(kw in lowered for kw in _PERSONAL_OR_LIVE_ONLY_KEYWORDS)


def _run_campus_tool_runner(sanitized_question: str) -> list[ToolTraceItem]:
    if _CAMPUS_TOOL_RUNNER is None:
        return []
    tool_traces: list[ToolTraceItem] = []
    try:
        raw_traces = _CAMPUS_TOOL_RUNNER(sanitized_question, True)
        for raw in raw_traces or []:
            normalized = _normalize_tool_trace(raw)
            if normalized is not None:
                tool_traces.append(normalized)
    except Exception:
        return []
    return tool_traces


@dataclass(slots=True)
class _PreparedTurn:
    started_at: dt.datetime
    sanitized: SanitizedQuestion
    scope: ReadScope
    read_service: KnowledgeReadService
    rewritten_query: str
    turn: QaTurn


def _prepare_turn(
    *,
    db: Session,
    actor: AuthenticatedActor,
    conv_id: uuid.UUID,
    conv_scene_filter: str | None,
    payload: TurnCreateRequest,
    gateway: ModelGateway,
) -> _PreparedTurn:
    started_at = utcnow()
    sanitized = sanitize_question(payload.question)
    scope = _build_read_scope(actor, conv_scene_filter)
    read_service = KnowledgeReadService(db, model_gateway=gateway)

    latest_turns = list(
        db.scalars(
            select(QaTurn)
            .where(QaTurn.conversation_id == conv_id)
            .order_by(QaTurn.turn_index.desc())
            .limit(6)
        ).all()
    )
    max_index = latest_turns[0].turn_index if latest_turns else 0
    recent_turns = list(
        reversed([row for row in latest_turns if row.verification_status == "completed"][:5])
    )
    rewritten_query = _rewrite_query_with_history(sanitized.sanitized_text, recent_turns, db=db)

    turn = QaTurn(
        id=uuid.uuid4(),
        conversation_id=conv_id,
        turn_index=max_index + 1,
        sanitized_question=sanitized.sanitized_text,
        rewritten_query=rewritten_query,
        verification_status="processing",
        repair_count=0,
        received_at=started_at,
    )

    if _hits_moderation_rule(sanitized.sanitized_text):
        turn.verification_status = "pending_moderation"
        turn.completed_at = utcnow()
        _persist_turn_if_needed(db, turn)
        db.flush()
        db.add(
            ModerationTicket(
                turn_id=turn.id,
                block_reason="sensitive_input_rule",
                restricted_content=sanitized.sanitized_text,
                status="pending",
            )
        )
        db.commit()
        raise AppError(
            403,
            "MODERATION_INTERCEPTED",
            "该问题触发内容安全复核规则，已转入管理员复核队列",
        )

    return _PreparedTurn(
        started_at=started_at,
        sanitized=sanitized,
        scope=scope,
        read_service=read_service,
        rewritten_query=rewritten_query,
        turn=turn,
    )


def _retrieve_with_kb_first_and_tools(
    *,
    db: Session,
    prepared: _PreparedTurn,
    payload: TurnCreateRequest,
) -> tuple[_TurnExecutionSnapshot, list[ToolTraceItem]]:
    # Plan tongji-cli intents strictly from current sanitized_question so carried KB titles
    # never false-trigger unrelated CLI subprocesses on follow-up turns (#39).
    tool_traces: list[ToolTraceItem] = []
    use_tools = payload.use_tongji_cli and _CAMPUS_TOOL_RUNNER is not None
    run_tools_upfront = use_tools and _should_run_campus_tools_upfront(
        prepared.sanitized.sanitized_text
    )
    can_fallback_tools = use_tools and not run_tools_upfront

    if run_tools_upfront:
        tool_traces = _run_campus_tool_runner(prepared.sanitized.sanitized_text)

    exec_result = _run_retrieval_and_verification(
        db=db,
        turn=prepared.turn,
        sanitized_question=prepared.sanitized.sanitized_text,
        rewritten_query=prepared.rewritten_query,
        scope=prepared.scope,
        read_service=prepared.read_service,
        tool_traces=tool_traces,
        repair_count=0,
        defer_help_channel_error=can_fallback_tools,
    )

    if can_fallback_tools and (
        exec_result.result_type == "refused" or bool(exec_result.unconfirmed_items)
    ):
        fallback_traces = _run_campus_tool_runner(prepared.sanitized.sanitized_text)
        if fallback_traces:
            tool_traces = fallback_traces
            exec_result = _run_retrieval_and_verification(
                db=db,
                turn=prepared.turn,
                sanitized_question=prepared.sanitized.sanitized_text,
                rewritten_query=prepared.rewritten_query,
                scope=prepared.scope,
                read_service=prepared.read_service,
                tool_traces=tool_traces,
                repair_count=exec_result.repair_count,
                defer_help_channel_error=False,
            )
        elif exec_result.result_type == "refused" and not exec_result.help_entry_url:
            prepared.turn.verification_status = "failed"
            prepared.turn.completed_at = utcnow()
            _persist_turn_if_needed(db, prepared.turn)
            db.commit()
            raise AppError(
                503,
                "HELP_CHANNEL_UNAVAILABLE",
                "当前知识库未配置有效的官方求助渠道，无法完成拒答引导",
            )

    return exec_result, tool_traces


def _finalize_and_commit_turn(
    *,
    db: Session,
    conv_id: uuid.UUID,
    prepared: _PreparedTurn,
    exec_result: _TurnExecutionSnapshot,
    tool_traces: list[ToolTraceItem],
) -> TurnAnswerResponse:
    turn = prepared.turn
    current_repair_count = exec_result.repair_count

    if _PRE_COMMIT_HOOK is not None:
        _persist_turn_if_needed(db, turn)
        db.flush()
        _PRE_COMMIT_HOOK(db)

    # Pre-commit re-check: verify conversation not deleted & entry states unchanged (#74 §4.4)
    fresh_conv = db.get(QaConversation, conv_id)
    if fresh_conv is None or fresh_conv.deleted_at is not None:
        turn.verification_status = "cancelled"
        turn.completed_at = utcnow()
        _persist_turn_if_needed(db, turn)
        db.commit()
        raise AppError(404, "SESSION_CANCELLED", "当前会话已被删除，本轮问答已取消")

    if not _check_entries_unchanged(
        prepared.read_service, prepared.scope, exec_result.entry_state_snapshot
    ):
        exec_result = _run_retrieval_and_verification(
            db=db,
            turn=turn,
            sanitized_question=prepared.sanitized.sanitized_text,
            rewritten_query=prepared.rewritten_query,
            scope=prepared.scope,
            read_service=prepared.read_service,
            tool_traces=tool_traces,
            repair_count=current_repair_count,
        )
        current_repair_count = exec_result.repair_count
        if not _check_entries_unchanged(
            prepared.read_service, prepared.scope, exec_result.entry_state_snapshot
        ):
            turn.verification_status = "failed"
            turn.completed_at = utcnow()
            _persist_turn_if_needed(db, turn)
            db.commit()
            raise AppError(
                409,
                "VERSION_SWITCH_CONFLICT",
                "相关知识条目版本连续变更，请重新发起提问",
            )

    if exec_result.summary_text and _hits_moderation_rule(exec_result.summary_text):
        turn.verification_status = "pending_moderation"
        turn.completed_at = utcnow()
        _persist_turn_if_needed(db, turn)
        db.flush()
        db.add(
            ModerationTicket(
                turn_id=turn.id,
                block_reason="sensitive_output_rule",
                restricted_content=exec_result.summary_text,
                status="pending",
            )
        )
        db.commit()
        raise AppError(
            403,
            "MODERATION_INTERCEPTED",
            "生成结果触发内容安全复核规则，已转入管理员复核队列",
        )

    completed_at = utcnow()
    turn.verification_status = "completed"
    turn.repair_count = exec_result.repair_count
    turn.llm_called_at = exec_result.llm_called_at
    turn.llm_responded_at = exec_result.llm_responded_at
    turn.completed_at = completed_at

    answer_id = uuid.uuid4()
    confirmed_facts_payload = [f.model_dump() for f in exec_result.confirmed_facts]
    pending_notices_payload = [p.model_dump() for p in exec_result.pending_notices]

    # Single atomic commit in parent -> child FK order (zero intermediate flush on fast path)
    if sa_inspect(turn).transient:
        db.execute(
            insert(QaTurn).values(
                id=turn.id,
                conversation_id=turn.conversation_id,
                turn_index=turn.turn_index,
                sanitized_question=turn.sanitized_question,
                rewritten_query=turn.rewritten_query,
                verification_status=turn.verification_status,
                repair_count=turn.repair_count,
                received_at=turn.received_at,
                llm_called_at=turn.llm_called_at,
                llm_responded_at=turn.llm_responded_at,
                completed_at=turn.completed_at,
            )
        )
    else:
        _persist_turn_if_needed(db, turn)
        db.flush()

    db.execute(
        insert(QaAnswer).values(
            id=answer_id,
            turn_id=turn.id,
            result_type=exec_result.result_type,
            confirmed_facts=confirmed_facts_payload,
            unconfirmed_items=exec_result.unconfirmed_items,
            pending_notices=pending_notices_payload,
            help_entry_url=exec_result.help_entry_url,
        )
    )
    if exec_result.citations:
        db.execute(
            insert(AnswerCitation),
            [
                {
                    "id": uuid.uuid4(),
                    "answer_id": answer_id,
                    "chunk_id": citation.chunk_id,
                    "fact_key": citation.fact_key,
                    "excerpt": citation.excerpt[:200],
                    "source_locator": citation.source_locator[:128],
                }
                for citation in exec_result.citations
            ],
        )

    db.commit()

    end_to_end_ms = max(0, int((completed_at - prepared.started_at).total_seconds() * 1000))
    llm_wait_ms = (
        max(
            0,
            int((exec_result.llm_responded_at - exec_result.llm_called_at).total_seconds() * 1000),
        )
        if exec_result.llm_called_at and exec_result.llm_responded_at
        else 0
    )
    app_processing_ms = max(0, end_to_end_ms - llm_wait_ms)

    return TurnAnswerResponse(
        turn_id=turn.id,
        answer_id=answer_id,
        result_type=exec_result.result_type,
        confirmed_facts=exec_result.confirmed_facts,
        unconfirmed_items=exec_result.unconfirmed_items,
        pending_notices=exec_result.pending_notices,
        expired_notices=exec_result.expired_notices,
        citations=exec_result.citations,
        tool_traces=exec_result.tool_traces,
        summary_text=exec_result.summary_text,
        help_entry_url=exec_result.help_entry_url,
        pii_sanitized_warning=prepared.sanitized.pii_sanitized_warning,
        repair_count=exec_result.repair_count,
        timing_ms=TimingMs(
            app_processing_ms=app_processing_ms,
            llm_wait_ms=llm_wait_ms,
            end_to_end_ms=end_to_end_ms,
        ),
    )


def _execute_turn(
    *,
    db: Session,
    actor: AuthenticatedActor,
    conv: QaConversation,
    payload: TurnCreateRequest,
    gateway: ModelGateway,
) -> TurnAnswerResponse:
    prepared = _prepare_turn(
        db=db,
        actor=actor,
        conv_id=conv.id,
        conv_scene_filter=conv.scene_filter,
        payload=payload,
        gateway=gateway,
    )
    exec_result, tool_traces = _retrieve_with_kb_first_and_tools(
        db=db,
        prepared=prepared,
        payload=payload,
    )
    return _finalize_and_commit_turn(
        db=db,
        conv_id=conv.id,
        prepared=prepared,
        exec_result=exec_result,
        tool_traces=tool_traces,
    )


@router.post("/api/v1/conversations/{conversation_id}/turns", response_model=None)
def create_conversation_turn(
    conversation_id: uuid.UUID,
    payload: TurnCreateRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
    gateway: ModelGateway = Depends(get_model_gateway),
) -> JSONResponse | StreamingResponse:
    if not actor.roles.intersection(_ASK_ROLES):
        raise AppError(403, "FORBIDDEN", "当前角色无提问权限")

    conv = _load_owned_conversation(db, conversation_id, actor.user_id)
    wants_sse = payload.stream and "text/event-stream" in request.headers.get("accept", "").lower()

    if not wants_sse:
        result = _execute_turn(
            db=db,
            actor=actor,
            conv=conv,
            payload=payload,
            gateway=gateway,
        )
        return JSONResponse(status_code=200, content=result.model_dump(mode="json"))

    request_id = get_request_id(request)
    conv_id = conv.id
    conv_scene_filter = conv.scene_filter

    def _live_sse_stream() -> Iterator[str]:
        turn_id_str: str | None = None
        turn_started_emitted = False
        try:
            prepared = _prepare_turn(
                db=db,
                actor=actor,
                conv_id=conv_id,
                conv_scene_filter=conv_scene_filter,
                payload=payload,
                gateway=gateway,
            )
            turn_id_str = str(prepared.turn.id)

            has_help_channel = prepared.read_service.lookup_help_channel(prepared.scope) is not None
            if has_help_channel:
                yield _format_sse_event(
                    "turn.started",
                    {
                        "turn_id": turn_id_str,
                        "pii_sanitized_warning": prepared.sanitized.pii_sanitized_warning,
                    },
                )
                turn_started_emitted = True

            exec_result, tool_traces = _retrieve_with_kb_first_and_tools(
                db=db,
                prepared=prepared,
                payload=payload,
            )
            if not turn_started_emitted:
                yield _format_sse_event(
                    "turn.started",
                    {
                        "turn_id": turn_id_str,
                        "pii_sanitized_warning": prepared.sanitized.pii_sanitized_warning,
                    },
                )
                turn_started_emitted = True

            for trace in exec_result.tool_traces:
                yield _format_sse_event("tool.executed", trace.model_dump(mode="json"))
            yield _format_sse_event(
                "evidence.retrieved",
                {
                    "citation_count": len(exec_result.citations),
                    "evidence_count": len(exec_result.citations),
                    "has_pending_change": bool(exec_result.pending_notices),
                },
            )

            result = _finalize_and_commit_turn(
                db=db,
                conv_id=conv_id,
                prepared=prepared,
                exec_result=exec_result,
                tool_traces=tool_traces,
            )
        except AppError as exc:
            yield _format_sse_event(
                "turn.error",
                {
                    "turn_id": turn_id_str if turn_started_emitted else None,
                    "code": exc.code,
                    "message": exc.message,
                    "request_id": request_id,
                },
            )
            return

        # Emit answer.delta strictly AFTER verification & DB commit (#74 §7.1)
        if result.confirmed_facts:
            delta_source = result.summary_text or " ".join(
                f.statement for f in result.confirmed_facts
            )
            for piece in _split_delta_chunks(delta_source):
                yield _format_sse_event("answer.delta", {"text": piece})
        yield _format_sse_event("turn.completed", result.model_dump(mode="json"))

    return StreamingResponse(
        _live_sse_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/api/v1/conversations/{conversation_id}/turns",
    response_model=list[TurnHistoryItem],
)
def list_conversation_turns(
    conversation_id: uuid.UUID,
    actor: AuthenticatedActor = Depends(require_authenticated_actor),
    db: Session = Depends(get_db),
) -> list[TurnHistoryItem]:
    """Return owned conversation history with live citation source_status (UC-10 / #74 §5.1 ⑥)."""
    conv = _load_owned_conversation(db, conversation_id, actor.user_id)
    turns = list(
        db.scalars(
            select(QaTurn)
            .where(QaTurn.conversation_id == conv.id)
            .order_by(QaTurn.turn_index.asc())
        ).all()
    )

    completed_turn_ids = [turn.id for turn in turns if turn.verification_status == "completed"]
    answers_by_turn: dict[uuid.UUID, QaAnswer] = {}
    citations_by_answer: dict[uuid.UUID, list[CitationItem]] = {}

    if completed_turn_ids:
        answers_by_turn = {
            ans.turn_id: ans
            for ans in db.scalars(
                select(QaAnswer).where(QaAnswer.turn_id.in_(completed_turn_ids))
            ).all()
        }
        answer_ids = [ans.id for ans in answers_by_turn.values()]
        if answer_ids:
            citation_rows = db.execute(
                select(AnswerCitation, DocumentChunk, EntryVersion, KnowledgeEntry)
                .join(DocumentChunk, DocumentChunk.id == AnswerCitation.chunk_id)
                .join(EntryVersion, EntryVersion.id == DocumentChunk.version_id)
                .join(KnowledgeEntry, KnowledgeEntry.id == EntryVersion.entry_id)
                .where(AnswerCitation.answer_id.in_(answer_ids))
            ).all()
            for crow, chunk, version, entry in citation_rows:
                citations_by_answer.setdefault(crow.answer_id, []).append(
                    CitationItem(
                        fact_key=crow.fact_key,
                        chunk_id=chunk.id,
                        version_id=version.id,
                        source_title=version.title,
                        publisher_unit=version.publisher_unit,
                        published_at=version.source_published_at,
                        valid_until=entry.valid_until,
                        excerpt=crow.excerpt,
                        source_url=entry.source_url,
                        source_locator=crow.source_locator,
                        source_status=KnowledgeReadService.resolve_source_status(entry),
                    )
                )

    history: list[TurnHistoryItem] = []
    for turn in turns:
        answer_resp: TurnAnswerResponse | None = None
        if turn.verification_status == "completed":
            answer = answers_by_turn.get(turn.id)
            if answer is not None:
                citations = citations_by_answer.get(answer.id, [])

                end_ms = (
                    max(
                        0,
                        int(
                            (_as_utc(turn.completed_at) - _as_utc(turn.received_at)).total_seconds()
                            * 1000
                        ),
                    )
                    if turn.completed_at is not None
                    else 0
                )
                llm_ms = (
                    max(
                        0,
                        int(
                            (
                                _as_utc(turn.llm_responded_at) - _as_utc(turn.llm_called_at)
                            ).total_seconds()
                            * 1000
                        ),
                    )
                    if turn.llm_called_at is not None and turn.llm_responded_at is not None
                    else 0
                )
                result_type_val: ResultType = (
                    answer.result_type  # type: ignore[assignment]
                    if answer.result_type
                    in (
                        "complete",
                        "partial_missing",
                        "partial_pending_change",
                        "pending_only",
                        "refused",
                    )
                    else "refused"
                )
                answer_resp = TurnAnswerResponse(
                    turn_id=turn.id,
                    answer_id=answer.id,
                    result_type=result_type_val,
                    confirmed_facts=[
                        ConfirmedFactItem.model_validate(item)
                        for item in (answer.confirmed_facts or [])
                    ],
                    unconfirmed_items=list(answer.unconfirmed_items or []),
                    pending_notices=[
                        PendingNoticeItem.model_validate(item)
                        for item in (answer.pending_notices or [])
                    ],
                    citations=citations,
                    help_entry_url=answer.help_entry_url,
                    pii_sanitized_warning="[REDACTED_" in turn.sanitized_question,
                    repair_count=turn.repair_count,
                    timing_ms=TimingMs(
                        app_processing_ms=max(0, end_ms - llm_ms),
                        llm_wait_ms=llm_ms,
                        end_to_end_ms=end_ms,
                    ),
                )

        history.append(
            TurnHistoryItem(
                turn_id=turn.id,
                turn_index=turn.turn_index,
                sanitized_question=turn.sanitized_question,
                verification_status=turn.verification_status,
                repair_count=turn.repair_count,
                received_at=turn.received_at,
                completed_at=turn.completed_at,
                answer=answer_resp,
            )
        )
    return history
