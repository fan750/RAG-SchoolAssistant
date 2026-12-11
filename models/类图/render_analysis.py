"""Render the PlantUML model as a fixed-layout SVG using only the Python standard library.

AI-assisted: v0.1 by Codex; v1.0 revision by Claude Code. Human review: 范羽 (2026-12-10).
See docs/03-需求分析/分析类图-v1.0.md.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from html import escape
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "AnalysisClasses.puml"
OUTPUT = ROOT / "AnalysisClasses.svg"
FONT = "'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif"
WIDTH = 2400
CARD_W = 300
ROW_GAP = 84
COL_GAP = 66
PAD = 34

# Coordinates express presentation only. Names, members and all relationships come from PlantUML.
PANELS = [
    ("01", "知识采集与发布", "公开来源 → 版本治理 → 原文证据", "#16816A", "#EAF6F1",
     [["Source", "Crawl", "Import"], ["Entry", "Version", "Review"], ["Snapshot", "Chunk", "Extraction"]]),
    ("02", "智能问答", "会话与查证 → 回答 → 引用及反馈", "#2563A6", "#EDF4FD",
     [["Conversation", "Turn", "Ticket"], ["Feedback", "Answer", "Correction"], [None, "Citation", None]]),
    ("03", "账号与权限", "身份、角色与资源归属", "#7355A2", "#F3EFF9",
     [["User", "Role"], ["AppSession", "Audit"]]),
    ("04", "活动服务", "活动发布与订阅通知", "#B46B27", "#FCF3E9",
     [["Event", "Venue"], ["Subscription", "Notification"]]),
    ("05", "运营与评测", "固定题集与质量复查", "#A34D72", "#FAEFF4",
     [["EvalRun", "EvalCase"], ["Metrics", "Moderation"]]),
]


def units(value):
    return sum(1 if ord(c) < 128 else 2 for c in value)


def wrap(value, limit=36):
    lines, line = [], ""
    for char in value:
        if line and units(line + char) > limit:
            lines.append(line)
            line = ""
        line += char
    if line:
        lines.append(line)
    return lines


def read_model():
    raw = SOURCE.read_text(encoding="utf-8")
    classes = {}
    for name, alias, body in re.findall(r'  class "([^"]+)" as (\w+) \{\n(.*?)\n  \}', raw, re.S):
        members = [line.strip() for line in body.splitlines() if line.strip()]
        attrs = [line for line in members if not line.startswith("+")]
        ops = [line for line in members if line.startswith("+")]
        classes[alias] = dict(name=name, attrs=attrs, ops=ops)
    pattern = r'^\s*(\w+)\s+(?:"([^"]+)"\s+)?(\*--|-->|\.\.>|--)\s+(?:"([^"]+)"\s+)?(\w+)\s*:\s*(.+)$'
    edges = [dict(a=a, am=am, kind=kind, bm=bm, b=b, label=label.replace("\\n", " "))
             for a, am, kind, bm, b, label in re.findall(pattern, raw, re.M)]
    configured = [a for *_, rows in PANELS for row in rows for a in row if a]
    if set(configured) != set(classes) or len(configured) != len(classes):
        raise ValueError("Layout must include every model class exactly once")
    if not edges or any(e["a"] not in classes or e["b"] not in classes for e in edges):
        raise ValueError("Unknown or missing relationship endpoints")
    return raw, classes, edges


def main():
    raw, classes, edges = read_model()
    owner = {a: i for i, (*_, rows) in enumerate(PANELS) for row in rows for a in row if a}
    cross = [e for e in edges if owner[e["a"]] != owner[e["b"]]]
    badges = defaultdict(list)
    for i, e in enumerate(cross, 1):
        e["ref"] = f"C{i:02}"
        badges[e["a"]].append(e["ref"])
        badges[e["b"]].append(e["ref"])
    for c in classes.values():
        c["attr_lines"] = [s for v in c["attrs"] for s in wrap(v)]
        c["op_lines"] = [s for v in c["ops"] for s in wrap(v)]
        c["h"] = 58 + 23 * (len(c["attr_lines"]) + len(c["op_lines"])) + 30

    positions, layouts = {}, []
    for i, (num, title, subtitle, accent, tint, rows) in enumerate(PANELS):
        x = 48 if i in (0, 2) else 1224 if i == 1 else 832 if i == 3 else 1616
        y = 160 if i < 2 else lower_y
        panel_w = 1128 if i < 2 else 736
        col_gap = COL_GAP if i < 2 else 66
        cy = y + 108
        for row in rows:
            h = max(classes[a]["h"] for a in row if a)
            for col, a in enumerate(row):
                if a:
                    positions[a] = (x + PAD + col * (CARD_W + col_gap), cy, CARD_W, classes[a]["h"])
            cy += h + ROW_GAP
        height = cy - y - ROW_GAP + PAD
        layouts.append((x, y, panel_w, height, accent, tint, num, title, subtitle))
        if i == 1:
            # Two upper panels align at the bottom; the lower three share their top edge.
            upper_bottom = max(p[1] + p[3] for p in layouts)
            lower_y = upper_bottom + 30
    for i in (0, 1):
        p = list(layouts[i])
        p[3] = upper_bottom - p[1]
        layouts[i] = tuple(p)
    lower_bottom = max(p[1] + p[3] for p in layouts[2:])
    for i in (2, 3, 4):
        p = list(layouts[i])
        p[3] = lower_bottom - p[1]
        layouts[i] = tuple(p)
    table_y = lower_bottom + 30
    height = table_y + 420
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="title desc">',
           '<title id="title">校园助手分析类图 · 28 个分析类</title>',
           '<desc id="desc">上方为知识采集与智能问答，下方为账号、活动、运营。跨模块关系以 C 编号在底部完整列出。</desc>',
           f'<metadata>source-sha256:{hashlib.sha256(raw.encode()).hexdigest()}</metadata>',
           f'<style>text{{font-family:{FONT}}}.name{{font-size:18px;font-weight:700;fill:#172B40}}.member{{font-size:15px;fill:#475569}}.operation{{font-size:15px;fill:#176B62}}.edge{{fill:none;stroke:#718399;stroke-width:1.5;stroke-linejoin:round}}.edge-label{{font-size:13px;fill:#42566F;paint-order:stroke;stroke:#FFFFFF;stroke-width:5;stroke-linejoin:round}}</style>',
           '<rect width="100%" height="100%" fill="#F2F5F9"/>']

    def rect(x, y, w, h, fill, stroke="none", radius=0):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}"/>')

    def label(x, y, value, size=15, fill="#475569", weight=400, anchor="start", css=""):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}" class="{css}">{escape(value)}</text>')

    label(48, 64, "校园助手 / 分析类图", 34, "#12283D", 700)
    label(48, 101, "SRS v1.0  ·  业务对象、职责与多重性  ·  第 13 周定稿", 17)
    label(2352, 65, "28 CLASSES / 05 MODULES", 17, "#315978", 700, "end")
    label(2352, 100, "v1.0  /  2026.12.10", 15, "#64748B", 400, "end")

    for x, y, w, h, accent, tint, num, title, subtitle in layouts:
        rect(x, y, w, h, "#FFFFFF", "#DCE4ED", 14)
        rect(x + 22, y + 24, 42, 38, tint, radius=8)
        label(x + 43, y + 50, num, 17, accent, 700, "middle")
        label(x + 78, y + 45, title, 23, "#172B40", 700)
        label(x + 78, y + 72, subtitle, 14, "#64748B")

    # Draw relationships before cards so routed lines never cover card contents.
    pair_counts = defaultdict(int)
    for index, e in enumerate(edges):
        if e in cross:
            continue
        a, b = e["a"], e["b"]
        ax, ay, aw, ah = positions[a]
        bx, by, bw, bh = positions[b]
        repeat = pair_counts[(a, b)]
        pair_counts[(a, b)] += 1
        label_text = e["label"].split(" {")[0]
        short = {("Import", "Version"): "导入 / 复用", ("Crawl", "Version"): "新建 / 沿用",
                 ("Entry", "Version"): "当前版本" if repeat else "拥有版本",
                 ("Version", "Snapshot"): "原始依据", ("Version", "Extraction"): "海报抽取",
                 ("Answer", "Feedback"): "用户反馈", ("Turn", "Ticket"): "人工咨询",
                 ("Conversation", "Turn"): "包含轮次"}.get((a, b), label_text)
        if ay == by:
            sign = 1 if bx > ax else -1
            sy = ay + 74 + repeat * 74
            sx = ax + aw if sign > 0 else ax
            tx = bx if sign > 0 else bx + bw
            points = [(sx, sy), (tx, sy)]
            lx, ly = (sx + tx) / 2, sy - 13
            ma, mb = (sx + sign * 17, sy + 19), (tx - sign * 17, sy + 19)
        elif ax == bx:
            sx, sy = ax + aw / 2, ay + ah
            tx, ty = bx + bw / 2, by
            points = [(sx, sy), (tx, ty)]
            lx, ly = sx + 13, (sy + ty) / 2 + 5
            ma, mb = (sx - 22, sy + 22), (tx - 22, ty - 12)
        else:
            # Diagonal neighbors use the shared corridor between their rows.
            sx, sy = ax + aw * (0.28 if bx < ax else 0.72), ay + ah
            tx, ty = bx + bw * (0.72 if bx < ax else 0.28), by
            mid = ty - 34
            points = [(sx, sy), (sx, mid), (tx, mid), (tx, ty)]
            lx, ly = (sx + tx) / 2, mid - 10
            ma, mb = (sx - 20, sy + 22), (tx + 20, ty - 12)
        out.append(f'<g data-relation="{index}" data-from="{a}" data-to="{b}">')
        out.append(f'<title>{escape(e["label"])}</title>')
        coords = " ".join(f"{x},{y}" for x, y in points)
        out.append(f'<polyline class="edge" points="{coords}"/>')
        if e["kind"].startswith("*"):
            sx, sy = points[0]
            nx, ny = points[1]
            dx, dy = (1 if nx > sx else -1 if nx < sx else 0), (1 if ny > sy else -1 if ny < sy else 0)
            diamond = [(sx, sy), (sx+dx*8-dy*5, sy+dy*8+dx*5), (sx+dx*16, sy+dy*16), (sx+dx*8+dy*5, sy+dy*8-dx*5)]
            out.append('<polygon fill="#718399" points="' + ' '.join(f'{x},{y}' for x,y in diamond) + '"/>')
        if e["kind"] == "-->":
            tx, ty = points[-1]
            px, py = points[-2]
            dx, dy = (1 if tx > px else -1 if tx < px else 0), (1 if ty > py else -1 if ty < py else 0)
            out.append(f'<path class="edge" d="M {tx-dx*10-dy*5} {ty-dy*10+dx*5} L {tx} {ty} L {tx-dx*10+dy*5} {ty-dy*10-dx*5}"/>')
        edge_lines = wrap(short, 8) if ay == by else [short]
        for line_index, line in enumerate(edge_lines):
            label(lx, ly - (len(edge_lines) - line_index - 1) * 17, line,
                  anchor="middle" if ay == by or ax != bx else "start", css="edge-label")
        label(*ma, e["am"], anchor="middle", css="edge-label")
        label(*mb, e["bm"], anchor="middle", css="edge-label")
        out.append('</g>')

    for alias, c in classes.items():
        x, y, w, h = positions[alias]
        _, _, _, _, accent, tint, *_ = layouts[owner[alias]]
        out.append(f'<g data-class="{alias}"><title>{escape(c["name"])}</title>')
        rect(x, y, w, h, "#FFFFFF", "#CAD6E2", 8)
        rect(x + 1, y + 1, w - 2, 46, tint, radius=7)
        rect(x + 1, y + 32, w - 2, 15, tint)
        label(x + 16, y + 30, c["name"], css="name")
        if badges[alias]:
            label(x + w - 12, y + 29, " · ".join(badges[alias]), 10, accent, 700, "end")
        cy = y + 71
        for line in c["attr_lines"]:
            label(x + 14, cy, line, css="member")
            cy += 23
        out.append(f'<path d="M{x+14} {cy-8} H{x+w-14}" stroke="#E4EAF0"/>')
        cy += 12
        for line in c["op_lines"]:
            label(x + 14, cy, line, css="operation")
            cy += 23
        out.append('</g>')

    # Fill the intentional open space beside the citation with two concise business rules.
    cx, cy, _, _ = positions["Citation"]
    for x, heading, lines in [
        (1224 + PAD, "发布约束", ["同 URL 未变：沿用原版本", "改址待审：新旧地点均待核实", "审核通过：切换唯一当前版本"]),
        (cx + CARD_W + COL_GAP, "回答约束", ["有证据的事项逐项附引用", "缺证据的字段单独说明", "全无证据且无待核实状态才拒答"]),
    ]:
        label(x + 12, cy + 35, heading, 16, "#315978", 700)
        for j, line in enumerate(lines):
            label(x + 12, cy + 73 + j * 29, line, 14)

    rect(48, table_y, 2304, 312, "#FFFFFF", "#DCE4ED", 14)
    label(76, table_y + 39, "跨模块关联", 21, "#172B40", 700)
    label(260, table_y + 38, "按 C 编号回指类标题；多重性与依赖均保留在此", 14)
    for i, e in enumerate(cross):
        col, row = i // 5, i % 5
        x, y = 76 + col * 1130, table_y + 79 + row * 46
        arrow = "⇢" if e["kind"] == "..>" else "→" if e["kind"] == "-->" else "—"
        relation = f'{classes[e["a"]]["name"]} {e["am"]}  {arrow}  {e["bm"]} {classes[e["b"]]["name"]}'
        out.append(f'<g data-relation="{edges.index(e)}" data-from="{e["a"]}" data-to="{e["b"]}">')
        rect(x, y - 18, 45, 24, "#EFF4FA", radius=5)
        label(x + 22, y - 1, e["ref"], 11, "#315978", 700, "middle")
        label(x + 60, y, relation, 15, "#243C53", 700)
        label(x + 605, y, e["label"], 13, "#64748B")
        out.append('</g>')
    label(48, table_y + 352, "实心菱形：组成关系    实线：对象关联    →：定向关联    ⇢：派生追溯 / 使用    0..1：可缺省    0..*：可多个", 14)
    label(48, table_y + 383, "AI 辅助：Codex / pstack architect（v0.1）、Claude Code（v1.0）  ·  人工审定：范羽（2026-12-10）  ·  完整模型与关系文字以 AnalysisClasses.puml 为准", 13, "#64748B")
    out.append('</svg>')
    OUTPUT.write_text('\n'.join(out) + '\n', encoding='utf-8')
    print(f'Rendered {len(classes)} classes, {len(edges)} relationships ({len(cross)} cross-module), {WIDTH} x {height}.')


if __name__ == '__main__':
    main()
