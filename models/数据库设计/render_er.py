"""Render DatabaseER.puml as a fixed-layout SVG using only the Python standard library.

AI-assisted: v0.1 draft by Gemini 4 (Antigravity). Human review: 待团队评审签字.
See docs/04-设计规约/数据库设计-v0.1-草稿.md.
"""

from __future__ import annotations

import hashlib
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "DatabaseER.puml"
OUTPUT = ROOT / "DatabaseER.svg"
FONT = "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif"
WIDTH = 2400

GROUPS = [
    (
        "01",
        "账号与权限 DES-01",
        "4 个分析类 -> 5 张表（含 user_roles 多对多关联表）",
        "#7355A2",
        "#F3EFF9",
        ["users", "roles", "user_roles", "app_sessions", "audit_logs"],
    ),
    (
        "02",
        "知识采集与发布 DES-02 / DES-03",
        "9 个分析类 -> 10 张表（含 crawl_run_versions；pgvector + FTS 位于 document_chunks）",
        "#16816A",
        "#EAF6F1",
        [
            "crawl_sources",
            "crawl_runs",
            "crawl_run_versions",
            "import_tasks",
            "knowledge_entries",
            "entry_versions",
            "source_snapshots",
            "poster_extractions",
            "document_chunks",
            "review_records",
        ],
    ),
    (
        "03",
        "智能问答 DES-05 / DES-06",
        "7 个分析类 -> 8 张表（answer_citations 仅存 chunk_id 外键以消除传递依赖，满足 3NF）",
        "#2563A6",
        "#EDF4FD",
        [
            "qa_conversations",
            "qa_turns",
            "qa_answers",
            "answer_citations",
            "answer_feedbacks",
            "correction_reports",
            "correction_report_entries",
            "consultation_tickets",
        ],
    ),
    (
        "04",
        "活动服务 DES-07",
        "4 个分析类 -> 4 张表（campus_events 唯一关联 knowledge_entries 并同步有效期）",
        "#B46B27",
        "#FCF3E9",
        ["venues", "campus_events", "event_subscriptions", "subscription_notifications"],
    ),
    (
        "05",
        "运营与评测 DES-08",
        "4 个分析类 -> 5 张表（eval_cases 按题集版本不可变；daily_quality_metrics 为派生汇总投影）",
        "#A34D72",
        "#FAEFF4",
        ["daily_quality_metrics", "eval_cases", "eval_runs", "eval_run_results", "moderation_tickets"],
    ),
]


def parse_er(raw: str) -> tuple[dict[str, list[str]], list[tuple[str, str, str, str]]]:
    entities: dict[str, list[str]] = {}
    ent_re = re.compile(r'entity\s+"([^"]+)"\s+as\s+(\w+)\s*\{\n(.*?)\n\s*\}', re.S)
    for _, alias, body in ent_re.findall(raw):
        cols = []
        for line in body.splitlines():
            s = line.strip()
            if not s or s == "--":
                continue
            cols.append(s)
        entities[alias] = cols

    rels: list[tuple[str, str, str, str]] = []
    rel_re = re.compile(r'^\s*(\w+)\s+([|o}{]+--[|o}{]+)\s+(\w+)\s*:\s*(\S+)\s*$', re.M)
    for left, card, right, label in rel_re.findall(raw):
        rels.append((left, card, right, label))
    return entities, rels


def validate(entities: dict[str, list[str]], rels: list[tuple[str, str, str, str]]) -> None:
    placed = [name for _, _, _, _, _, names in GROUPS for name in names]
    if set(placed) != set(entities.keys()):
        missing = sorted(set(entities.keys()) - set(placed))
        extra = sorted(set(placed) - set(entities.keys()))
        raise ValueError(f"ER layout mismatch: missing={missing}, extra={extra}")
    for left, _, right, label in rels:
        if left not in entities or right not in entities:
            raise ValueError(f"Unknown ER relation endpoint in {label}: {left} -- {right}")


