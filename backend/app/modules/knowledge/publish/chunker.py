"""Deterministic document chunker, table splitter, tokenizer, and embedding builder (DES-03)."""

from __future__ import annotations

import math
import re
from html.parser import HTMLParser
from typing import Any

from app.external_gateways.interfaces import ModelGateway
from app.external_gateways.mocks import MockModelGateway
from app.modules.knowledge.ingest.service import (
    extract_public_structured_fields,
    get_object_storage,
)
from app.modules.knowledge.publish.domain import ChunkDraft, EmbeddedChunk
from app.persistence.models import EntryVersion

_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
_HTML_BLOCK_TAG_RE = re.compile(
    r"<(?:p|div|table|tr|td|th|h[1-6]|li|br|html|body|section|article)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；;])\s*|\n+")
_WORD_OR_CJK_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+")

_FIELD_LABELS: dict[str, str] = {
    "time": "时间",
    "location": "地点",
    "registration": "报名方式",
    "speaker": "主讲人",
    "organizer": "主办单位",
    "deadline": "截止时间",
    "service_hours": "服务时间",
}


class IndexingError(RuntimeError):
    """Raised when embedding generation or chunk validation fails."""


def tokenize_for_search(text: str) -> list[str]:
    """Produce deterministic, tsvector-safe tokens (words + CJK bigrams & unigrams)."""
    tokens: list[str] = []
    seen_runs = _WORD_OR_CJK_RE.findall(text.lower())
    for run in seen_runs:
        if run.isascii():
            tokens.append(run)
        else:
            if len(run) <= 4:
                tokens.append(run)
            for idx in range(len(run)):
                tokens.append(run[idx])
                if idx + 1 < len(run):
                    tokens.append(run[idx : idx + 2])
    return tokens


def build_search_tsv(text: str) -> str:
    """Build a PostgreSQL tsvector-compatible and SQLite-searchable token string."""
    unique_tokens: list[str] = []
    seen: set[str] = set()
    for token in tokenize_for_search(text):
        cleaned = re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", token)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_tokens.append(cleaned)
    return " ".join(unique_tokens)


class _SimpleHtmlExtractor(HTMLParser):
    """Lightweight stdlib HTML-to-blocks converter preserving paragraphs and tables."""

    def __init__(self) -> None:
        super().__init__()
        self._blocks: list[str] = []
        self._current_text: list[str] = []
        self._in_table = False
        self._table_rows: list[list[str]] = []
        self._current_row: list[str] = []
        self._current_cell: list[str] = []
        self._in_cell = False
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        _ = attrs
        lower = tag.lower()
        if lower in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if lower == "table":
            self._flush_text()
            self._in_table = True
            self._table_rows = []
        elif lower == "tr" and self._in_table:
            self._current_row = []
        elif lower in ("td", "th") and self._in_table:
            self._in_cell = True
            self._current_cell = []
        elif lower in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br"):
            self._flush_text()

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if lower in ("td", "th") and self._in_cell:
            self._current_row.append("".join(self._current_cell).strip())
            self._current_cell = []
            self._in_cell = False
        elif lower == "tr" and self._in_table:
            if any(cell for cell in self._current_row):
                self._table_rows.append(self._current_row)
            self._current_row = []
        elif lower == "table" and self._in_table:
            if len(self._table_rows) >= 2:
                headers = self._table_rows[0]
                lines = [
                    "| " + " | ".join(headers) + " |",
                    "| " + " | ".join("---" for _ in headers) + " |",
                ]
                for row in self._table_rows[1:]:
                    padded = row + [""] * max(0, len(headers) - len(row))
                    lines.append("| " + " | ".join(padded[: len(headers)]) + " |")
                self._blocks.append("\n".join(lines))
            elif len(self._table_rows) == 1:
                self._blocks.append(" ".join(self._table_rows[0]))
            self._in_table = False
            self._table_rows = []
        elif lower in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li"):
            self._flush_text()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_cell:
            self._current_cell.append(data)
        else:
            self._current_text.append(data)

    def _flush_text(self) -> None:
        text = " ".join("".join(self._current_text).split()).strip()
        if text:
            self._blocks.append(text)
        self._current_text = []

    def render(self) -> str:
        self._flush_text()
        return "\n\n".join(self._blocks)


def _html_to_markdown_text(raw: str) -> str:
    parser = _SimpleHtmlExtractor()
    parser.feed(raw)
    parser.close()
    return parser.render()


def _parse_pipe_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _split_long_paragraph(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
    if not sentences:
        return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]

    parts: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                parts.append(current)
                current = ""
            for i in range(0, len(sentence), max_chars):
                parts.append(sentence[i : i + max_chars])
            continue
        candidate = f"{current}{sentence}" if not current else f"{current} {sentence}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            parts.append(current)
            current = sentence
    if current:
        parts.append(current)
    return parts


