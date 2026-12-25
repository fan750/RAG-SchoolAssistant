"""DES-03 read-only query, RRF hybrid search, and BR-09 pending-field isolation service."""

from __future__ import annotations

import datetime as dt
import math
import re
import uuid
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.external_gateways.interfaces import ModelGateway
from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.ingest.service import extract_public_structured_fields
from app.modules.knowledge.publish.chunker import tokenize_for_search
from app.modules.knowledge.publish.domain import EntryView, Evidence, ReadScope, SearchHit
from app.persistence.models import DocumentChunk, EntryVersion, KnowledgeEntry, utcnow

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
    forbidden_values: list[str],
    confirmed_non_pending_values: list[str],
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
    forbidden_values: list[str],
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


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_l = math.sqrt(sum(a * a for a in left))
    norm_r = math.sqrt(sum(b * b for b in right))
    if norm_l <= 0.0 or norm_r <= 0.0:
        return 0.0
    return dot / (norm_l * norm_r)


def _raw_meaningful_tokens(text: str) -> set[str]:
    return {t for t in tokenize_for_search(text) if t not in _QUERY_STOPWORDS}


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


def _is_boilerplate_token(tok: str) -> bool:
    if tok in _DOMAIN_BOILERPLATE_TOKENS:
        return True
    # Catch cross-boundary 2-char bigrams formed purely by adjacent boilerplate words
    # (e.g. "学公" inside "同济大学公告").
    return len(tok) == 2 and all(ch in _DOMAIN_BOILERPLATE_CHARS for ch in tok)


def _has_specific_query_tokens(query_tokens: set[str]) -> bool:
    return any(
        len(tok) >= 2 and not _is_boilerplate_token(tok) and tok not in _FACET_EXPANSION_TOKENS
        for tok in query_tokens
    )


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
    query_tokens: set[str],
    target_text: str,
    title: str = "",
    *,
    idf_map: dict[str, float] | None = None,
    target_tokens: set[str] | None = None,
    title_tokens: set[str] | None = None,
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
    query_tokens: set[str],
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


