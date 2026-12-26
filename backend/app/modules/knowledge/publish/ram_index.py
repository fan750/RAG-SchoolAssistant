"""Thread-safe in-memory hybrid search index with automatic ORM & SQLite cache coherence."""

from __future__ import annotations

import datetime as dt
import math
import re
import threading
import uuid
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import Connection, Engine, event, select
from sqlalchemy.orm import ORMExecuteState, Session, UOWTransaction
from sqlalchemy.sql.elements import TextClause

from app.external_gateways.interfaces import ModelGateway
from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.ingest.service import extract_public_structured_fields
from app.modules.knowledge.publish.chunker import tokenize_for_search
from app.modules.knowledge.publish.domain import EntryView, Evidence, ReadScope, SearchHit
from app.persistence.models import (
    DocumentChunk,
    EntryVersion,
    KnowledgeEntry,
    PosterExtraction,
    SourceSnapshot,
    utcnow,
)

RRF_K0 = 60
_BOILERPLATE_WEIGHT = 0.15
_LEXICAL_ANCHOR_MIN_SCORE = 4.0

_CLAUSE_SPLIT_RE = re.compile(r"[。！？；;\n，,]+")
_LOCATION_PREPOSITION_RE = re.compile(r"(?:举行地点|活动地点|讲座地点|地点|地址|场地|位于|在)")
_LOCATION_HINT_WORDS: tuple[str, ...] = (
    "地点",
    "地址",
    "场地",
    "位于",
    "教室",
    "报告厅",
    "会议室",
    "大楼",
    "礼堂",
    "校区",
)
_DOMAIN_BOILERPLATE_TOKENS: frozenset[str] = frozenset(
    {
        "同济",
        "济大",
        "大学",
        "同济大学",
        "校区",
        "请问",
        "通知",
        "公告",
        "关于",
        "同",
        "济",
        "大",
        "校",
        "区",
        "通",
        "知",
        "公",
        "告",
        "关",
        "于",
    }
)
_DOMAIN_BOILERPLATE_CHARS: frozenset[str] = frozenset("同济大学校区请问通知公告关于")
_FACET_EXPANSION_TOKENS: frozenset[str] = frozenset({"时间", "地点", "报名", "办理"})
_QUERY_STOPWORDS: frozenset[str] = frozenset(
    {
        "的",
        "了",
        "吗",
        "呢",
        "啊",
        "吧",
        "是",
        "在",
        "有",
        "和",
        "与",
        "请",
        "问",
        "请问",
        "一下",
        "什么",
        "怎么",
        "哪里",
        "在哪",
        "哪",
        "几点",
        "什么时候",
        "还是",
        "这",
        "那",
        "我",
        "想",
        "查",
        "看",
    }
)

_TRACKED_MODELS: tuple[type[Any], ...] = (
    KnowledgeEntry,
    EntryVersion,
    DocumentChunk,
    PosterExtraction,
    SourceSnapshot,
)
_TRACKED_TABLE_NAMES: frozenset[str] = frozenset(
    {
        KnowledgeEntry.__tablename__,
        EntryVersion.__tablename__,
        DocumentChunk.__tablename__,
        PosterExtraction.__tablename__,
        SourceSnapshot.__tablename__,
    }
)
_WRITE_SQL_RE = re.compile(
    r"\b(?:insert|update|delete|truncate|replace|drop|alter)\b",
    re.IGNORECASE,
)

_SESSION_TOUCHED_KEY = "_ram_hybrid_index_touched"
_CONN_DATA_VERSION_KEY = "_ram_hybrid_index_sqlite_dv"

_EPOCH_LOCK = threading.Lock()
_LOCAL_MUTATION_EPOCH = 0

_QUERY_CACHE_MAX_ENTRIES = 512
_TokenWeightSpec = tuple[str, float, float, bool, bool]


@dataclass(frozen=True, slots=True)
class _CachedQueryTokens:
    raw_meaningful: frozenset[str]
    meaningful: frozenset[str]
    expanded: frozenset[str]
    has_specific: bool
    raw_anchor_tokens: tuple[str, ...]
    expanded_anchor_tokens: tuple[str, ...]
    raw_token_specs: tuple[_TokenWeightSpec, ...]
    expanded_token_specs: tuple[_TokenWeightSpec, ...]


_QUERY_TOKEN_CACHE_LOCK = threading.Lock()
_QUERY_TOKEN_CACHE: OrderedDict[str, _CachedQueryTokens] = OrderedDict()

_MOCK_QUERY_UNIT_VEC_CACHE_LOCK = threading.Lock()
_MOCK_QUERY_UNIT_VEC_CACHE: OrderedDict[tuple[str, int], NDArray[np.float64]] = OrderedDict()


def clear_ram_query_caches() -> None:
    """Clear LRU caches for pre-tokenized query features and MockModelGateway unit vectors."""
    with _QUERY_TOKEN_CACHE_LOCK:
        _QUERY_TOKEN_CACHE.clear()
    with _MOCK_QUERY_UNIT_VEC_CACHE_LOCK:
        _MOCK_QUERY_UNIT_VEC_CACHE.clear()


def _get_local_mutation_epoch() -> int:
    with _EPOCH_LOCK:
        return _LOCAL_MUTATION_EPOCH


def _bump_local_mutation_epoch() -> int:
    global _LOCAL_MUTATION_EPOCH
    with _EPOCH_LOCK:
        _LOCAL_MUTATION_EPOCH += 1
        return _LOCAL_MUTATION_EPOCH


def _as_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value.astimezone(dt.UTC)


def _contains_forbidden_value(text: str, value: str) -> bool:
    cleaned = value.strip()
    if not cleaned:
        return False
    if cleaned.isascii() and len(cleaned) <= 2:
        pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(cleaned)}(?![A-Za-z0-9])")
        return pattern.search(text) is not None
    return cleaned in text


def _strip_pending_fields_from_text(
    text: str,
    pending_fields: frozenset[str],
    forbidden_values: list[str] | tuple[str, ...],
    confirmed_non_pending_values: list[str] | tuple[str, ...],
) -> str:
    """Strip clauses leaking pending fields (e.g. old location A or unreviewed B) per BR-09."""
    if not pending_fields:
        return text

    location_pending = "location" in pending_fields
    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c.strip()]
    kept: list[str] = []

    for clause in clauses:
        hits_forbidden = any(_contains_forbidden_value(clause, val) for val in forbidden_values)
        hits_location_word = location_pending and any(w in clause for w in _LOCATION_HINT_WORDS)

        if not hits_forbidden and not hits_location_word:
            kept.append(clause)
            continue

        # Attempt safe continuous prefix extraction when a single clause holds both confirmed time
        # and a pending location (e.g. "讲座将于周五 14:00 在 A 举行").
        if location_pending and confirmed_non_pending_values:
            match = _LOCATION_PREPOSITION_RE.search(clause)
            if match is not None and match.start() > 0:
                prefix = clause[: match.start()].strip()
                prefix_clean = (
                    bool(prefix)
                    and not any(_contains_forbidden_value(prefix, val) for val in forbidden_values)
                    and not any(w in prefix for w in _LOCATION_HINT_WORDS)
                )
                if prefix_clean and any(val in prefix for val in confirmed_non_pending_values):
                    kept.append(prefix)

    return "；".join(kept).strip()


def _sanitize_table_payload(
    table_payload: dict[str, Any] | None,
    pending_fields: frozenset[str],
    forbidden_values: list[str] | tuple[str, ...],
) -> dict[str, Any] | None:
    if table_payload is None or not pending_fields:
        return table_payload
    headers = table_payload.get("headers")
    rows = table_payload.get("rows")
    if not isinstance(headers, list) or not isinstance(rows, list):
        return table_payload

    location_pending = "location" in pending_fields
    kept_indices: list[int] = []
    for idx, header in enumerate(headers):
        h_text = str(header)
        if location_pending and any(w in h_text for w in ("地点", "地址", "场地", "教室", "校区")):
            continue
        if any(_contains_forbidden_value(h_text, val) for val in forbidden_values):
            continue
        kept_indices.append(idx)

    if not kept_indices:
        return None

    clean_headers = [str(headers[idx]) for idx in kept_indices]
    clean_rows: list[list[str]] = []
    for row in rows:
        if not isinstance(row, list):
            continue
        cells = [str(row[idx]) if idx < len(row) else "" for idx in kept_indices]
        if any(_contains_forbidden_value(cell, val) for cell in cells for val in forbidden_values):
            continue
        clean_rows.append(cells)

    return {"headers": clean_headers, "rows": clean_rows}