def render_svg() -> None:
    raw = SOURCE.read_text(encoding="utf-8")
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    entities, rels = parse_er(raw)
    validate(entities, rels)

    pad_x = 36
    inner_w = WIDTH - 2 * pad_x
    y = 112
    elems: list[str] = []

    elems.append(f'<rect x="0" y="0" width="{WIDTH}" height="__HEIGHT__" fill="#F8FAFC"/>')
    elems.append(
        f'<text x="{pad_x}" y="52" font-size="30" font-weight="700" fill="#0F172A">同济校园信息与问答系统 · 数据库逻辑 ER 图（v0.1 草稿 · PostgreSQL 16）</text>'
    )
    elems.append(
        f'<text x="{pad_x}" y="82" font-size="15" fill="#475569">图源：models/数据库设计/DatabaseER.puml · 28 个分析类映射到 {len(entities)} 张三范式表 · 外键与基数关系 {len(rels)} 条 · * 表示 NOT NULL</text>'
    )

    for num, title, subtitle, accent, bg, names in GROUPS:
        cols_per_row = 5 if len(names) >= 5 else len(names)
        if len(names) == 8:
            cols_per_row = 4
        rows = (len(names) + cols_per_row - 1) // cols_per_row
        gap_x = 20
        gap_y = 20
        box_pad_x = 22
        box_pad_top = 60
        box_pad_bottom = 22
        card_w = (inner_w - 2 * box_pad_x - (cols_per_row - 1) * gap_x) / cols_per_row

        row_heights = []
        for r in range(rows):
            row_items = names[r * cols_per_row : (r + 1) * cols_per_row]
            max_fields = max(len(entities[n]) for n in row_items)
            row_heights.append(44 + max_fields * 21 + 14)

        group_h = box_pad_top + sum(row_heights) + (rows - 1) * gap_y + box_pad_bottom
        elems.append(
            f'<rect x="{pad_x}" y="{y}" width="{inner_w}" height="{group_h}" rx="12" fill="{bg}" stroke="{accent}" stroke-width="2"/>'
        )
        elems.append(
            f'<rect x="{pad_x + 18}" y="{y + 14}" width="36" height="28" rx="6" fill="{accent}"/>'
        )
        elems.append(
            f'<text x="{pad_x + 36}" y="{y + 33}" text-anchor="middle" font-size="14" font-weight="700" fill="#FFFFFF">{escape(num)}</text>'
        )
        elems.append(
            f'<text x="{pad_x + 66}" y="{y + 34}" font-size="19" font-weight="700" fill="#0F172A">{escape(title)}</text>'
        )
        elems.append(
            f'<text x="{pad_x + 410}" y="{y + 33}" font-size="14" fill="#334155">{escape(subtitle)}</text>'
        )

        cur_y = y + box_pad_top
        for r in range(rows):
            rh = row_heights[r]
            row_items = names[r * cols_per_row : (r + 1) * cols_per_row]
            for c, name in enumerate(row_items):
                cx = pad_x + box_pad_x + c * (card_w + gap_x)
                elems.append(
                    f'<rect x="{cx:.1f}" y="{cur_y:.1f}" width="{card_w:.1f}" height="{rh}" rx="8" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5"/>'
                )
                elems.append(
                    f'<rect x="{cx:.1f}" y="{cur_y:.1f}" width="{card_w:.1f}" height="34" rx="8" fill="{accent}"/>'
                )
                elems.append(
                    f'<rect x="{cx:.1f}" y="{cur_y + 24:.1f}" width="{card_w:.1f}" height="10" fill="{accent}"/>'
                )
                elems.append(
                    f'<text x="{cx + 12:.1f}" y="{cur_y + 23:.1f}" font-size="14.5" font-weight="700" fill="#FFFFFF">{escape(name)}</text>'
                )
                fy = cur_y + 54
                for col in entities[name]:
                    is_key = "<<PK" in col or "<<FK" in col or "<<UQ" in col
                    color = "#0F172A" if is_key else "#475569"
                    weight = ' font-weight="600"' if "<<PK" in col else ""
                    elems.append(
                        f'<text x="{cx + 12:.1f}" y="{fy:.1f}" font-size="12"{weight} fill="{color}">{escape(col)}</text>'
                    )
                    fy += 21
            cur_y += rh + gap_y

        y += group_h + 24

    # Foreign key & cardinality index box
    rel_cols = 3
    rel_rows = (len(rels) + rel_cols - 1) // rel_cols
    row_h = 24
    rel_h = 54 + rel_rows * row_h + 18
    elems.append(
        f'<rect x="{pad_x}" y="{y}" width="{inner_w}" height="{rel_h}" rx="12" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.6"/>'
    )
    elems.append(
        f'<text x="{pad_x + 20}" y="{y + 32}" font-size="17" font-weight="700" fill="#0F172A">外键与基数关系索引（对应 DatabaseER.puml 全部 {len(rels)} 条关系，E22_C01_3NF 标注 3NF 无传递依赖链路）</text>'
    )
    col_w = (inner_w - 40) / rel_cols
    for i, (left, card, right, label) in enumerate(rels):
        c = i // rel_rows
        r = i % rel_rows
        rx = pad_x + 20 + c * col_w
        ry = y + 58 + r * row_h
        highlight = "#166534" if "3NF" in label or "current" in label else "#334155"
        elems.append(
            f'<text x="{rx:.1f}" y="{ry:.1f}" font-size="12.5" fill="{highlight}">{escape(f"{label}: {left} {card} {right}")}</text>'
        )

    total_h = y + rel_h + 36
    svg_body = "\n  ".join(elems).replace("__HEIGHT__", str(total_h))
    svg = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<!-- source: DatabaseER.puml sha256: {sha256} -->\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{total_h}" viewBox="0 0 {WIDTH} {total_h}" '
        f'font-family="{FONT}">\n'
        f'  {svg_body}\n'
        f'</svg>\n'
    )
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"Rendered {OUTPUT.name}: {len(entities)} tables, {len(rels)} relations, {WIDTH}x{total_h}, sha256={sha256[:12]}")


if __name__ == "__main__":
    render_svg()
