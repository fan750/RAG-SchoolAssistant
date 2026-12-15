"""Render SystemArchitecture.puml as a fixed-layout SVG using only the Python standard library.

AI-assisted: v0.1 draft by Gemini 4 (Antigravity). Human review: 待团队评审签字.
See docs/04-设计规约/体系结构图-v0.1-草稿.md.
"""

from __future__ import annotations

import hashlib
import re
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "SystemArchitecture.puml"
OUTPUT = ROOT / "SystemArchitecture.svg"
FONT = "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif"
WIDTH = 1960

TIERS = [
    (
        "01",
        "客户端层 DES-09",
        "Vue 3 + TypeScript 响应式 Web，按角色划分四个路由入口",
        "#2563A6",
        "#EDF4FD",
        ["WebPortal", "WebChat", "WebOrganizer", "WebAdmin"],
    ),
    (
        "02",
        "接入与守卫层",
        "FastAPI /api/v1 REST 与 SSE 统一入口，G0 中间件集中执行会话、RBAC、归属与脱敏校验",
        "#7355A2",
        "#F3EFF9",
        ["ApiGateway", "GuardG0"],
    ),
    (
        "03",
        "模块化单体业务层 · FastAPI 进程",
        "严格沿用第 13 周 5 个分析包边界，知识发布模块集中维护当前发布版本与事务一致性，DES-12 为后续增量预留",
        "#16816A",
        "#EAF6F1",
        [
            "ModAuth",
            "ModIngest",
            "ModPublish",
            "ModPublic",
            "ModQA",
            "ModFeedback",
            "ModEvents",
            "ModOps",
            "ModCampus",
        ],
    ),
    (
        "04",
        "持久化层 DES-10",
        "PostgreSQL 16 作为业务与版本权威状态源，对象或受管目录保存不可变原文快照",
        "#B46B27",
        "#FCF3E9",
        ["PgMain", "ObjStore"],
    ),
    (
        "05",
        "外部服务网关层 DES-11",
        "外部认证、模型与校内站点统一经接口适配与降级边界接入，密钥仅存于服务端环境变量",
        "#A34D72",
        "#FAEFF4",
        ["GwAuth", "GwModel", "GwExternal", "GwTongjiCli"],
    ),
]


def parse_puml(raw: str) -> tuple[dict[str, tuple[str, list[str]]], list[tuple[str, str, str, str]]]:
    nodes: dict[str, tuple[str, list[str]]] = {}
    node_re = re.compile(r'^\s*(component|database|storage)\s+"([^"]+)"\s+as\s+(\w+)\s*$', re.M)
    for kind, label, alias in node_re.findall(raw):
        parts = [line.strip() for line in label.split("\\n") if line.strip()]
        nodes[alias] = (kind, parts)

    rels: list[tuple[str, str, str, str]] = []
    rel_re = re.compile(r'^\s*(\w+)\s+(-->|\.\.>)\s+(\w+)\s*:\s*(.+?)\s*$', re.M)
    for src, arrow, dst, desc in rel_re.findall(raw):
        rels.append((src, arrow, dst, desc))
    return nodes, rels


def validate(nodes: dict[str, tuple[str, list[str]]], rels: list[tuple[str, str, str, str]]) -> None:
    placed = [alias for _, _, _, _, _, aliases in TIERS for alias in aliases]
    placed_set = set(placed)
    node_set = set(nodes.keys())
    if placed_set != node_set:
        missing = sorted(node_set - placed_set)
        extra = sorted(placed_set - node_set)
        raise ValueError(f"Layout mismatch with PUML: missing={missing}, extra={extra}")
    for src, _, dst, desc in rels:
        if src not in node_set or dst not in node_set:
            raise ValueError(f"Unknown relation endpoint in '{desc}': {src} -> {dst}")