def _clone_table_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if payload is None:
        return None
    headers = payload.get("headers")
    rows = payload.get("rows")
    if isinstance(headers, list) and isinstance(rows, list):
        return {
            "headers": list(headers),
            "rows": [list(row) if isinstance(row, list) else row for row in rows],
        }
    return dict(payload)


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = math.sumprod(left, right)
    norm_l = math.sqrt(math.sumprod(left, left))
    norm_r = math.sqrt(math.sumprod(right, right))
    if norm_l <= 0.0 or norm_r <= 0.0:
        return 0.0
    return dot / (norm_l * norm_r)


def _raw_meaningful_tokens(text: str) -> set[str]:
    return {t for t in tokenize_for_search(text) if t not in _QUERY_STOPWORDS}


def _is_boilerplate_token(tok: str) -> bool:
    if tok in _DOMAIN_BOILERPLATE_TOKENS:
        return True
    # Catch cross-boundary 2-char bigrams formed purely by adjacent boilerplate words
    # (e.g. "学公" inside "同济大学公告").
    return len(tok) == 2 and all(ch in _DOMAIN_BOILERPLATE_CHARS for ch in tok)


def _has_specific_query_tokens(query_tokens: set[str] | frozenset[str]) -> bool:
    return any(
        len(tok) >= 2 and not _is_boilerplate_token(tok) and tok not in _FACET_EXPANSION_TOKENS
        for tok in query_tokens
    )


def _meaningful_tokens(text: str) -> set[str]:
    raw = _raw_meaningful_tokens(text)
    if _has_specific_query_tokens(raw):
        return {t for t in raw if not _is_boilerplate_token(t)}
    return raw


def _expand_query_tokens(query: str) -> set[str]:
    tokens = _raw_meaningful_tokens(query)
    if any(kw in query for kw in ("几点", "什么时候", "何时", "时间")):
        tokens.update({"时间"})
    if any(kw in query for kw in ("在哪", "哪里", "地点", "哪栋", "还是在")):
        tokens.update({"地点"})
    if any(kw in query for kw in ("报名", "办理", "预约", "补办")):
        tokens.update({"报名", "办理"})
    return tokens


def _compute_idf_map(doc_token_sets: list[set[str]]) -> dict[str, float]:
    total_docs = len(doc_token_sets)
    if total_docs < 2:
        return {}
    df: dict[str, int] = {}
    for tokens in doc_token_sets:
        for tok in tokens:
            df[tok] = df.get(tok, 0) + 1
    return {tok: math.log((total_docs + 1.0) / (count + 1.0)) + 0.5 for tok, count in df.items()}


def _score_keyword_components(
    query_tokens: set[str] | frozenset[str],
    target_text: str,
    title: str = "",
    *,
    idf_map: dict[str, float] | None = None,
    target_tokens: set[str] | frozenset[str] | None = None,
    title_tokens: set[str] | frozenset[str] | None = None,
) -> tuple[float, float]:
    """Return (total_keyword_score, specific_non_boilerplate_score) with IDF & boilerplate decay."""
    if not query_tokens:
        return 0.0, 0.0
    body_tokens = (
        target_tokens if target_tokens is not None else _raw_meaningful_tokens(target_text)
    )
    body_overlap = query_tokens & body_tokens
    if not body_overlap:
        return 0.0, 0.0

    query_has_multi_char = any(len(tok) >= 2 for tok in query_tokens)
    if query_has_multi_char and not any(len(tok) >= 2 for tok in body_overlap):
        return 0.0, 0.0

    attenuate_boilerplate = _has_specific_query_tokens(query_tokens)
    if attenuate_boilerplate:
        has_specific_multi_hit = any(
            len(tok) >= 2 and not _is_boilerplate_token(tok) for tok in body_overlap
        )
        if not has_specific_multi_hit:
            return 0.0, 0.0

    score = 0.0
    specific_score = 0.0
    for tok in body_overlap:
        base = 3.0 if len(tok) >= 2 else 0.7
        idf = idf_map.get(tok, 1.0) if idf_map else 1.0
        is_boiler = _is_boilerplate_token(tok)
        if attenuate_boilerplate and is_boiler:
            score += base * _BOILERPLATE_WEIGHT
        else:
            weighted = base * idf
            score += weighted
            if not is_boiler and tok not in _FACET_EXPANSION_TOKENS:
                specific_score += weighted

    if title:
        resolved_title_tokens = (
            title_tokens if title_tokens is not None else _raw_meaningful_tokens(title)
        )
        title_overlap = query_tokens & resolved_title_tokens
        for tok in title_overlap:
            base = 1.0 if len(tok) >= 2 else 0.3
            idf = idf_map.get(tok, 1.0) if idf_map else 1.0
            is_boiler = _is_boilerplate_token(tok)
            if attenuate_boilerplate and is_boiler:
                score += base * _BOILERPLATE_WEIGHT
            else:
                weighted = base * idf
                score += weighted
                if not is_boiler and tok not in _FACET_EXPANSION_TOKENS:
                    specific_score += weighted

    return score, specific_score


def _keyword_relevance(
    query_tokens: set[str] | frozenset[str],
    target_text: str,
    title: str = "",
    *,
    idf_map: dict[str, float] | None = None,
) -> float:
    total_score, _ = _score_keyword_components(
        query_tokens,
        target_text,
        title=title,
        idf_map=idf_map,
    )
    return total_score


def _build_query_token_weights(
    query_tokens: set[str] | frozenset[str],
    idf_map: dict[str, float],
    attenuate_boilerplate: bool,
) -> dict[str, tuple[float, float, float, float]]:
    """Precompute per-token (body_w, body_specific_w, title_w, title_specific_w)."""
    weights: dict[str, tuple[float, float, float, float]] = {}
    for tok in query_tokens:
        is_multi = len(tok) >= 2
        is_boiler = _is_boilerplate_token(tok)
        body_base = 3.0 if is_multi else 0.7
        title_base = 1.0 if is_multi else 0.3
        if attenuate_boilerplate and is_boiler:
            weights[tok] = (
                body_base * _BOILERPLATE_WEIGHT,
                0.0,
                title_base * _BOILERPLATE_WEIGHT,
                0.0,
            )
        else:
            idf = idf_map.get(tok, 1.0)
            bw = body_base * idf
            tw = title_base * idf
            is_specific = not is_boiler and tok not in _FACET_EXPANSION_TOKENS
            weights[tok] = (
                bw,
                bw if is_specific else 0.0,
                tw,
                tw if is_specific else 0.0,
            )
    return weights


def _select_anchor_tokens(
    query_tokens: set[str] | frozenset[str],
    attenuate_boilerplate: bool,
) -> list[str]:
    """Tokens of which a document body must contain at least one to achieve >0 keyword score."""
    if attenuate_boilerplate:
        return [tok for tok in query_tokens if len(tok) >= 2 and not _is_boilerplate_token(tok)]
    if any(len(tok) >= 2 for tok in query_tokens):
        return [tok for tok in query_tokens if len(tok) >= 2]
    return list(query_tokens)


def _compile_token_weight_specs(
    tokens: frozenset[str],
    attenuate_boilerplate: bool,
) -> tuple[_TokenWeightSpec, ...]:
    specs: list[_TokenWeightSpec] = []
    for tok in sorted(tokens):
        is_multi = len(tok) >= 2
        is_boiler = _is_boilerplate_token(tok)
        body_base = 3.0 if is_multi else 0.7
        title_base = 1.0 if is_multi else 0.3
        if attenuate_boilerplate and is_boiler:
            specs.append(
                (
                    tok,
                    body_base * _BOILERPLATE_WEIGHT,
                    title_base * _BOILERPLATE_WEIGHT,
                    False,
                    False,
                )
            )
        else:
            is_specific = not is_boiler and tok not in _FACET_EXPANSION_TOKENS
            specs.append((tok, body_base, title_base, True, is_specific))
    return tuple(specs)


