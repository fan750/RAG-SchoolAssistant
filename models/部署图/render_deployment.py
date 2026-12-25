"""从 Deployment.puml 生成固定布局的 SVG 预览，仅使用 Python 标准库。

AI 使用声明：Codex 辅助编写。人工审定人待签字，见部署图配套说明。
"""
from hashlib import sha256
from html import escape
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SOURCE = Path(__file__).with_name("Deployment.puml")
raw = SOURCE.read_text(encoding="utf-8")
# 只读取本图使用的声明语法，拓扑改变时要求同步更新布局。
parents = {"Client": ["Browser"], "Browser": ["App"],
           "Host": ["Web", "Api", "Db", "Objects", "PgVolume", "FileVolume"],
           "Web": ["Dist"], "Api": ["Backend", "Gateway"],
           "Db": ["Schema"], "Objects": ["Bucket"]}
labels, edges, stack = {}, {}, []
for line in map(str.strip, raw.splitlines()):
    if line == "}":
        stack.pop()
    elif line.startswith(("node ", "artifact ", "storage ")):
        m = re.fullmatch(r'(node|artifact|storage) "([^"]+)" as (\w+)(?: <<(\w+)>>)?( \{)?', line)
        if not m:
            raise ValueError(line)
        kind, label, key, stereotype, group = m.groups()
        if key in labels or (stack and key not in parents[stack[-1]]):
            raise ValueError(f"重复或错误的部署位置 {key}")
        if not stack and key not in {"Host", "Client", "Sso", "Campus", "Models"}:
            raise ValueError(f"未知顶层节点 {key}")
        labels[key] = (label.split(r"\n"), stereotype or kind)
        if group:
            stack.append(key)
    elif line and line[0].isupper():
        m = re.fullmatch(r"(\w+) (-->|\.\.>) (\w+) : (D\d+) (.+)", line)
        if not m or m[4] in edges:
            raise ValueError(line)
        edges[m[4]] = (m[1], m[3], m[2], m[5])

out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1460 934" width="1460" height="934" role="img" aria-labelledby="title desc">',
       '<title id="title">校园问答系统单机部署图</title>',
       '<desc id="desc">浏览器经 Nginx 访问 FastAPI，后端连接数据库和对象存储，并访问校内与模型服务。</desc>',
       f'<!-- Deployment.puml SHA-256 (LF): {sha256(raw.encode()).hexdigest()} -->',
       '<defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10Z" fill="#415977"/></marker></defs>',
       '<g font-family="Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif">']
ink, muted, rule = "#142F4A", "#405974", "#415977"
blue = ("#275D9E", "#EBF3FE")
teal = ("#106C60", "#E7F6F1")
amber = ("#92571A", "#FFF5E6")
plum = ("#714988", "#F6F0FB")


def text(x, y, value, size=17, color=ink, weight=400, anchor="middle"):
    out.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}">{escape(value)}</text>')


def rect(x, y, w, h, fill, stroke="none", r=0):
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')