def render_svg() -> None:
    raw = SOURCE.read_text(encoding="utf-8")
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    nodes, rels = parse_puml(raw)
    validate(nodes, rels)

    pad_x = 40
    inner_w = WIDTH - 2 * pad_x
    y = 110
    elems: list[str] = []

    elems.append(f'<rect x="0" y="0" width="{WIDTH}" height="__HEIGHT__" fill="#F8FAFC"/>')
    elems.append(
        f'<text x="{pad_x}" y="52" font-size="30" font-weight="700" fill="#0F172A">同济校园信息与问答系统 · 总体体系结构图（v0.1 草稿）</text>'
    )
    elems.append(
        f'<text x="{pad_x}" y="82" font-size="15" fill="#475569">图源：models/架构图/SystemArchitecture.puml · 风格：模块化单体 · 组件 {len(nodes)} 个 · 交互链路 {len(rels)} 条 · 虚线框为后续增量预留</text>'
    )

    for idx, (num, title, subtitle, accent, bg, aliases) in enumerate(TIERS):
        cols = 3 if len(aliases) == 9 else len(aliases)
        rows = (len(aliases) + cols - 1) // cols
        card_h = 84
        gap_x = 24
        gap_y = 20
        box_pad_x = 24
        box_pad_top = 62
        box_pad_bottom = 24
        tier_h = box_pad_top + rows * card_h + (rows - 1) * gap_y + box_pad_bottom
        card_w = (inner_w - 2 * box_pad_x - (cols - 1) * gap_x) / cols

        elems.append(
            f'<rect x="{pad_x}" y="{y}" width="{inner_w}" height="{tier_h}" rx="12" fill="{bg}" stroke="{accent}" stroke-width="2"/>'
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
            f'<text x="{pad_x + 360}" y="{y + 33}" font-size="14" fill="#334155">{escape(subtitle)}</text>'
        )

        for i, alias in enumerate(aliases):
            r = i // cols
            c = i % cols
            cx = pad_x + box_pad_x + c * (card_w + gap_x)
            cy = y + box_pad_top + r * (card_h + gap_y)
            kind, parts = nodes[alias]
            is_future = alias in ("ModCampus", "GwTongjiCli")
            stroke_dash = ' stroke-dasharray="7 5"' if is_future else ""
            card_fill = "#FFFBEB" if is_future else "#FFFFFF"
            card_stroke = "#D97706" if is_future else "#CBD5E1"
            badge = "DB" if kind == "database" else ("OBJ" if kind == "storage" else ("FUT" if is_future else "MOD"))
            badge_fill = "#D97706" if is_future else accent

            elems.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{card_w:.1f}" height="{card_h}" rx="8" fill="{card_fill}" stroke="{card_stroke}" stroke-width="1.6"{stroke_dash}/>'
            )
            elems.append(
                f'<rect x="{cx + 12:.1f}" y="{cy + 12:.1f}" width="40" height="20" rx="4" fill="{badge_fill}"/>'
            )
            elems.append(
                f'<text x="{cx + 32:.1f}" y="{cy + 26:.1f}" text-anchor="middle" font-size="11" font-weight="700" fill="#FFFFFF">{badge}</text>'
            )
            title_txt = parts[0] if parts else alias
            sub_txt = parts[1] if len(parts) > 1 else ""
            elems.append(
                f'<text x="{cx + 62:.1f}" y="{cy + 28:.1f}" font-size="15" font-weight="700" fill="#0F172A">{escape(title_txt)}</text>'
            )
            if sub_txt:
                elems.append(
                    f'<text x="{cx + 14:.1f}" y="{cy + 58:.1f}" font-size="13" fill="#475569">{escape(sub_txt)}</text>'
                )

        if idx < len(TIERS) - 1:
            arrow_y1 = y + tier_h
            arrow_y2 = arrow_y1 + 26
            mid_x = WIDTH / 2
            elems.append(
                f'<line x1="{mid_x:.1f}" y1="{arrow_y1}" x2="{mid_x:.1f}" y2="{arrow_y2 - 5}" stroke="#64748B" stroke-width="2.2"/>'
            )
            elems.append(
                f'<polygon points="{mid_x - 6:.1f},{arrow_y2 - 7} {mid_x + 6:.1f},{arrow_y2 - 7} {mid_x:.1f},{arrow_y2}" fill="#64748B"/>'
            )
            y = arrow_y2
        else:
            y = y + tier_h + 26

    # Render concise relationship index table at bottom so all 36 PUML edges remain auditable without crossing lines
    rel_cols = 3
    rel_rows = (len(rels) + rel_cols - 1) // rel_cols
    row_h = 26
    rel_box_h = 56 + rel_rows * row_h + 16
    elems.append(
        f'<rect x="{pad_x}" y="{y}" width="{inner_w}" height="{rel_box_h}" rx="12" fill="#FFFFFF" stroke="#94A3B8" stroke-width="1.6"/>'
    )
    elems.append(
        f'<text x="{pad_x + 20}" y="{y + 32}" font-size="17" font-weight="700" fill="#0F172A">模块交互与外部调用索引（完整对应 PlantUML 源文件中的 {len(rels)} 条连线，虚线表示后续增量预留）</text>'
    )
    col_w = (inner_w - 40) / rel_cols
    for i, (src, arrow, dst, desc) in enumerate(rels):
        c = i // rel_rows
        r = i % rel_rows
        rx = pad_x + 20 + c * col_w
        ry = y + 60 + r * row_h
        sym = "⇢" if arrow == "..>" else "→"
        color = "#B45309" if arrow == "..>" else "#334155"
        line_text = f"{desc} [{src} {sym} {dst}]"
        elems.append(f'<text x="{rx:.1f}" y="{ry:.1f}" font-size="12.5" fill="{color}">{escape(line_text)}</text>')

    total_h = y + rel_box_h + 36
    svg_body = "\n  ".join(elems).replace("__HEIGHT__", str(total_h))
    svg = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<!-- source: SystemArchitecture.puml sha256: {sha256} -->\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{total_h}" viewBox="0 0 {WIDTH} {total_h}" '
        f'font-family="{FONT}">\n'
        f'  {svg_body}\n'
        f'</svg>\n'
    )
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"Rendered {OUTPUT.name}: {len(nodes)} components, {len(rels)} relations, {WIDTH}x{total_h}, sha256={sha256[:12]}")


if __name__ == "__main__":
    render_svg()