def _get_cached_query_tokens(query: str) -> _CachedQueryTokens:
    with _QUERY_TOKEN_CACHE_LOCK:
        cached = _QUERY_TOKEN_CACHE.get(query)
        if cached is not None:
            _QUERY_TOKEN_CACHE.move_to_end(query)
            return cached

    raw_tokens = frozenset(_raw_meaningful_tokens(query))
    has_specific = _has_specific_query_tokens(raw_tokens)
    meaningful_tokens = (
        frozenset(t for t in raw_tokens if not _is_boilerplate_token(t))
        if has_specific
        else raw_tokens
    )
    expanded_mut = set(raw_tokens)
    if any(kw in query for kw in ("几点", "什么时候", "何时", "时间")):
        expanded_mut.add("时间")
    if any(kw in query for kw in ("在哪", "哪里", "地点", "哪栋", "还是在")):
        expanded_mut.add("地点")
    if any(kw in query for kw in ("报名", "办理", "预约", "补办")):
        expanded_mut.update(("报名", "办理"))
    expanded_tokens = frozenset(expanded_mut)

    features = _CachedQueryTokens(
        raw_meaningful=raw_tokens,
        meaningful=meaningful_tokens,
        expanded=expanded_tokens,
        has_specific=has_specific,
        raw_anchor_tokens=tuple(_select_anchor_tokens(raw_tokens, has_specific)),
        expanded_anchor_tokens=tuple(_select_anchor_tokens(expanded_tokens, has_specific)),
        raw_token_specs=_compile_token_weight_specs(raw_tokens, has_specific),
        expanded_token_specs=_compile_token_weight_specs(expanded_tokens, has_specific),
    )

    with _QUERY_TOKEN_CACHE_LOCK:
        existing = _QUERY_TOKEN_CACHE.get(query)
        if existing is not None:
            _QUERY_TOKEN_CACHE.move_to_end(query)
            return existing
        _QUERY_TOKEN_CACHE[query] = features
        if len(_QUERY_TOKEN_CACHE) > _QUERY_CACHE_MAX_ENTRIES:
            _QUERY_TOKEN_CACHE.popitem(last=False)
    return features


def _resolve_query_unit_vector(
    query: str,
    model_gateway: ModelGateway,
) -> tuple[bool, NDArray[np.float64] | None]:
    """Return (has_vector, unit_vec), caching ONLY exact MockModelGateway instances."""
    cache_key: tuple[str, int] | None = None
    if type(model_gateway) is MockModelGateway and "embed_texts" not in model_gateway.__dict__:
        dim = int(model_gateway.dim)
        if dim > 0:
            cache_key = (query, dim)
            with _MOCK_QUERY_UNIT_VEC_CACHE_LOCK:
                cached_unit = _MOCK_QUERY_UNIT_VEC_CACHE.get(cache_key)
                if cached_unit is not None:
                    _MOCK_QUERY_UNIT_VEC_CACHE.move_to_end(cache_key)
                    return True, cached_unit

    try:
        vectors = model_gateway.embed_texts([query])
    except Exception:
        return False, None

    if not vectors:
        return False, None

    arr = np.asarray(vectors[0], dtype=np.float64)
    if arr.ndim != 1:
        return False, None

    if arr.size == 0:
        return True, None

    norm_sq = float(np.dot(arr, arr))
    if norm_sq <= 0.0:
        return True, None

    unit_vec = np.ascontiguousarray(arr / math.sqrt(norm_sq), dtype=np.float64)
    if cache_key is not None and int(unit_vec.size) == cache_key[1]:
        unit_vec.setflags(write=False)
        with _MOCK_QUERY_UNIT_VEC_CACHE_LOCK:
            existing = _MOCK_QUERY_UNIT_VEC_CACHE.get(cache_key)
            if existing is not None:
                _MOCK_QUERY_UNIT_VEC_CACHE.move_to_end(cache_key)
                return True, existing
            _MOCK_QUERY_UNIT_VEC_CACHE[cache_key] = unit_vec
            if len(_MOCK_QUERY_UNIT_VEC_CACHE) > _QUERY_CACHE_MAX_ENTRIES:
                _MOCK_QUERY_UNIT_VEC_CACHE.popitem(last=False)

    return True, unit_vec


# ---------------------------------------------------------------------------
# Automatic SQLAlchemy Session Coherence Listeners
# ---------------------------------------------------------------------------


def _has_tracked_objects(collection: Any) -> bool:
    return any(isinstance(obj, _TRACKED_MODELS) for obj in collection)


def _session_has_unflushed_tracked_changes(session: Session) -> bool:
    if session.new and _has_tracked_objects(session.new):
        return True
    if session.deleted and _has_tracked_objects(session.deleted):
        return True
    if session.dirty and _has_tracked_objects(session.dirty):
        return True
    return False


def _session_has_uncommitted_tracked_changes(session: Session) -> bool:
    if session.info.get(_SESSION_TOUCHED_KEY):
        return True
    return _session_has_unflushed_tracked_changes(session)


def _statement_touches_tracked_tables(execute_state: ORMExecuteState) -> bool:
    stmt = execute_state.statement
    if execute_state.is_insert or execute_state.is_update or execute_state.is_delete:
        table = getattr(stmt, "table", None)
        if table is not None and getattr(table, "name", None) in _TRACKED_TABLE_NAMES:
            return True
        if any(mapper.class_ in _TRACKED_MODELS for mapper in execute_state.all_mappers):
            return True
        return False

    if isinstance(stmt, TextClause):
        sql_text = stmt.text
        if _WRITE_SQL_RE.search(sql_text) is not None:
            lowered = sql_text.lower()
            if "truncate" in lowered or any(tbl in lowered for tbl in _TRACKED_TABLE_NAMES):
                return True
    return False


@event.listens_for(Session, "after_flush")
def _on_session_after_flush(session: Session, _flush_context: UOWTransaction) -> None:
    if _session_has_unflushed_tracked_changes(session):
        session.info[_SESSION_TOUCHED_KEY] = True
        _bump_local_mutation_epoch()


@event.listens_for(Session, "after_commit")
def _on_session_after_commit(session: Session) -> None:
    if session.info.pop(_SESSION_TOUCHED_KEY, False):
        _bump_local_mutation_epoch()


@event.listens_for(Session, "after_rollback")
def _on_session_after_rollback(session: Session) -> None:
    if session.info.pop(_SESSION_TOUCHED_KEY, False):
        _bump_local_mutation_epoch()


@event.listens_for(Session, "do_orm_execute")
def _on_session_do_orm_execute(execute_state: ORMExecuteState) -> None:
    if execute_state.is_select:
        return
    if _statement_touches_tracked_tables(execute_state):
        execute_state.session.info[_SESSION_TOUCHED_KEY] = True
        _bump_local_mutation_epoch()


# ---------------------------------------------------------------------------
# Precomputed Immutable Snapshot Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IndexedPublishedEntry:
    entry_id: uuid.UUID
    entry_id_str: str
    version_id: uuid.UUID
    scene: str
    visibility: str
    valid_until: dt.datetime | None
    valid_until_utc: dt.datetime | None
    pending_fields: frozenset[str]
    source_url: str
    raw_title: str
    title_tokens: frozenset[str]
    entry_match_text: str
    entry_match_tokens: frozenset[str]
    forbidden_values: tuple[str, ...]
    confirmed_non_pending_values: tuple[str, ...]
    is_help_channel: bool
    has_raw_chunks: bool
    entry_view: EntryView


@dataclass(frozen=True, slots=True)
class IndexedExpiredCandidate:
    entry_id: uuid.UUID
    entry_id_str: str
    version_id: uuid.UUID
    scene: str
    visibility: str
    publish_status: str
    valid_until_utc: dt.datetime | None
    raw_title: str
    title_tokens: frozenset[str]


@dataclass(frozen=True, slots=True)
class IndexedChunk:
    chunk_idx: int
    chunk_id: uuid.UUID
    chunk_id_str: str
    entry_id: uuid.UUID
    version_id: uuid.UUID
    scene: str
    visibility: str
    valid_until_utc: dt.datetime | None
    raw_title: str
    safe_chunk_text: str
    safe_title: str
    safe_table_payload: dict[str, Any] | None
    body_tokens: frozenset[str]
    title_tokens: frozenset[str]
    has_embedding: bool
    embedding_dim: int
    embedding_unit: tuple[float, ...]
    evidence_template: Evidence