class KnowledgeReadService:
    """DES-03 read-only query interface enforcing #74 §2.2 visibility & BR-09 isolation."""

    def __init__(
        self,
        db: Session,
        model_gateway: ModelGateway | None = None,
        embedding_dim: int = 1536,
    ) -> None:
        self._db = db
        self._model_gateway: ModelGateway = model_gateway or MockModelGateway(embedding_dim)

    def _collect_forbidden_values(
        self,
        entry: KnowledgeEntry,
        current_version: EntryVersion,
    ) -> tuple[list[str], list[str]]:
        pending_set = frozenset(entry.pending_fields or [])
        if not pending_set:
            return [], []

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

        pending_versions = self._db.scalars(
            select(EntryVersion).where(
                EntryVersion.entry_id == entry.id,
                EntryVersion.id != current_version.id,
                EntryVersion.review_status == "pending",
            )
        ).all()
        for pending_ver in pending_versions:
            pending_public = extract_public_structured_fields(pending_ver.structured_fields)
            for key in pending_set:
                val = pending_public.get(key)
                if isinstance(val, str) and val.strip() and val.strip() not in forbidden:
                    forbidden.append(val.strip())

        return forbidden, confirmed_other

    def current(self, entry_id: uuid.UUID, scope: ReadScope) -> EntryView | None:
        """Return current published EntryView if visible and non-expired under ReadScope."""
        now = utcnow()
        row = self._db.execute(
            select(KnowledgeEntry, EntryVersion)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .where(
                KnowledgeEntry.id == entry_id,
                KnowledgeEntry.publish_status == "published",
                KnowledgeEntry.current_version_id.is_not(None),
                EntryVersion.review_status == "approved",
                EntryVersion.index_status == "indexed",
            )
        ).first()
        if row is None:
            return None

        entry, version = row
        if entry.visibility not in scope.allowed_visibility:
            return None
        if scope.scene_filter is not None and entry.scene != scope.scene_filter:
            return None
        if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
            return None

        return EntryView(
            entry_id=entry.id,
            current_version_id=version.id,
            scene=entry.scene,
            valid_until=entry.valid_until,
            pending_fields=frozenset(entry.pending_fields or []),
            source_url=entry.source_url,
        )

    def search(
        self,
        query: str,
        scope: ReadScope,
        k: int = 20,
        mode: Literal["hybrid", "keyword_only", "vector_only"] = "hybrid",
    ) -> list[SearchHit]:
        """Hybrid RRF search (1 / (60 + rank)) strictly over published current versions."""
        if not scope.allowed_visibility or k <= 0:
            return []

        now = utcnow()
        stmt = (
            select(KnowledgeEntry, EntryVersion, DocumentChunk)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .join(DocumentChunk, DocumentChunk.version_id == EntryVersion.id)
            .where(
                KnowledgeEntry.publish_status == "published",
                KnowledgeEntry.current_version_id.is_not(None),
                KnowledgeEntry.visibility.in_(list(scope.allowed_visibility)),
                EntryVersion.review_status == "approved",
                EntryVersion.index_status == "indexed",
                or_(KnowledgeEntry.valid_until.is_(None), KnowledgeEntry.valid_until >= now),
            )
        )
        if scope.scene_filter is not None:
            stmt = stmt.where(KnowledgeEntry.scene == scope.scene_filter)

        rows = self._db.execute(stmt).all()
        if not rows:
            return []

        query_tokens = _expand_query_tokens(query)
        query_vector: list[float] | None = None
        if mode in ("hybrid", "vector_only"):
            try:
                vectors = self._model_gateway.embed_texts([query])
                if vectors:
                    query_vector = [float(x) for x in vectors[0]]
            except Exception:
                query_vector = None

        forbidden_cache: dict[uuid.UUID, tuple[list[str], list[str]]] = {}
        prepared: list[
            tuple[
                KnowledgeEntry,
                EntryVersion,
                DocumentChunk,
                str,
                set[str],
                set[str],
            ]
        ] = []
        row_map: dict[uuid.UUID, tuple[KnowledgeEntry, EntryVersion, DocumentChunk]] = {}

        for entry, version, chunk in rows:
            if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
                continue
            pending_set = frozenset(entry.pending_fields or [])
            if entry.id not in forbidden_cache:
                forbidden_cache[entry.id] = self._collect_forbidden_values(entry, version)
            forbidden_vals, confirmed_other = forbidden_cache[entry.id]

            safe_text = _strip_pending_fields_from_text(
                chunk.chunk_text,
                pending_set,
                forbidden_vals,
                confirmed_other,
            )
            if not safe_text:
                continue

            row_map[chunk.id] = (entry, version, chunk)
            body_tokens = _raw_meaningful_tokens(safe_text)
            title_tokens = _raw_meaningful_tokens(version.title)
            prepared.append((entry, version, chunk, safe_text, body_tokens, title_tokens))

        if not prepared:
            return []

        idf_map = _compute_idf_map(
            [body_tokens | title_tokens for _, _, _, _, body_tokens, title_tokens in prepared]
        )

        kw_scored: list[tuple[float, str, uuid.UUID]] = []
        vec_scored: list[tuple[float, str, uuid.UUID]] = []
        kw_score_map: dict[uuid.UUID, float] = {}
        specific_kw_map: dict[uuid.UUID, float] = {}
        vec_score_map: dict[uuid.UUID, float] = {}

        for _entry, version, chunk, safe_text, body_tokens, title_tokens in prepared:
            if mode in ("hybrid", "keyword_only"):
                kw_val, specific_val = _score_keyword_components(
                    query_tokens,
                    safe_text,
                    title=version.title,
                    idf_map=idf_map,
                    target_tokens=body_tokens,
                    title_tokens=title_tokens,
                )
                kw_score_map[chunk.id] = kw_val
                specific_kw_map[chunk.id] = specific_val
                if kw_val > 0.0:
                    kw_scored.append((kw_val, str(chunk.id), chunk.id))

            if mode in ("hybrid", "vector_only") and query_vector is not None and chunk.embedding:
                vec_val = _cosine_similarity(query_vector, [float(x) for x in chunk.embedding])
                vec_score_map[chunk.id] = vec_val
                vec_scored.append((vec_val, str(chunk.id), chunk.id))

        kw_scored.sort(key=lambda item: (-item[0], item[1]))
        if kw_scored:
            top_kw = kw_scored[0][0]
            kw_scored = [item for item in kw_scored if item[0] >= top_kw * 0.35]
        vec_scored.sort(key=lambda item: (-item[0], item[1]))

        kw_ranks: dict[uuid.UUID, int] = {
            chunk_id: rank for rank, (_, _, chunk_id) in enumerate(kw_scored[:k], start=1)
        }
        vec_ranks: dict[uuid.UUID, int] = {
            chunk_id: rank for rank, (_, _, chunk_id) in enumerate(vec_scored[:k], start=1)
        }

        candidate_ids = set(kw_ranks.keys()) | set(vec_ranks.keys())
        hits: list[SearchHit] = []
        for chunk_id in candidate_ids:
            entry, version, _ = row_map[chunk_id]
            kr = kw_ranks.get(chunk_id)
            vr = vec_ranks.get(chunk_id)
            rrf = (1.0 / (RRF_K0 + kr) if kr is not None else 0.0) + (
                1.0 / (RRF_K0 + vr) if vr is not None else 0.0
            )
            # Strong exact lexical anchor boost prevents random mock vectors from evicting
            # top-2 non-boilerplate lexical hits out of the candidate read window.
            if (
                kr is not None
                and kr <= 2
                and specific_kw_map.get(chunk_id, 0.0) >= _LEXICAL_ANCHOR_MIN_SCORE
            ):
                rrf += 1.0 / (RRF_K0 + kr)
            hits.append(
                SearchHit(
                    chunk_id=chunk_id,
                    entry_id=entry.id,
                    version_id=version.id,
                    rrf_score=rrf,
                    keyword_score=kw_score_map.get(chunk_id, 0.0),
                    vector_score=vec_score_map.get(chunk_id, 0.0),
                    keyword_rank=kr,
                    vector_rank=vr,
                )
            )

        hits.sort(key=lambda h: (-h.rrf_score, str(h.chunk_id)))
        return hits[:k]

    def read(self, chunk_ids: list[uuid.UUID], scope: ReadScope) -> list[Evidence]:
        """Re-validate chunk visibility/status and return BR-09-filtered Evidence objects."""
        if not chunk_ids or not scope.allowed_visibility:
            return []

        now = utcnow()
        rows = self._db.execute(
            select(KnowledgeEntry, EntryVersion, DocumentChunk)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .join(DocumentChunk, DocumentChunk.version_id == EntryVersion.id)
            .where(
                DocumentChunk.id.in_(chunk_ids),
                KnowledgeEntry.publish_status == "published",
                KnowledgeEntry.current_version_id.is_not(None),
                KnowledgeEntry.visibility.in_(list(scope.allowed_visibility)),
                EntryVersion.review_status == "approved",
                EntryVersion.index_status == "indexed",
            )
        ).all()

        by_chunk_id: dict[uuid.UUID, tuple[KnowledgeEntry, EntryVersion, DocumentChunk]] = {
            chunk.id: (entry, version, chunk) for entry, version, chunk in rows
        }

        evidences: list[Evidence] = []
        forbidden_cache: dict[uuid.UUID, tuple[list[str], list[str]]] = {}
        seen: set[uuid.UUID] = set()

        for cid in chunk_ids:
            if cid in seen:
                continue
            seen.add(cid)
            record = by_chunk_id.get(cid)
            if record is None:
                continue
            entry, version, chunk = record
            if scope.scene_filter is not None and entry.scene != scope.scene_filter:
                continue
            if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
                continue

            pending_set = frozenset(entry.pending_fields or [])
            if entry.id not in forbidden_cache:
                forbidden_cache[entry.id] = self._collect_forbidden_values(entry, version)
            forbidden_vals, confirmed_other = forbidden_cache[entry.id]

            safe_text = _strip_pending_fields_from_text(
                chunk.chunk_text,
                pending_set,
                forbidden_vals,
                confirmed_other,
            )
            if not safe_text:
                continue

            safe_title = version.title
            if pending_set and any(
                _contains_forbidden_value(safe_title, val) for val in forbidden_vals
            ):
                cleaned_title = _strip_pending_fields_from_text(
                    safe_title, pending_set, forbidden_vals, confirmed_other
                )
                safe_title = cleaned_title or "校园公告"

            safe_table = _sanitize_table_payload(chunk.table_payload, pending_set, forbidden_vals)
            evidences.append(
                Evidence(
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
            )

        return evidences

    def find_matching_entries(
        self,
        query: str,
        scope: ReadScope,
        limit: int = 5,
    ) -> list[tuple[EntryView, EntryVersion]]:
        """Locate published entries matching query tokens (including pending_fields entries)."""
        if not scope.allowed_visibility:
            return []

        now = utcnow()
        stmt = (
            select(KnowledgeEntry, EntryVersion)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .where(
                KnowledgeEntry.publish_status == "published",
                KnowledgeEntry.current_version_id.is_not(None),
                KnowledgeEntry.visibility.in_(list(scope.allowed_visibility)),
                EntryVersion.review_status == "approved",
                EntryVersion.index_status == "indexed",
            )
        )
        if scope.scene_filter is not None:
            stmt = stmt.where(KnowledgeEntry.scene == scope.scene_filter)

        rows = self._db.execute(stmt).all()
        query_tokens = _raw_meaningful_tokens(query)
        prepared_entries: list[
            tuple[KnowledgeEntry, EntryVersion, frozenset[str], str, set[str], set[str]]
        ] = []

        for entry, version in rows:
            if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
                continue
            pending_set = frozenset(entry.pending_fields or [])
            public_fields = extract_public_structured_fields(version.structured_fields)
            non_pending_text = " ".join(
                str(v)
                for k, v in public_fields.items()
                if k not in pending_set and isinstance(v, str)
            )
            combined_text = f"{version.title} {non_pending_text}".strip()
            prepared_entries.append(
                (
                    entry,
                    version,
                    pending_set,
                    combined_text,
                    _raw_meaningful_tokens(combined_text),
                    _raw_meaningful_tokens(version.title),
                )
            )

        entry_idf = _compute_idf_map([toks for _, _, _, _, toks, _ in prepared_entries])
        scored: list[tuple[float, str, EntryView, EntryVersion]] = []
        for entry, version, pending_set, combined_text, body_toks, title_toks in prepared_entries:
            score, _ = _score_keyword_components(
                query_tokens,
                combined_text,
                title=version.title,
                idf_map=entry_idf,
                target_tokens=body_toks,
                title_tokens=title_toks,
            )
            if score >= 3.0:
                view = EntryView(
                    entry_id=entry.id,
                    current_version_id=version.id,
                    scene=entry.scene,
                    valid_until=entry.valid_until,
                    pending_fields=pending_set,
                    source_url=entry.source_url,
                )
                scored.append((score, str(entry.id), view, version))

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [(view, version) for _, _, view, version in scored[:limit]]

    def find_expired_entries(
        self,
        query: str,
        scope: ReadScope,
        limit: int = 3,
    ) -> list[tuple[KnowledgeEntry, EntryVersion]]:
        """Locate expired entries visible to scope solely for archived expired_notices."""
        if not scope.allowed_visibility:
            return []

        now = utcnow()
        stmt = (
            select(KnowledgeEntry, EntryVersion)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .where(
                KnowledgeEntry.current_version_id.is_not(None),
                KnowledgeEntry.visibility.in_(list(scope.allowed_visibility)),
                EntryVersion.review_status == "approved",
            )
        )
        if scope.scene_filter is not None:
            stmt = stmt.where(KnowledgeEntry.scene == scope.scene_filter)

        rows = self._db.execute(stmt).all()
        query_tokens = _meaningful_tokens(query)
        matched: list[tuple[float, KnowledgeEntry, EntryVersion]] = []
        for entry, version in rows:
            is_expired = entry.publish_status == "expired" or (
                entry.publish_status == "published"
                and entry.valid_until is not None
                and _as_utc(entry.valid_until) < now
            )
            if not is_expired:
                continue
            score = _keyword_relevance(query_tokens, version.title, title=version.title)
            if score >= 3.0:
                matched.append((score, entry, version))

        matched.sort(key=lambda item: (-item[0], str(item[1].id)))
        return [(entry, version) for _, entry, version in matched[:limit]]

    def lookup_help_channel(self, scope: ReadScope) -> str | None:
        """Look up a published official help-channel URL; return None if unconfigured."""
        if not scope.allowed_visibility:
            return None

        now = utcnow()
        rows = self._db.execute(
            select(KnowledgeEntry, EntryVersion)
            .join(
                EntryVersion,
                (EntryVersion.id == KnowledgeEntry.current_version_id)
                & (EntryVersion.entry_id == KnowledgeEntry.id),
            )
            .where(
                KnowledgeEntry.publish_status == "published",
                KnowledgeEntry.scene == "guide",
                KnowledgeEntry.current_version_id.is_not(None),
                KnowledgeEntry.visibility.in_(list(scope.allowed_visibility)),
                EntryVersion.review_status == "approved",
                EntryVersion.index_status == "indexed",
            )
        ).all()

        for entry, version in rows:
            if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
                continue
            fields = version.structured_fields or {}
            if (
                fields.get("is_help_channel") is True
                or "help" in entry.source_url.lower()
                or "求助" in version.title
            ):
                return str(entry.source_url)
        return None

    @staticmethod
    def resolve_source_status(
        entry: KnowledgeEntry,
    ) -> Literal["published", "pending_change", "expired", "withdrawn"]:
        if entry.publish_status == "withdrawn":
            return "withdrawn"
        if entry.publish_status == "expired" or (
            entry.valid_until is not None and _as_utc(entry.valid_until) < utcnow()
        ):
            return "expired"
        if entry.pending_fields:
            return "pending_change"
        return "published"