def path(d, stroke, fill="none", extra=""):
    out.append(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="1.7" stroke-linejoin="round" {extra}/>')


def node(key, x, y, w, h, palette, *, title_y=48):
    lines, kind = labels.pop(key)
    c, bg = palette
    path(f'M{x} {y}l10 -10h{w}l-10 10Z', c, bg)
    path(f'M{x+w} {y}l10 -10v{h}l-10 10Z', c, bg)
    rect(x, y, w, h, bg, c)
    text(x+w/2, y+20, f"«{kind}»", 14, c, 600)
    text(x+w/2, y+title_y, lines[0], 21, ink, 700)
    if len(lines) > 1:
        text(x+w/2, y+title_y+32, lines[1], 17, muted)


def artifact(key, x, y, w, compact=False):
    (name, detail), _ = labels.pop(key)
    h = 44 if compact else 68
    rect(x, y, w, h, "white", "#BACADB", 4)
    path(f'M{x+12} {y+12}h10l6 6v14h-16Z M{x+22} {y+12}v6h6', muted)
    if compact:
        text(x+w/2+8, y+28, name+"    /    "+detail, 17)
    else:
        text(x+w/2+8, y+26, name, 18, ink, 600)
        text(x+w/2, y+52, detail, 15, muted)


def link(key, src, dst, d, x, y, split=False):
    a, b, style, name = edges.pop(key)
    if (src, dst) != (a, b):
        raise ValueError(f"{key} 的端点已变更，请调整布局")
    dash = 'stroke-dasharray="7 5"' if style == '..>' else ''
    path(d, rule, extra=f'{dash} marker-end="url(#tip)"')
    if split:
        text(x, y, key, 14, muted, 700)
        text(x, y+21, name, 14, ink, 600)
    else:
        text(x, y, f"{key}   {name}", 16, muted, 600, "start")


rect(0, 0, 1460, 934, "#FFFFFF")
text(30, 49, "校园问答系统 · 单机部署图", 31, ink, 700, "start")
text(1430, 45, "第 15 周    /    v0.1 草稿", 18, muted, 600, "end")
path("M30 73H1430", "#D5E0EC")
node("Host", 380, 121, 690, 746, ("#55728E", "#F6F9FD"))
node("Client", 26, 153, 251, 235, blue)
node("Browser", 38, 227, 217, 148, blue)
artifact("App", 47, 290, 199)
node("Web", 435, 208, 580, 120, blue)
artifact("Dist", 453, 267, 544, True)
node("Api", 411, 410, 628, 149, teal)
artifact("Backend", 425, 474, 309)
artifact("Gateway", 745, 474, 280)
node("Db", 411, 644, 292, 143, amber)
node("Objects", 747, 644, 292, 143, amber)
artifact("Schema", 423, 705, 268)
artifact("Bucket", 759, 705, 268)
for name, x in [("PgVolume", 411), ("FileVolume", 747)]:
    rect(x, 826, 292, 33, "#FFF5E6", amber[0], 16)
    text(x+146, 848, labels.pop(name)[0][0], 17, amber[0], 600)
node("Sso", 26, 505, 251, 124, plum, title_y=57)
node("Campus", 1196, 347, 229, 124, plum, title_y=57)
node("Models", 1196, 516, 229, 124, plum, title_y=57)
link("D01", "Browser", "Web", "M265 264H433", 333, 226, True)
link("D02", "Web", "Api", "M725 328V398", 741, 370)
link("D03", "Api", "Db", "M445 559V632", 457, 604)
link("D04", "Api", "Objects", "M782 559V632", 794, 604)
link("D05", "Db", "PgVolume", "M445 787V824", 457, 812)
link("D06", "Objects", "FileVolume", "M782 787V824", 794, 812)
link("D07", "Browser", "Sso", "M44 375V493", 55, 449)
link("D08", "Api", "Sso", "M411 537H289", 333, 560, True)
link("D09", "Api", "Campus", "M1049 432H1194", 1129, 391, True)
link("D10", "Api", "Models", "M1049 542H1194", 1129, 566, True)
path('M32 903H84', rule, extra='marker-end="url(#tip)"')
text(100, 909, "调用或挂载方向", 17, muted, 400, "start")
path('M313 903H365', rule, extra='stroke-dasharray="7 5" marker-end="url(#tip)"')
text(381, 909, "仅真实认证启用", 17, muted, 400, "start")
text(1430, 909, "本机演示入口    https://localhost:8443/portal", 18, blue[0], 600, "end")
if labels or edges or stack:
    raise ValueError(f"图源存在未布局元素 {labels}, {edges}, {stack}")
out.append('</g></svg>')
svg = "\n".join(out) + "\n"
ET.fromstring(svg)
SOURCE.with_suffix(".svg").write_bytes(svg.encode("utf-8"))
