import re

from tongji_cli.common import QueryUnavailable
from tongji_cli.yourtj.api import (
    ORIGIN,
    encode_path_segments,
    plain_text,
    public_api_get,
    public_page_json,
)
from tongji_cli.yourtj.forum import format_post


_HTML_TAG = re.compile(r"<(?:p|div|h[1-6]|ul|ol|li|pre|table|blockquote|br|a)\b", re.IGNORECASE)


def _wiki_url(path):
    if not path:
        return f"{ORIGIN}/wiki"
    return f"{ORIGIN}/wiki/{encode_path_segments(path)}"


def _normalize_wiki_path(raw_path):
    cleaned = (raw_path or "").strip()
    if cleaned.startswith(ORIGIN):
        cleaned = cleaned[len(ORIGIN):]
    cleaned = cleaned.strip("/")
    if cleaned.startswith("wiki/"):
        cleaned = cleaned[len("wiki/"):]
    cleaned = cleaned.strip("/")
    if cleaned.lower().endswith(".md"):
        cleaned = cleaned[:-3]
    if not cleaned:
        raise QueryUnavailable("请提供 Wiki 页面路径，例如 同济新手教程/index")
    return cleaned


def wiki_home():
    data, source = public_api_get("/api/wiki/home")
    if not isinstance(data, dict):
        raise QueryUnavailable("YourTJ Wiki 首页未返回预期的数据结构")
    raw_namespaces = data.get("namespaces")
    raw_recent = data.get("recent")
    if not isinstance(raw_namespaces, list) or not isinstance(raw_recent, list):
        raise QueryUnavailable("YourTJ Wiki 首页缺少命名空间或最近更新列表")

    items = []
    for ns in raw_namespaces:
        if not isinstance(ns, dict):
            continue
        first_path = ns.get("firstPagePath") or ""
        items.append({
            "kind": "namespace",
            "namespace": ns.get("name") or "",
            "description": ns.get("description") or "",
            "page_count": ns.get("pageCount", 0),
            "updated_at": ns.get("updatedAt"),
            "first_page_path": first_path,
            "url": _wiki_url(first_path) if first_path else f"{ORIGIN}/wiki",
            "source": source,
        })
    for page in raw_recent:
        if not isinstance(page, dict):
            continue
        path = page.get("path") or ""
        items.append({
            "kind": "recent",
            "page_id": page.get("pageId"),
            "path": path,
            "title": page.get("title") or "",
            "updated_at": page.get("updatedAt"),
            "url": _wiki_url(path) if path else f"{ORIGIN}/wiki",
            "source": source,
        })
    return {
        "status": "ok",
        "scope": f"Wiki 首页：{len(raw_namespaces)} 个命名空间，{len(raw_recent)} 篇最近更新",
        "items": items,
    }


def _flatten_nodes(nodes, namespace, label, source, depth=0):
    rows = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        kind = node.get("kind") or "page"
        path = node.get("path") or ""
        item = {
            "namespace": namespace,
            "namespace_label": label,
            "kind": kind,
            "depth": depth,
            "path": path,
            "title": node.get("title") or "",
            "source": source,
        }
        if node.get("pageId"):
            item["page_id"] = node["pageId"]
        if kind == "page" and path:
            item["url"] = _wiki_url(path)
        rows.append(item)
        children = node.get("children")
        if isinstance(children, list) and children:
            rows.extend(_flatten_nodes(children, namespace, label, source, depth + 1))
    return rows


def wiki_tree(*, namespace=None):
    data, source = public_api_get("/api/wiki/tree")
    raw_namespaces = data.get("namespaces") if isinstance(data, dict) else None
    if not isinstance(raw_namespaces, list):
        raise QueryUnavailable("YourTJ Wiki 目录树未返回预期结构")

    target = (namespace or "").strip().lower()
    items = []
    matched_ns = 0
    for ns in raw_namespaces:
        if not isinstance(ns, dict):
            continue
        ns_name = ns.get("name") or ""
        ns_label = ns.get("label") or ns_name
        if target and target not in {ns_name.lower(), ns_label.lower()}:
            continue
        matched_ns += 1
        items.extend(_flatten_nodes(ns.get("nodes"), ns_name, ns_label, source))

    if target and matched_ns == 0:
        raise QueryUnavailable(f"未找到 Wiki 命名空间「{namespace}」，请先运行 tongji yourtj wiki home 查看可用空间")
    scope = (
        f"Wiki 命名空间「{namespace}」目录，共 {len(items)} 个节点"
        if target
        else f"Wiki 全站目录：{matched_ns} 个命名空间，共 {len(items)} 个节点"
    )
    return {"status": "ok", "scope": scope, "items": items}