class ChunkBuilder:
    """Splits notice text, tables, and confirmed fields into deterministic chunks & embeddings."""

    def __init__(
        self,
        *,
        max_paragraph_chars: int = 500,
        max_table_rows_per_chunk: int = 5,
        embedding_dim: int = 1536,
    ) -> None:
        self.max_paragraph_chars = max_paragraph_chars
        self.max_table_rows_per_chunk = max_table_rows_per_chunk
        self.embedding_dim = embedding_dim

    def _resolve_raw_text(
        self,
        version: EntryVersion,
        raw_text: str | None,
        snapshot_uris: list[str] | None = None,
    ) -> tuple[str, str]:
        structured = version.structured_fields or {}
        media_type = str(structured.get("_media_type") or "text/plain")
        if raw_text is not None:
            return raw_text, media_type

        stored_text = structured.get("_raw_text")
        if isinstance(stored_text, str) and stored_text.strip():
            return stored_text, media_type

        if snapshot_uris:
            storage = get_object_storage()
            for uri in snapshot_uris:
                try:
                    decoded = storage.get_bytes(uri).decode("utf-8")
                    if decoded.strip():
                        return decoded, media_type
                except (KeyError, UnicodeDecodeError):
                    continue

        return "", media_type

    def _emit_table_chunks(
        self,
        headers: list[str],
        rows: list[list[str]],
        table_idx: int,
        drafts: list[ChunkDraft],
    ) -> None:
        if not headers:
            return
        if not rows:
            text = " | ".join(headers)
            drafts.append(
                ChunkDraft(
                    chunk_index=len(drafts),
                    chunk_text=text,
                    locator=f"表格第 {table_idx} 表表头",
                    table_payload={"headers": headers, "rows": []},
                )
            )
            return

        step = max(1, self.max_table_rows_per_chunk)
        for start in range(0, len(rows), step):
            batch_rows = rows[start : start + step]
            row_start = start + 1
            row_end = start + len(batch_rows)
            locator = (
                f"表格第 {table_idx} 表第 {row_start} 行"
                if row_start == row_end
                else f"表格第 {table_idx} 表第 {row_start}-{row_end} 行"
            )
            lines = [" | ".join(headers), *(" | ".join(r) for r in batch_rows)]
            drafts.append(
                ChunkDraft(
                    chunk_index=len(drafts),
                    chunk_text="\n".join(lines),
                    locator=locator,
                    table_payload={"headers": headers, "rows": batch_rows},
                )
            )

    def preview(
        self,
        version: EntryVersion,
        confirmed_fields: dict[str, Any] | None = None,
        raw_text: str | None = None,
        snapshot_uris: list[str] | None = None,
    ) -> list[ChunkDraft]:
        """Deterministically split version content into paragraph and table chunks."""
        resolved_text, _media_type = self._resolve_raw_text(version, raw_text, snapshot_uris)
        if _HTML_BLOCK_TAG_RE.search(resolved_text) is not None:
            normalized = _html_to_markdown_text(resolved_text)
        else:
            normalized = resolved_text.replace("\r\n", "\n").replace("\r", "\n")

        drafts: list[ChunkDraft] = []
        lines = normalized.split("\n")
        paragraph_no = 0
        table_idx = 0
        current_para_lines: list[str] = []
        pending_heading: str | None = None

        def _flush_paragraph() -> None:
            nonlocal paragraph_no, pending_heading
            if not current_para_lines:
                return
            joined = " ".join(line.strip() for line in current_para_lines if line.strip()).strip()
            current_para_lines.clear()
            if not joined:
                return
            if pending_heading:
                joined = f"{pending_heading}：{joined}"
                pending_heading = None
            paragraph_no += 1
            parts = _split_long_paragraph(joined, self.max_paragraph_chars)
            for idx, part in enumerate(parts, start=1):
                locator = (
                    f"正文第 {paragraph_no} 段"
                    if len(parts) == 1
                    else f"正文第 {paragraph_no} 段（第 {idx} 部分）"
                )
                drafts.append(
                    ChunkDraft(
                        chunk_index=len(drafts),
                        chunk_text=part,
                        locator=locator,
                        table_payload=None,
                    )
                )

        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if not stripped:
                _flush_paragraph()
                i += 1
                continue

            if (
                "|" in stripped
                and i + 1 < len(lines)
                and _TABLE_SEP_RE.match(lines[i + 1].strip()) is not None
            ):
                _flush_paragraph()
                headers = _parse_pipe_row(stripped)
                table_rows: list[list[str]] = []
                i += 2
                while i < len(lines) and "|" in lines[i].strip():
                    row = _parse_pipe_row(lines[i])
                    if any(cell for cell in row):
                        padded = row + [""] * max(0, len(headers) - len(row))
                        table_rows.append(padded[: len(headers)])
                    i += 1
                table_idx += 1
                self._emit_table_chunks(headers, table_rows, table_idx, drafts)
                continue

            if stripped.startswith("#"):
                _flush_paragraph()
                heading = stripped.lstrip("#").strip()
                if heading:
                    pending_heading = heading
                i += 1
                continue

            current_para_lines.append(stripped)
            i += 1

        _flush_paragraph()
        if pending_heading:
            paragraph_no += 1
            drafts.append(
                ChunkDraft(
                    chunk_index=len(drafts),
                    chunk_text=pending_heading,
                    locator=f"正文第 {paragraph_no} 段",
                    table_payload=None,
                )
            )

        # Optional structured tables attached under structured_fields["_tables"]
        raw_tables = (version.structured_fields or {}).get("_tables")
        if isinstance(raw_tables, list):
            for tbl in raw_tables:
                if isinstance(tbl, dict):
                    headers = [str(h) for h in tbl.get("headers", [])]
                    rows = [
                        [str(cell) for cell in row]
                        for row in tbl.get("rows", [])
                        if isinstance(row, list)
                    ]
                    if headers:
                        table_idx += 1
                        self._emit_table_chunks(headers, rows, table_idx, drafts)

        # Merge structured fields + confirmed fields so confirmed poster facts are always searchable
        merged_fields = extract_public_structured_fields(version.structured_fields)
        if confirmed_fields:
            for key, value in confirmed_fields.items():
                if not key.startswith("_"):
                    merged_fields[key] = value

        existing_corpus = "\n".join(d.chunk_text for d in drafts)
        missing_field_lines: list[str] = []
        for key, value in merged_fields.items():
            if isinstance(value, bool) or value is None:
                continue
            val_str = str(value).strip()
            if not val_str:
                continue
            if val_str not in existing_corpus:
                label = _FIELD_LABELS.get(key, key)
                missing_field_lines.append(f"{label}：{val_str}")

        if missing_field_lines:
            for line_text in missing_field_lines:
                drafts.append(
                    ChunkDraft(
                        chunk_index=len(drafts),
                        chunk_text=f"{version.title}，{line_text}",
                        locator="已确认结构化字段",
                        table_payload=None,
                    )
                )

        if not drafts:
            drafts.append(
                ChunkDraft(
                    chunk_index=0,
                    chunk_text=version.title,
                    locator="正文第 1 段",
                    table_payload=None,
                )
            )

        return drafts

    def build_with_embeddings(
        self,
        version: EntryVersion,
        gateway: ModelGateway | None = None,
        *,
        confirmed_fields: dict[str, Any] | None = None,
        raw_text: str | None = None,
        snapshot_uris: list[str] | None = None,
    ) -> list[EmbeddedChunk]:
        """Generate chunks, search_tsv tokens, and verified fixed-dim embeddings."""
        drafts = self.preview(
            version,
            confirmed_fields=confirmed_fields,
            raw_text=raw_text,
            snapshot_uris=snapshot_uris,
        )
        if not drafts:
            raise IndexingError("待索引内容为空，无法生成切片")

        for draft in drafts:
            if not draft.chunk_text.strip() or not draft.locator.strip():
                raise IndexingError("切片内容或定位为空，禁止切版")

        model = gateway or MockModelGateway(self.embedding_dim)
        texts = [draft.chunk_text for draft in drafts]
        try:
            vectors = model.embed_texts(texts)
        except Exception as exc:
            raise IndexingError(f"向量生成服务调用失败: {exc}") from exc

        if len(vectors) != len(drafts):
            raise IndexingError(
                f"向量数量与切片数量不一致: expected={len(drafts)}, got={len(vectors)}"
            )

        embedded: list[EmbeddedChunk] = []
        for draft, vec in zip(drafts, vectors, strict=True):
            if len(vec) != self.embedding_dim:
                raise IndexingError(
                    f"向量维度不合法: expected={self.embedding_dim}, got={len(vec)}"
                )
            if any(not math.isfinite(x) for x in vec):
                raise IndexingError("向量包含非法浮点数值")
            norm_sq = sum(x * x for x in vec)
            if norm_sq <= 0.0:
                raise IndexingError("向量范数为零，不允许入库")

            tsv_source = f"{version.title} {draft.chunk_text}"
            embedded.append(
                EmbeddedChunk(
                    chunk_index=draft.chunk_index,
                    chunk_text=draft.chunk_text,
                    locator=draft.locator,
                    table_payload=draft.table_payload,
                    search_tsv=build_search_tsv(tsv_source),
                    embedding=[float(x) for x in vec],
                )
            )

        return embedded