@dataclass(frozen=True, slots=True)
class _EmbeddingMatrixGroup:
    chunk_indices: tuple[int, ...]
    chunk_id_strs: tuple[str, ...]
    matrix: NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class IndexSnapshot:
    local_epoch: int
    sqlite_data_version: int | None
    kb_sql_stamp: tuple[Any, ...] | None
    entries: tuple[IndexedPublishedEntry, ...]
    entries_by_id: dict[uuid.UUID, IndexedPublishedEntry]
    entry_postings: dict[str, tuple[int, ...]]
    help_channel_entries: tuple[IndexedPublishedEntry, ...]
    chunks: tuple[IndexedChunk, ...]
    chunks_by_id: dict[uuid.UUID, IndexedChunk]
    chunk_body_postings: dict[str, tuple[int, ...]]
    chunk_body_postings_np: dict[str, NDArray[np.intp]]
    chunk_title_postings_np: dict[str, NDArray[np.intp]]
    chunk_union_postings: dict[str, tuple[int, ...]]
    embedding_groups: dict[int, _EmbeddingMatrixGroup]
    expired_candidates: tuple[IndexedExpiredCandidate, ...]
    entry_visibilities_present: frozenset[str]
    entry_scenes_present: frozenset[str]
    min_entry_valid_until_utc: dt.datetime | None
    chunk_visibilities_present: frozenset[str]
    chunk_scenes_present: frozenset[str]
    min_chunk_valid_until_utc: dt.datetime | None


@dataclass(slots=True)
class _EngineIndexSlot:
    lock: threading.RLock = field(default_factory=threading.RLock)
    snapshot: IndexSnapshot | None = None
    build_count: int = 0


def _resolve_engine(bind: Engine | Connection) -> Engine:
    if isinstance(bind, Connection):
        return bind.engine
    return bind