def wiki_search(query, *, limit=12):
    cleaned = (query or "").strip()
    if not cleaned:
        raise QueryUnavailable("请输入 Wiki 搜索关键词")
    if len(cleaned) > 100:
        raise QueryUnavailable("Wiki 搜索关键词不能超过 100 个字符")
    if not (1 <= limit <= 20):
        raise QueryUnavailable("--limit 须在 1 到 20 之间")

    data, source = public_api_get("/api/wiki/search", params={"q": cleaned, "limit": limit})
    if not isinstance(data, dict):
        raise QueryUnavailable("YourTJ Wiki 搜索未返回预期结构")
    if data.get("searchUnavailable"):
        return {
            "status": "unverified",
            "detail": "YourTJ Wiki 搜索服务当前不可用（searchUnavailable），未降级为 0 条结果",
            "source": source,
        }

    raw_items = data.get("items") if isinstance(data.get("items"), list) else []
    items = []
    for row in raw_items:
        if not isinstance(row, dict):
            continue
        path = row.get("path") or ""
        item = {
            "namespace": row.get("namespace") or "",
            "path": path,
            "title": row.get("title") or "",
            "hit_type": row.get("hitType") or "",
            "snippet": plain_text(row.get("snippet") or "") or (row.get("snippet") or ""),
            "url": _wiki_url(path) if path else f"{ORIGIN}/wiki",
            "source": source,
        }
        if row.get("heading"):
            item["heading"] = row["heading"]
        if row.get("anchors"):
            item["anchors"] = row["anchors"]
        items.append(item)
    total = data.get("total", len(items))
    return {
        "status": "ok",
        "scope": f"Wiki 搜索「{cleaned}」：共命中 {total} 篇页面，本次返回 {len(items)} 条",
        "total": total,
        "items": items,
    }


def wiki_show(raw_path, *, comments=False, limit=20):
    if not (1 <= limit <= 50):
        raise QueryUnavailable("--limit 须在 1 到 50 之间")
    normalized = _normalize_wiki_path(raw_path)
    encoded = encode_path_segments(normalized)
    payload, source = public_page_json(f"/wiki/{encoded}")
    props = payload.get("props")
    page = props.get("page") if isinstance(props, dict) else None
    if not isinstance(page, dict) or not page.get("path"):
        raise QueryUnavailable("YourTJ Wiki 未返回预期的页面正文结构")

    raw_content = page.get("content") or ""
    body = plain_text(raw_content) if _HTML_TAG.search(raw_content) else raw_content.strip()
    toc = [
        item.get("text") or item.get("title") or ""
        for item in (page.get("toc") or [])
        if isinstance(item, dict) and (item.get("text") or item.get("title"))
    ]
    contributors = [
        {
            "username": row.get("username") or "",
            "count": row.get("count", 0),
            "last_edited_at": row.get("lastEditedAt"),
            **({"github_url": row["githubUrl"]} if row.get("githubUrl") else {}),
        }
        for row in (props.get("contributors") or [])
        if isinstance(row, dict)
    ]

    record = {
        "page_id": page.get("id"),
        "topic_id": page.get("topicId"),
        "namespace": page.get("namespace") or "",
        "path": page["path"],
        "title": page.get("title") or "",
        "updated_at": page.get("updatedAt"),
        "view_count": page.get("viewCount", 0),
        "like_count": page.get("likeCount", 0),
        "post_count": page.get("postCount", 0),
        "body": body,
        "url": _wiki_url(page["path"]),
        "source": source,
    }
    if toc:
        record["toc"] = toc
    if contributors:
        record["contributors"] = contributors
    if page.get("editUrl"):
        record["edit_url"] = page["editUrl"]
    if page.get("historyUrl"):
        record["history_url"] = page["historyUrl"]

    errors = []
    if comments and page.get("topicId"):
        try:
            window, _ = public_api_get(
                "/api/forum/posts/window",
                params={"topicId": page["topicId"], "limit": limit},
            )
            raw_posts = window.get("posts") if isinstance(window, dict) else []
            comment_posts = [
                format_post(row)
                for row in (raw_posts or [])
                if isinstance(row, dict) and row.get("postNo") != 1
            ]
            record["comments"] = comment_posts
            if isinstance(window, dict) and window.get("hasAfter"):
                record["has_after"] = True
                record["after_post_no"] = window.get("afterPostNo")
        except QueryUnavailable as error:
            errors.append({"source": f"{ORIGIN}/api/forum/posts/window", "detail": str(error)})

    result = {
        "status": "partial" if errors else "ok",
        "scope": f"Wiki 页面《{record['title']}》（{record['path']}）",
        "items": [record],
    }
    if errors:
        result["errors"] = errors
        result["detail"] = "Wiki 正文已读取，但评论区楼层未能获取"
    return result