def _collect_forbidden_values_from_rows(
    entry: KnowledgeEntry,
    current_version: EntryVersion,
    pending_versions: list[EntryVersion],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    pending_set = frozenset(entry.pending_fields or [])
    if not pending_set:
        return (), ()

    forbidden: list[str] = []
    confirmed_other: list[str] = []

    current_public = extract_public_structured_fields(current_version.structured_fields)
    for key, value in current_public.items():
        if not isinstance(value, str) or not value.strip():
            continue
        if key in pending_set:
            forbidden.append(value.strip())
        else:
            confirmed_other.append(value.strip())

    for pending_ver in pending_versions:
        if pending_ver.id == current_version.id:
            continue
        pending_public = extract_public_structured_fields(pending_ver.structured_fields)
        for key in pending_set:
            val = pending_public.get(key)
            if isinstance(val, str) and val.strip() and val.strip() not in forbidden:
                forbidden.append(val.strip())

    return tuple(forbidden), tuple(confirmed_other)


def _query_kb_sql_stamp(conn: Connection) -> tuple[Any, ...] | None:
    """Return a cheap (<0.08ms) SQLite content stamp scoped strictly to KB tables."""
    if conn.dialect.name != "sqlite":
        return None
    row = conn.exec_driver_sql(
        """
        SELECT
            (SELECT count(*) FROM knowledge_entries),
            coalesce(
                (
                    SELECT group_concat(
                        id || ':' || publish_status || ':' || coalesce(current_version_id, '')
                        || ':' || coalesce(pending_fields, '') || ':' || coalesce(valid_until, '')
                        || ':' || visibility || ':' || scene,
                        '|'
                    )
                    FROM (
                        SELECT id, publish_status, current_version_id, pending_fields,
                               valid_until, visibility, scene
                        FROM knowledge_entries
                        ORDER BY id
                    )
                ),
                ''
            ),
            (
                SELECT count(*) FROM entry_versions
                WHERE review_status = 'approved' AND index_status = 'indexed'
            ),
            (SELECT count(*) FROM entry_versions WHERE review_status = 'pending'),
            coalesce(
                (
                    SELECT group_concat(
                        id || ':' || title || ':' || coalesce(structured_fields, ''),
                        '|'
                    )
                    FROM (
                        SELECT id, title, structured_fields
                        FROM entry_versions
                        ORDER BY id
                    )
                ),
                ''
            ),
            (SELECT count(*) FROM document_chunks),
            coalesce(
                (
                    SELECT group_concat(id || ':' || chunk_text, '|')
                    FROM (SELECT id, chunk_text FROM document_chunks ORDER BY id)
                ),
                ''
            )
        """
    ).first()
    return tuple(row) if row is not None else None


def _build_snapshot(
    db: Session,
    *,
    local_epoch: int,
    sqlite_data_version: int | None,
    kb_sql_stamp: tuple[Any, ...] | None = None,
    bypass: bool,
) -> IndexSnapshot:
    deleted_set = set(db.deleted) if bypass else set()

    if bypass:
        raw_entry_rows = db.execute(
            select(KnowledgeEntry, EntryVersion)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .where(KnowledgeEntry.current_version_id.is_not(None))
        ).all()
    else:
        raw_entry_rows = db.execute(
            select(KnowledgeEntry, EntryVersion)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .where(
                KnowledgeEntry.current_version_id.is_not(None),
                KnowledgeEntry.publish_status.in_(("published", "expired")),
                EntryVersion.review_status == "approved",
            )
        ).all()

    published_indexed_rows: list[tuple[KnowledgeEntry, EntryVersion]] = []
    expired_candidates: list[IndexedExpiredCandidate] = []
    seen_entry_ids: set[uuid.UUID] = set()

    for entry, version in raw_entry_rows:
        if bypass:
            if entry in deleted_set:
                continue
            if entry.current_version_id is None:
                continue
            if entry.current_version_id != version.id:
                reloaded_ver = db.get(EntryVersion, entry.current_version_id)
                if reloaded_ver is None or reloaded_ver.entry_id != entry.id:
                    continue
                version = reloaded_ver
            if version in deleted_set:
                continue
            if entry.publish_status not in ("published", "expired"):
                continue
            if version.review_status != "approved":
                continue

        if entry.id in seen_entry_ids:
            continue
        seen_entry_ids.add(entry.id)

        valid_until_utc = _as_utc(entry.valid_until) if entry.valid_until is not None else None
        title_tokens = frozenset(_raw_meaningful_tokens(version.title))

        if entry.publish_status == "expired" or (
            entry.publish_status == "published" and valid_until_utc is not None
        ):
            expired_candidates.append(
                IndexedExpiredCandidate(
                    entry_id=entry.id,
                    entry_id_str=str(entry.id),
                    version_id=version.id,
                    scene=entry.scene,
                    visibility=entry.visibility,
                    publish_status=entry.publish_status,
                    valid_until_utc=valid_until_utc,
                    raw_title=version.title,
                    title_tokens=title_tokens,
                )
            )

        if entry.publish_status == "published" and version.index_status == "indexed":
            published_indexed_rows.append((entry, version))

    # Fetch pending versions for BR-09 forbidden value extraction in a single bulk query.
    pending_versions_by_entry: dict[uuid.UUID, list[EntryVersion]] = {}
    has_any_pending = any(bool(entry.pending_fields) for entry, _ in published_indexed_rows)
    if has_any_pending:
        pending_rows = db.scalars(
            select(EntryVersion)
            .join(KnowledgeEntry, KnowledgeEntry.id == EntryVersion.entry_id)
            .where(
                KnowledgeEntry.current_version_id.is_not(None),
                EntryVersion.review_status == "pending",
            )
        ).all()
        for pending_ver in pending_rows:
            if bypass and pending_ver in deleted_set:
                continue
            pending_versions_by_entry.setdefault(pending_ver.entry_id, []).append(pending_ver)

    # Fetch DocumentChunks for all published+approved+indexed current versions in one query.
    chunks_by_version: dict[uuid.UUID, list[DocumentChunk]] = {}
    if published_indexed_rows:
        if bypass:
            version_ids = [ver.id for _, ver in published_indexed_rows]
            for start in range(0, len(version_ids), 500):
                batch_ids = version_ids[start : start + 500]
                for chunk in db.scalars(
                    select(DocumentChunk).where(DocumentChunk.version_id.in_(batch_ids))
                ).all():
                    if chunk in deleted_set:
                        continue
                    chunks_by_version.setdefault(chunk.version_id, []).append(chunk)
        else:
            chunk_rows = db.scalars(
                select(DocumentChunk)
                .join(EntryVersion, EntryVersion.id == DocumentChunk.version_id)
                .join(
                    KnowledgeEntry,
                    (KnowledgeEntry.current_version_id == EntryVersion.id)
                    & (KnowledgeEntry.id == EntryVersion.entry_id),
                )
                .where(
                    KnowledgeEntry.publish_status == "published",
                    EntryVersion.review_status == "approved",
                    EntryVersion.index_status == "indexed",
                )
            ).all()
            for chunk in chunk_rows:
                chunks_by_version.setdefault(chunk.version_id, []).append(chunk)

    entries_list: list[IndexedPublishedEntry] = []
    entries_by_id: dict[uuid.UUID, IndexedPublishedEntry] = {}
    entry_postings_mut: dict[str, list[int]] = {}
    help_channel_list: list[IndexedPublishedEntry] = []

    chunks_list: list[IndexedChunk] = []
    chunks_by_id: dict[uuid.UUID, IndexedChunk] = {}
    chunk_body_postings_mut: dict[str, list[int]] = {}
    chunk_title_postings_mut: dict[str, list[int]] = {}
    chunk_union_postings_mut: dict[str, list[int]] = {}
    raw_embedding_groups: dict[int, list[tuple[int, NDArray[np.float64]]]] = {}

    entry_visibilities: set[str] = set()
    entry_scenes: set[str] = set()
    min_entry_valid_until: dt.datetime | None = None

    chunk_visibilities: set[str] = set()
    chunk_scenes: set[str] = set()
    min_chunk_valid_until: dt.datetime | None = None

    for entry, version in published_indexed_rows:
        entry_idx = len(entries_list)
        pending_set = frozenset(entry.pending_fields or [])
        valid_until_utc = _as_utc(entry.valid_until) if entry.valid_until is not None else None
        forbidden_vals, confirmed_other = _collect_forbidden_values_from_rows(
            entry,
            version,
            pending_versions_by_entry.get(entry.id, []),
        )

        public_fields = extract_public_structured_fields(version.structured_fields)
        non_pending_text = " ".join(
            str(v) for k, v in public_fields.items() if k not in pending_set and isinstance(v, str)
        )
        entry_match_text = f"{version.title} {non_pending_text}".strip()
        entry_match_tokens = frozenset(_raw_meaningful_tokens(entry_match_text))
        title_tokens = frozenset(_raw_meaningful_tokens(version.title))

        raw_fields = version.structured_fields or {}
        is_help_channel = entry.scene == "guide" and (
            raw_fields.get("is_help_channel") is True
            or "help" in entry.source_url.lower()
            or "求助" in version.title
        )

        ver_chunks = chunks_by_version.get(version.id, [])
        entry_view = EntryView(
            entry_id=entry.id,
            current_version_id=version.id,
            scene=entry.scene,
            valid_until=entry.valid_until,
            pending_fields=pending_set,
            source_url=entry.source_url,
        )

        indexed_entry = IndexedPublishedEntry(
            entry_id=entry.id,
            entry_id_str=str(entry.id),
            version_id=version.id,
            scene=entry.scene,
            visibility=entry.visibility,
            valid_until=entry.valid_until,
            valid_until_utc=valid_until_utc,
            pending_fields=pending_set,
            source_url=entry.source_url,
            raw_title=version.title,
            title_tokens=title_tokens,
            entry_match_text=entry_match_text,
            entry_match_tokens=entry_match_tokens,
            forbidden_values=forbidden_vals,
            confirmed_non_pending_values=confirmed_other,
            is_help_channel=is_help_channel,
            has_raw_chunks=bool(ver_chunks),
            entry_view=entry_view,
        )
        entries_list.append(indexed_entry)
        entries_by_id[entry.id] = indexed_entry
        if is_help_channel:
            help_channel_list.append(indexed_entry)

        entry_visibilities.add(entry.visibility)
        entry_scenes.add(entry.scene)
        if valid_until_utc is not None and (
            min_entry_valid_until is None or valid_until_utc < min_entry_valid_until
        ):
            min_entry_valid_until = valid_until_utc

        for tok in entry_match_tokens:
            entry_postings_mut.setdefault(tok, []).append(entry_idx)

        safe_title = version.title
        if pending_set and any(
            _contains_forbidden_value(safe_title, val) for val in forbidden_vals
        ):
            cleaned_title = _strip_pending_fields_from_text(
                safe_title,
                pending_set,
                forbidden_vals,
                confirmed_other,
            )
            safe_title = cleaned_title or "校园公告"

        for chunk in ver_chunks:
            safe_text = _strip_pending_fields_from_text(
                chunk.chunk_text,
                pending_set,
                forbidden_vals,
                confirmed_other,
            )
            if not safe_text:
                continue

            chunk_idx = len(chunks_list)
            safe_table = _sanitize_table_payload(chunk.table_payload, pending_set, forbidden_vals)
            body_tokens = frozenset(_raw_meaningful_tokens(safe_text))

            has_embedding = chunk.embedding is not None and len(chunk.embedding) > 0
            embedding_dim = 0
            embedding_unit: tuple[float, ...] = ()
            if has_embedding and chunk.embedding is not None:
                arr = np.asarray(chunk.embedding, dtype=np.float64)
                if arr.ndim == 1 and arr.size > 0:
                    embedding_dim = int(arr.size)
                    norm_sq = float(np.dot(arr, arr))
                    if norm_sq > 0.0:
                        unit_arr = arr / math.sqrt(norm_sq)
                        embedding_unit = tuple(float(x) for x in unit_arr.tolist())
                    else:
                        unit_arr = np.zeros(embedding_dim, dtype=np.float64)
                    raw_embedding_groups.setdefault(embedding_dim, []).append((chunk_idx, unit_arr))
                else:
                    has_embedding = False

            evidence_template = Evidence(
                entry_id=entry.id,
                version_id=version.id,
                chunk_id=chunk.id,
                chunk_text=safe_text,
                locator=chunk.locator,
                table_payload=safe_table,
                source_title=safe_title,
                publisher_unit=version.publisher_unit,
                source_published_at=version.source_published_at,
                valid_until=entry.valid_until,
                source_url=entry.source_url,
            )

            indexed_chunk = IndexedChunk(
                chunk_idx=chunk_idx,
                chunk_id=chunk.id,
                chunk_id_str=str(chunk.id),
                entry_id=entry.id,
                version_id=version.id,
                scene=entry.scene,
                visibility=entry.visibility,
                valid_until_utc=valid_until_utc,
                raw_title=version.title,
                safe_chunk_text=safe_text,
                safe_title=safe_title,
                safe_table_payload=safe_table,
                body_tokens=body_tokens,
                title_tokens=title_tokens,
                has_embedding=has_embedding,
                embedding_dim=embedding_dim,
                embedding_unit=embedding_unit,
                evidence_template=evidence_template,
            )
            chunks_list.append(indexed_chunk)
            chunks_by_id[chunk.id] = indexed_chunk

            chunk_visibilities.add(entry.visibility)
            chunk_scenes.add(entry.scene)
            if valid_until_utc is not None and (
                min_chunk_valid_until is None or valid_until_utc < min_chunk_valid_until
            ):
                min_chunk_valid_until = valid_until_utc

            for tok in body_tokens:
                chunk_body_postings_mut.setdefault(tok, []).append(chunk_idx)
            if version.title:
                for tok in title_tokens:
                    chunk_title_postings_mut.setdefault(tok, []).append(chunk_idx)
            for tok in body_tokens | title_tokens:
                chunk_union_postings_mut.setdefault(tok, []).append(chunk_idx)

    embedding_groups: dict[int, _EmbeddingMatrixGroup] = {}
    for dim, rows_for_dim in raw_embedding_groups.items():
        indices = tuple(idx for idx, _ in rows_for_dim)
        id_strs = tuple(chunks_list[idx].chunk_id_str for idx in indices)
        matrix = np.ascontiguousarray(
            np.vstack([vec for _, vec in rows_for_dim]),
            dtype=np.float64,
        )
        embedding_groups[dim] = _EmbeddingMatrixGroup(
            chunk_indices=indices,
            chunk_id_strs=id_strs,
            matrix=matrix,
        )

    return IndexSnapshot(
        local_epoch=local_epoch,
        sqlite_data_version=sqlite_data_version,
        kb_sql_stamp=kb_sql_stamp,
        entries=tuple(entries_list),
        entries_by_id=entries_by_id,
        entry_postings={tok: tuple(idxs) for tok, idxs in entry_postings_mut.items()},
        help_channel_entries=tuple(help_channel_list),
        chunks=tuple(chunks_list),
        chunks_by_id=chunks_by_id,
        chunk_body_postings={tok: tuple(idxs) for tok, idxs in chunk_body_postings_mut.items()},
        chunk_body_postings_np={
            tok: np.asarray(idxs, dtype=np.intp) for tok, idxs in chunk_body_postings_mut.items()
        },
        chunk_title_postings_np={
            tok: np.asarray(idxs, dtype=np.intp) for tok, idxs in chunk_title_postings_mut.items()
        },
        chunk_union_postings={tok: tuple(idxs) for tok, idxs in chunk_union_postings_mut.items()},
        embedding_groups=embedding_groups,
        expired_candidates=tuple(expired_candidates),
        entry_visibilities_present=frozenset(entry_visibilities),
        entry_scenes_present=frozenset(entry_scenes),
        min_entry_valid_until_utc=min_entry_valid_until,
        chunk_visibilities_present=frozenset(chunk_visibilities),
        chunk_scenes_present=frozenset(chunk_scenes),
        min_chunk_valid_until_utc=min_chunk_valid_until,
    )


# ---------------------------------------------------------------------------
# Thread-Safe Per-Engine RAMHybridIndex
# ---------------------------------------------------------------------------


class RAMHybridIndex:
    """Thread-safe per-Engine RAM hybrid search index with automatic coherence."""

    def __init__(self) -> None:
        self._slots_lock = threading.Lock()
        self._slots: weakref.WeakKeyDictionary[Engine, _EngineIndexSlot] = (
            weakref.WeakKeyDictionary()
        )

    def _get_slot(self, engine: Engine) -> _EngineIndexSlot:
        with self._slots_lock:
            slot = self._slots.get(engine)
            if slot is None:
                slot = _EngineIndexSlot()
                self._slots[engine] = slot
            return slot

    def invalidate(self, bind: Engine | Connection | None = None) -> None:
        """Invalidate cached snapshots globally or for a single SQLAlchemy Engine."""
        _bump_local_mutation_epoch()
        if bind is None:
            clear_ram_query_caches()
            with self._slots_lock:
                slots = list(self._slots.values())
            for slot in slots:
                with slot.lock:
                    slot.snapshot = None
            return

        engine = _resolve_engine(bind)
        with self._slots_lock:
            target_slot = self._slots.get(engine)
        if target_slot is not None:
            with target_slot.lock:
                target_slot.snapshot = None

    def get_build_count(self, bind: Engine | Connection) -> int:
        engine = _resolve_engine(bind)
        with self._slots_lock:
            slot = self._slots.get(engine)
        if slot is None:
            return 0
        with slot.lock:
            return slot.build_count

    def get_snapshot(self, db: Session) -> IndexSnapshot:
        if _session_has_uncommitted_tracked_changes(db):
            return _build_snapshot(
                db,
                local_epoch=-1,
                sqlite_data_version=None,
                kb_sql_stamp=None,
                bypass=True,
            )

        engine = _resolve_engine(db.get_bind())
        slot = self._get_slot(engine)

        sqlite_dv: int | None = None
        current_kb_stamp: tuple[Any, ...] | None = None
        if engine.dialect.name == "sqlite":
            conn = db.connection()
            raw_dv = conn.exec_driver_sql("PRAGMA data_version").scalar()
            sqlite_dv = int(raw_dv) if raw_dv is not None else None
            if sqlite_dv is not None:
                prev_dv = conn.info.get(_CONN_DATA_VERSION_KEY)
                if prev_dv is None or prev_dv != sqlite_dv:
                    conn.info[_CONN_DATA_VERSION_KEY] = sqlite_dv
                    with slot.lock:
                        cached_for_stamp = slot.snapshot
                    if cached_for_stamp is not None:
                        current_kb_stamp = _query_kb_sql_stamp(conn)
                        if (
                            cached_for_stamp.kb_sql_stamp is None
                            or current_kb_stamp != cached_for_stamp.kb_sql_stamp
                        ):
                            _bump_local_mutation_epoch()

        epoch_before = _get_local_mutation_epoch()
        with slot.lock:
            cached = slot.snapshot
            if cached is not None and cached.local_epoch == epoch_before:
                return cached

        if engine.dialect.name == "sqlite" and current_kb_stamp is None:
            current_kb_stamp = _query_kb_sql_stamp(db.connection())

        fresh = _build_snapshot(
            db,
            local_epoch=epoch_before,
            sqlite_data_version=sqlite_dv,
            kb_sql_stamp=current_kb_stamp,
            bypass=False,
        )
        epoch_after = _get_local_mutation_epoch()
        if epoch_after == epoch_before:
            with slot.lock:
                slot.build_count += 1
                if slot.snapshot is None or slot.snapshot.local_epoch <= epoch_before:
                    slot.snapshot = fresh
        return fresh

    def current(
        self,
        db: Session,
        entry_id: uuid.UUID,
        scope: ReadScope,
        *,
        now: dt.datetime | None = None,
    ) -> EntryView | None:
        if not scope.allowed_visibility:
            return None
        snapshot = self.get_snapshot(db)
        entry = snapshot.entries_by_id.get(entry_id)
        if entry is None:
            return None
        if entry.visibility not in scope.allowed_visibility:
            return None
        if scope.scene_filter is not None and entry.scene != scope.scene_filter:
            return None
        current_now = now if now is not None else utcnow()
        if entry.valid_until_utc is not None and entry.valid_until_utc < current_now:
            return None
        return entry.entry_view

    def search(
        self,
        db: Session,
        query: str,
        scope: ReadScope,
        *,
        model_gateway: ModelGateway,
        k: int = 20,
        mode: Literal["hybrid", "keyword_only", "vector_only"] = "hybrid",
        now: dt.datetime | None = None,
    ) -> list[SearchHit]:
        if not scope.allowed_visibility or k <= 0:
            return []

        snapshot = self.get_snapshot(db)
        if not snapshot.entries:
            return []

        current_now = now if now is not None else utcnow()
        allowed_vis = scope.allowed_visibility
        scene_filter = scope.scene_filter

        chunks = snapshot.chunks
        num_chunks = len(chunks)

        all_chunks_active = (
            num_chunks > 0
            and snapshot.chunk_visibilities_present <= allowed_vis
            and (scene_filter is None or snapshot.chunk_scenes_present == {scene_filter})
            and (
                snapshot.min_chunk_valid_until_utc is None
                or snapshot.min_chunk_valid_until_utc >= current_now
            )
        )

        active_flags: bytearray | None = None
        if all_chunks_active:
            total_docs = num_chunks
            has_any_raw_in_scope = True
        else:
            active_flags = bytearray(num_chunks)
            total_docs = 0
            for idx, chunk in enumerate(chunks):
                if chunk.visibility not in allowed_vis:
                    continue
                if scene_filter is not None and chunk.scene != scene_filter:
                    continue
                if chunk.valid_until_utc is not None and chunk.valid_until_utc < current_now:
                    continue
                active_flags[idx] = 1
                total_docs += 1

            if total_docs > 0:
                has_any_raw_in_scope = True
            else:
                has_any_raw_in_scope = any(
                    entry.has_raw_chunks
                    and entry.visibility in allowed_vis
                    and (scene_filter is None or entry.scene == scene_filter)
                    and (entry.valid_until_utc is None or entry.valid_until_utc >= current_now)
                    for entry in snapshot.entries
                )

        if not has_any_raw_in_scope:
            return []

        query_features: _CachedQueryTokens | None = None
        if mode in ("hybrid", "keyword_only"):
            query_features = _get_cached_query_tokens(query)

        query_has_vector = False
        query_unit_vec: NDArray[np.float64] | None = None
        if mode in ("hybrid", "vector_only"):
            query_has_vector, query_unit_vec = _resolve_query_unit_vector(query, model_gateway)

        if total_docs == 0:
            return []

        kw_scored: list[tuple[float, str, int]] = []
        vec_scored: list[tuple[float, str, int]] = []
        kw_score_map: dict[int, float] = {}
        specific_kw_map: dict[int, float] = {}
        vec_score_map: dict[int, float] = {}

        if query_features is not None and query_features.expanded:
            anchor_tokens = query_features.expanded_anchor_tokens

            candidate_indices: set[int] = set()
            body_postings = snapshot.chunk_body_postings
            if all_chunks_active:
                for tok in anchor_tokens:
                    posting = body_postings.get(tok)
                    if posting:
                        candidate_indices.update(posting)
            else:
                assert active_flags is not None
                for tok in anchor_tokens:
                    posting = body_postings.get(tok)
                    if posting:
                        for cidx in posting:
                            if active_flags[cidx]:
                                candidate_indices.add(cidx)

            if candidate_indices:
                scores_arr = np.zeros(num_chunks, dtype=np.float64)
                specs_arr = np.zeros(num_chunks, dtype=np.float64)
                body_postings_np = snapshot.chunk_body_postings_np
                title_postings_np = snapshot.chunk_title_postings_np
                union_postings = snapshot.chunk_union_postings
                use_idf_calc = total_docs >= 2
                numerator = total_docs + 1.0

                for (
                    tok,
                    body_w,
                    title_w,
                    use_idf,
                    is_specific,
                ) in query_features.expanded_token_specs:
                    p_body = body_postings_np.get(tok)
                    p_title = title_postings_np.get(tok)
                    if p_body is None and p_title is None:
                        continue

                    if use_idf and use_idf_calc:
                        up = union_postings.get(tok)
                        if up:
                            if all_chunks_active:
                                idf = math.log(numerator / (len(up) + 1.0)) + 0.5
                            else:
                                assert active_flags is not None
                                count = 0
                                for cidx in up:
                                    if active_flags[cidx]:
                                        count += 1
                                idf = (
                                    math.log(numerator / (count + 1.0)) + 0.5 if count > 0 else 1.0
                                )
                        else:
                            idf = 1.0
                        bw = body_w * idf
                        tw = title_w * idf
                    else:
                        bw = body_w
                        tw = title_w

                    if p_body is not None:
                        scores_arr[p_body] += bw
                        if is_specific:
                            specs_arr[p_body] += bw
                    if p_title is not None:
                        scores_arr[p_title] += tw
                        if is_specific:
                            specs_arr[p_title] += tw

                kw_scores_list: list[float] = scores_arr.tolist()
                kw_specs_list: list[float] = specs_arr.tolist()
                for cidx in candidate_indices:
                    score = kw_scores_list[cidx]
                    kw_score_map[cidx] = score
                    specific_kw_map[cidx] = kw_specs_list[cidx]
                    if score > 0.0:
                        kw_scored.append((-score, chunks[cidx].chunk_id_str, cidx))

        if mode in ("hybrid", "vector_only") and query_has_vector:
            group = (
                snapshot.embedding_groups.get(int(query_unit_vec.size))
                if query_unit_vec is not None
                else None
            )
            all_active_in_group = False
            scored_group_indices: set[int] = set()

            if group is not None and query_unit_vec is not None:
                q_unit = query_unit_vec
                group_cidxs = group.chunk_indices
                group_id_strs = group.chunk_id_strs
                if all_chunks_active:
                    scores_list: list[float] = (group.matrix @ q_unit).tolist()
                    all_active_in_group = len(group_cidxs) == total_docs
                    if all_active_in_group:
                        vec_scored = [
                            (-vec_val, cid_str, cidx)
                            for cidx, cid_str, vec_val in zip(
                                group_cidxs, group_id_strs, scores_list, strict=True
                            )
                        ]
                        vec_score_map = dict(zip(group_cidxs, scores_list, strict=True))
                    else:
                        for cidx, cid_str, vec_val in zip(
                            group_cidxs, group_id_strs, scores_list, strict=True
                        ):
                            vec_score_map[cidx] = vec_val
                            vec_scored.append((-vec_val, cid_str, cidx))
                            scored_group_indices.add(cidx)
                else:
                    assert active_flags is not None
                    active_rows = [
                        row_i for row_i, cidx in enumerate(group_cidxs) if active_flags[cidx]
                    ]
                    if active_rows:
                        if len(active_rows) * 2 >= len(group_cidxs):
                            all_scores: list[float] = (group.matrix @ q_unit).tolist()
                            for row_i in active_rows:
                                cidx = group_cidxs[row_i]
                                vec_val = all_scores[row_i]
                                vec_score_map[cidx] = vec_val
                                vec_scored.append((-vec_val, group_id_strs[row_i], cidx))
                                scored_group_indices.add(cidx)
                        else:
                            sub_scores: list[float] = (group.matrix[active_rows] @ q_unit).tolist()
                            for row_i, vec_val in zip(active_rows, sub_scores, strict=True):
                                cidx = group_cidxs[row_i]
                                vec_score_map[cidx] = vec_val
                                vec_scored.append((-vec_val, group_id_strs[row_i], cidx))
                                scored_group_indices.add(cidx)
                        all_active_in_group = len(scored_group_indices) == total_docs

            # Match exact original semantics: active chunks with non-empty embedding of
            # mismatched dimension or zero-norm query still score 0.0 in vec_scored.
            if not all_active_in_group:
                for cidx, chunk in enumerate(chunks):
                    if not chunk.has_embedding or cidx in scored_group_indices:
                        continue
                    if active_flags is not None and not active_flags[cidx]:
                        continue
                    vec_score_map[cidx] = 0.0
                    vec_scored.append((0.0, chunk.chunk_id_str, cidx))

        kw_scored.sort()
        if kw_scored:
            top_kw = -kw_scored[0][0]
            neg_cutoff = -(top_kw * 0.35)
            kw_scored = [item for item in kw_scored if item[0] <= neg_cutoff]
        vec_scored.sort()

        kw_ranks: dict[int, int] = {
            cidx: rank for rank, (_, _, cidx) in enumerate(kw_scored[:k], start=1)
        }
        vec_ranks: dict[int, int] = {
            cidx: rank for rank, (_, _, cidx) in enumerate(vec_scored[:k], start=1)
        }

        candidate_cidxs = set(kw_ranks.keys()) | set(vec_ranks.keys())
        ranked_hits: list[tuple[float, str, SearchHit]] = []
        for cidx in candidate_cidxs:
            chunk = chunks[cidx]
            kr = kw_ranks.get(cidx)
            vr = vec_ranks.get(cidx)
            rrf = (1.0 / (RRF_K0 + kr) if kr is not None else 0.0) + (
                1.0 / (RRF_K0 + vr) if vr is not None else 0.0
            )
            if (
                kr is not None
                and kr <= 2
                and specific_kw_map.get(cidx, 0.0) >= _LEXICAL_ANCHOR_MIN_SCORE
            ):
                rrf += 1.0 / (RRF_K0 + kr)
            ranked_hits.append(
                (
                    -rrf,
                    chunk.chunk_id_str,
                    SearchHit(
                        chunk_id=chunk.chunk_id,
                        entry_id=chunk.entry_id,
                        version_id=chunk.version_id,
                        rrf_score=rrf,
                        keyword_score=kw_score_map.get(cidx, 0.0),
                        vector_score=vec_score_map.get(cidx, 0.0),
                        keyword_rank=kr,
                        vector_rank=vr,
                    ),
                )
            )

        ranked_hits.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in ranked_hits[:k]]

    def read(
        self,
        db: Session,
        chunk_ids: list[uuid.UUID],
        scope: ReadScope,
        *,
        now: dt.datetime | None = None,
    ) -> list[Evidence]:
        if not chunk_ids or not scope.allowed_visibility:
            return []

        snapshot = self.get_snapshot(db)
        current_now = now if now is not None else utcnow()
        allowed_vis = scope.allowed_visibility
        scene_filter = scope.scene_filter
        chunks_by_id = snapshot.chunks_by_id

        evidences: list[Evidence] = []
        seen: set[uuid.UUID] = set()
        for cid in chunk_ids:
            if cid in seen:
                continue
            seen.add(cid)
            chunk = chunks_by_id.get(cid)
            if chunk is None:
                continue
            if chunk.visibility not in allowed_vis:
                continue
            if scene_filter is not None and chunk.scene != scene_filter:
                continue
            if chunk.valid_until_utc is not None and chunk.valid_until_utc < current_now:
                continue

            if chunk.safe_table_payload is None:
                evidences.append(chunk.evidence_template)
            else:
                tpl = chunk.evidence_template
                evidences.append(
                    Evidence(
                        entry_id=tpl.entry_id,
                        version_id=tpl.version_id,
                        chunk_id=tpl.chunk_id,
                        chunk_text=tpl.chunk_text,
                        locator=tpl.locator,
                        table_payload=_clone_table_payload(chunk.safe_table_payload),
                        source_title=tpl.source_title,
                        publisher_unit=tpl.publisher_unit,
                        source_published_at=tpl.source_published_at,
                        valid_until=tpl.valid_until,
                        source_url=tpl.source_url,
                    )
                )

        return evidences

    def find_matching_entries(
        self,
        db: Session,
        query: str,
        scope: ReadScope,
        *,
        limit: int = 5,
        now: dt.datetime | None = None,
    ) -> list[tuple[EntryView, EntryVersion]]:
        if not scope.allowed_visibility or limit <= 0:
            return []

        query_features = _get_cached_query_tokens(query)
        query_tokens = query_features.raw_meaningful
        if not query_tokens:
            return []

        snapshot = self.get_snapshot(db)
        entries = snapshot.entries
        num_entries = len(entries)
        if num_entries == 0:
            return []

        current_now = now if now is not None else utcnow()
        allowed_vis = scope.allowed_visibility
        scene_filter = scope.scene_filter

        all_entries_active = (
            snapshot.entry_visibilities_present <= allowed_vis
            and (scene_filter is None or snapshot.entry_scenes_present == {scene_filter})
            and (
                snapshot.min_entry_valid_until_utc is None
                or snapshot.min_entry_valid_until_utc >= current_now
            )
        )

        active_flags: bytearray | None = None
        if all_entries_active:
            total_docs = num_entries
        else:
            active_flags = bytearray(num_entries)
            total_docs = 0
            for idx, entry in enumerate(entries):
                if entry.visibility not in allowed_vis:
                    continue
                if scene_filter is not None and entry.scene != scene_filter:
                    continue
                if entry.valid_until_utc is not None and entry.valid_until_utc < current_now:
                    continue
                active_flags[idx] = 1
                total_docs += 1

        if total_docs == 0:
            return []

        anchor_tokens = query_features.raw_anchor_tokens

        candidate_indices: set[int] = set()
        entry_postings = snapshot.entry_postings
        if all_entries_active:
            for tok in anchor_tokens:
                posting = entry_postings.get(tok)
                if posting:
                    candidate_indices.update(posting)
        else:
            assert active_flags is not None
            for tok in anchor_tokens:
                posting = entry_postings.get(tok)
                if posting:
                    for eidx in posting:
                        if active_flags[eidx]:
                            candidate_indices.add(eidx)

        if not candidate_indices:
            return []

        token_weights: dict[str, tuple[float, float]] = {}
        if total_docs >= 2:
            numerator = total_docs + 1.0
            if all_entries_active:
                for tok, body_w, title_w, use_idf, _ in query_features.raw_token_specs:
                    if use_idf:
                        posting = entry_postings.get(tok)
                        if posting:
                            idf = math.log(numerator / (len(posting) + 1.0)) + 0.5
                            token_weights[tok] = (body_w * idf, title_w * idf)
                        else:
                            token_weights[tok] = (body_w, title_w)
                    else:
                        token_weights[tok] = (body_w, title_w)
            else:
                assert active_flags is not None
                for tok, body_w, title_w, use_idf, _ in query_features.raw_token_specs:
                    if use_idf:
                        posting = entry_postings.get(tok)
                        if posting:
                            count = 0
                            for eidx in posting:
                                if active_flags[eidx]:
                                    count += 1
                            if count > 0:
                                idf = math.log(numerator / (count + 1.0)) + 0.5
                                token_weights[tok] = (body_w * idf, title_w * idf)
                                continue
                        token_weights[tok] = (body_w, title_w)
                    else:
                        token_weights[tok] = (body_w, title_w)
        else:
            for tok, body_w, title_w, _, _ in query_features.raw_token_specs:
                token_weights[tok] = (body_w, title_w)

        scored: list[tuple[float, str, IndexedPublishedEntry]] = []
        for eidx in candidate_indices:
            entry = entries[eidx]
            score = 0.0
            for tok in query_tokens & entry.entry_match_tokens:
                score += token_weights[tok][0]
            if entry.raw_title:
                for tok in query_tokens & entry.title_tokens:
                    score += token_weights[tok][1]
            if score >= 3.0:
                scored.append((score, entry.entry_id_str, entry))

        if not scored:
            return []

        scored.sort(key=lambda item: (-item[0], item[1]))
        top_entries = [entry for _, _, entry in scored[:limit]]

        versions_by_id: dict[uuid.UUID, EntryVersion] = {}
        if len(top_entries) == 1:
            ver = db.get(EntryVersion, top_entries[0].version_id)
            if ver is not None:
                versions_by_id[ver.id] = ver
        else:
            version_ids = [entry.version_id for entry in top_entries]
            for ver in db.scalars(
                select(EntryVersion).where(EntryVersion.id.in_(version_ids))
            ).all():
                versions_by_id[ver.id] = ver

        return [
            (entry.entry_view, versions_by_id[entry.version_id])
            for entry in top_entries
            if entry.version_id in versions_by_id
        ]

    def find_expired_entries(
        self,
        db: Session,
        query: str,
        scope: ReadScope,
        *,
        limit: int = 3,
        now: dt.datetime | None = None,
    ) -> list[tuple[KnowledgeEntry, EntryVersion]]:
        if not scope.allowed_visibility or limit <= 0:
            return []

        query_features = _get_cached_query_tokens(query)
        query_tokens = query_features.meaningful
        if not query_tokens:
            return []

        snapshot = self.get_snapshot(db)
        if not snapshot.expired_candidates:
            return []

        current_now = now if now is not None else utcnow()
        allowed_vis = scope.allowed_visibility
        scene_filter = scope.scene_filter

        matched: list[tuple[float, str, IndexedExpiredCandidate]] = []
        for cand in snapshot.expired_candidates:
            if cand.visibility not in allowed_vis:
                continue
            if scene_filter is not None and cand.scene != scene_filter:
                continue
            is_expired = cand.publish_status == "expired" or (
                cand.publish_status == "published"
                and cand.valid_until_utc is not None
                and cand.valid_until_utc < current_now
            )
            if not is_expired:
                continue

            score, _ = _score_keyword_components(
                query_tokens,
                cand.raw_title,
                title=cand.raw_title,
                idf_map=None,
                target_tokens=cand.title_tokens,
                title_tokens=cand.title_tokens,
            )
            if score >= 3.0:
                matched.append((score, cand.entry_id_str, cand))

        if not matched:
            return []

        matched.sort(key=lambda item: (-item[0], item[1]))
        top_cands = [cand for _, _, cand in matched[:limit]]

        entries_by_id: dict[uuid.UUID, KnowledgeEntry] = {}
        versions_by_id: dict[uuid.UUID, EntryVersion] = {}
        if len(top_cands) == 1:
            e_obj = db.get(KnowledgeEntry, top_cands[0].entry_id)
            v_obj = db.get(EntryVersion, top_cands[0].version_id)
            if e_obj is not None:
                entries_by_id[e_obj.id] = e_obj
            if v_obj is not None:
                versions_by_id[v_obj.id] = v_obj
        else:
            entry_ids = [cand.entry_id for cand in top_cands]
            version_ids = [cand.version_id for cand in top_cands]
            for e_obj in db.scalars(
                select(KnowledgeEntry).where(KnowledgeEntry.id.in_(entry_ids))
            ).all():
                entries_by_id[e_obj.id] = e_obj
            for v_obj in db.scalars(
                select(EntryVersion).where(EntryVersion.id.in_(version_ids))
            ).all():
                versions_by_id[v_obj.id] = v_obj

        return [
            (entries_by_id[cand.entry_id], versions_by_id[cand.version_id])
            for cand in top_cands
            if cand.entry_id in entries_by_id and cand.version_id in versions_by_id
        ]

    def lookup_help_channel(
        self,
        db: Session,
        scope: ReadScope,
        *,
        now: dt.datetime | None = None,
    ) -> str | None:
        if not scope.allowed_visibility:
            return None

        snapshot = self.get_snapshot(db)
        if not snapshot.help_channel_entries:
            return None

        current_now = now if now is not None else utcnow()
        allowed_vis = scope.allowed_visibility
        for entry in snapshot.help_channel_entries:
            if entry.visibility not in allowed_vis:
                continue
            if entry.valid_until_utc is not None and entry.valid_until_utc < current_now:
                continue
            return str(entry.source_url)
        return None


RAM_HYBRID_INDEX = RAMHybridIndex()


def get_ram_hybrid_index() -> RAMHybridIndex:
    return RAM_HYBRID_INDEX


def invalidate_ram_hybrid_index(bind: Engine | Connection | None = None) -> None:
    """Explicitly invalidate the RAMHybridIndex cache globally or for one Engine."""
    RAM_HYBRID_INDEX.invalidate(bind)
