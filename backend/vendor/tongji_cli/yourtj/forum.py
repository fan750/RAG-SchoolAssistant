from urllib.parse import urlsplit

from tongji_cli.common import QueryUnavailable
from tongji_cli.yourtj.api import (
    ORIGIN,
    absolute_url,
    encode_path_segments,
    format_author,
    format_credit,
    plain_text,
    public_api_get,
    public_markdown,
    public_page_json,
)


SORTS = ("latest", "hot", "popular", "new", "unsolved", "solved")
SEARCH_SCOPES = ("all", "topics", "users", "categories", "courses")


def _extract_category_slug(url):
    parts = [part for part in urlsplit(url or "").path.split("/") if part]
    if len(parts) >= 3 and parts[0] == "c":
        return parts[1]
    return ""


def categories():
    payload, source = public_page_json("/")
    layout = payload.get("layout") if isinstance(payload, dict) else None
    sidebar = layout.get("sidebar") if isinstance(layout, dict) else None
    raw_items = sidebar.get("categories") if isinstance(sidebar, dict) else None
    if not isinstance(raw_items, list):
        raise QueryUnavailable("YourTJ 首页未返回论坛分类目录")
    items = []
    for row in raw_items:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        url = absolute_url(row.get("url"))
        items.append({
            "id": row["id"],
            "title": row.get("label") or row.get("name") or "",
            "slug": _extract_category_slug(row.get("url")),
            "url": url,
            "source": source,
        })
    return {"status": "ok", "scope": f"共 {len(items)} 个论坛分类", "items": items}


def _resolve_category(category_ref):
    raw = str(category_ref).strip()
    if not raw:
        raise QueryUnavailable("分类参数不能为空")
    if raw.isdigit():
        cid = int(raw)
        if cid <= 0:
            raise QueryUnavailable("分类 ID 须为正整数")
        return cid, "_", None
    cat_result = categories()
    lower = raw.lower()
    for item in cat_result["items"]:
        if (item.get("slug") or "").lower() == lower or (item.get("title") or "").lower() == lower:
            return int(item["id"]), item.get("slug") or "_", item.get("title")
    raise QueryUnavailable(f"未找到分类「{raw}」，请先运行 tongji yourtj categories 查看可用分类")


def _format_topic_summary(row, source):
    categories_list = [
        cat.get("name")
        for cat in (row.get("categories") or [])
        if isinstance(cat, dict) and cat.get("name")
    ]
    item = {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "author": format_author(row.get("author")),
        "categories": categories_list,
        "reply_count": row.get("replyCount", 0),
        "view_count": row.get("viewCount", 0),
        "like_count": row.get("likeCount", 0),
        "updated_at": row.get("lastUpdateTime") or row.get("activityText"),
        "solved": bool(row.get("solved")),
        "url": absolute_url(row.get("url") or (f"/p/post/{row['id']}" if row.get("id") else "")),
        "source": source,
    }
    excerpt = (row.get("description") or "").strip()
    if excerpt:
        item["excerpt"] = excerpt
    return item


def topics(sort="latest", category=None, page=1):
    if sort not in SORTS:
        raise QueryUnavailable(f"不支持的排序方式：{sort}")
    if page < 1:
        raise QueryUnavailable("页码须为大于等于 1 的整数")
    params = {"page": page} if page > 1 else {}
    category_title = None
    if category is not None:
        cid, slug, category_title = _resolve_category(category)
        safe_slug = encode_path_segments(slug) if slug != "_" else "_"
        path = f"/c/{safe_slug}/{cid}" if sort == "latest" else f"/c/{safe_slug}/{cid}/l/{sort}"
    else:
        path = "/"
        params["sort"] = sort
    payload, source = public_page_json(path, params=params)
    props = payload.get("props")
    if not isinstance(props, dict) or not isinstance(props.get("topics"), list):
        raise QueryUnavailable("YourTJ 未返回预期的话题列表结构")
    cat_info = props.get("category")
    if isinstance(cat_info, dict) and cat_info.get("name"):
        category_title = cat_info["name"]
    pagination = props.get("pagination") if isinstance(props.get("pagination"), dict) else {}
    has_next = bool(pagination.get("hasNext"))
    next_page = pagination.get("nextPage") if has_next else None
    items = [_format_topic_summary(row, source) for row in props["topics"] if isinstance(row, dict)]
    prefix = f"分类「{category_title}」" if category_title else "全站话题"
    suffix = "（还有下一页）" if has_next else "（已到末页）"
    return {
        "status": "ok",
        "scope": f"{prefix}，排序 {sort}，第 {page} 页{suffix}",
        "page": pagination.get("page") or page,
        "has_next": has_next,
        "next_page": next_page,
        "items": items,
    }


def format_post(row):
    is_anonymous = bool(row.get("isAnonymous"))
    if row.get("isModeratorRemoved"):
        body = "[内容已被管理员移除]"
    elif row.get("isAuthorDeleted"):
        body = "[作者已删除]"
    elif row.get("isHidden"):
        body = "[内容已隐藏]"
    else:
        raw_content = (row.get("content") or "").strip()
        body = raw_content if raw_content else plain_text(row.get("renderedContent") or "")
    item = {
        "post_no": row.get("postNo"),
        "id": row.get("id"),
        "author": format_author(row.get("author"), is_anonymous=is_anonymous),
        "is_anonymous": is_anonymous,
        "created_at": row.get("createdAt"),
        "like_count": row.get("likeCount", 0),
        "body": body,
    }
    if row.get("isSolution"):
        item["is_solution"] = True
    if row.get("replyToPostId"):
        item["reply_to_post_id"] = row["replyToPostId"]
    if row.get("replyToUsername"):
        item["reply_to_username"] = row["replyToUsername"]
    return item


def topic_show(topic_id, *, after=None, limit=None, markdown=False):
    if topic_id < 1:
        raise QueryUnavailable("话题 ID 须为正整数")
    if after is not None and after < 1:
        raise QueryUnavailable("--after 楼层号须为正整数")
    if limit is not None and not (1 <= limit <= 50):
        raise QueryUnavailable("--limit 须在 1 到 50 之间")

    topic_url = f"{ORIGIN}/p/post/{topic_id}"
    if markdown:
        body, source = public_markdown(f"/p/posts/{topic_id}.md")
        return {
            "status": "ok",
            "scope": f"话题 #{topic_id} Markdown 原文",
            "items": [{"id": topic_id, "body": body, "url": topic_url, "source": source}],
        }

    if after is not None:
        params = {"topicId": topic_id, "afterPostNo": after}
        if limit is not None:
            params["limit"] = limit
        window, source = public_api_get("/api/forum/posts/window", params=params)
        if not isinstance(window, dict) or not isinstance(window.get("posts"), list):
            raise QueryUnavailable("YourTJ 未返回预期的楼层列表结构")
        posts = [format_post(row) for row in window["posts"] if isinstance(row, dict)]
        has_after = bool(window.get("hasAfter"))
        record = {
            "id": topic_id,
            "total": window.get("total"),
            "max_post_no": window.get("maxPostNo"),
            "after_post_no": window.get("afterPostNo"),
            "has_after": has_after,
            "posts": posts,
            "url": topic_url,
            "source": source,
        }
        suffix = f"；还有后续楼层（--after {window.get('afterPostNo')}）" if has_after and window.get("afterPostNo") else ""
        return {
            "status": "ok",
            "scope": f"话题 #{topic_id} 第 {after} 楼之后的 {len(posts)} 条回复{suffix}",
            "items": [record],
        }

    payload, source = public_page_json(f"/p/post/{topic_id}")
    props = payload.get("props")
    if not isinstance(props, dict) or not isinstance(props.get("topic"), dict):
        raise QueryUnavailable("YourTJ 未返回预期的话题详情结构")
    topic = props["topic"]
    stream = props.get("postStream") if isinstance(props.get("postStream"), dict) else {}
    errors = []

    if limit is not None:
        try:
            window, _ = public_api_get("/api/forum/posts/window", params={"topicId": topic_id, "limit": limit})
            if isinstance(window, dict) and isinstance(window.get("posts"), list):
                stream = window
        except QueryUnavailable as error:
            errors.append({"source": f"{ORIGIN}/api/forum/posts/window", "detail": str(error)})

    raw_posts = stream.get("posts") if isinstance(stream.get("posts"), list) else []
    posts = [format_post(row) for row in raw_posts if isinstance(row, dict)]
    categories_list = [
        cat.get("name")
        for cat in (topic.get("categories") or [])
        if isinstance(cat, dict) and cat.get("name")
    ]
    has_after = bool(stream.get("hasAfter"))
    record = {
        "id": topic.get("id") or topic_id,
        "title": topic.get("title") or "",
        "author": format_author(topic.get("author")),
        "categories": categories_list,
        "created_at": topic.get("createdAt"),
        "updated_at": topic.get("updatedAt"),
        "reply_count": topic.get("replyCount", 0),
        "view_count": topic.get("viewCount", 0),
        "like_count": topic.get("likeCount", 0),
        "solved": bool(topic.get("solved")),
        "max_post_no": stream.get("maxPostNo") or topic.get("maxPostNo"),
        "has_after": has_after,
        "after_post_no": stream.get("afterPostNo") if has_after else None,
        "posts": posts,
        "url": absolute_url(topic.get("url") or f"/p/post/{topic_id}"),
        "source": source,
    }
    suffix = f"；还有后续楼层（--after {stream.get('afterPostNo')}）" if has_after and stream.get("afterPostNo") else ""
    result = {
        "status": "partial" if errors else "ok",
        "scope": f"话题 #{record['id']}，已展示 {len(posts)} 楼（总计 {stream.get('total') or len(posts)} 楼）{suffix}",
        "items": [record],
    }
    if errors:
        result["errors"] = errors
        result["detail"] = "楼层窗口按 --limit 重取失败，已保留页面默认返回楼层"
    return result


def search(query, *, scope="all", page=1):
    cleaned = (query or "").strip()
    if not cleaned:
        raise QueryUnavailable("请输入搜索关键词")
    if len(cleaned) > 100:
        raise QueryUnavailable("YourTJ 搜索关键词不能超过 100 个字符")
    if scope not in SEARCH_SCOPES:
        raise QueryUnavailable(f"不支持的搜索范围：{scope}")
    if page < 1:
        raise QueryUnavailable("页码须为大于等于 1 的整数")

    params = {"q": cleaned, "scope": scope}
    if page > 1:
        params["page"] = page
    data, source = public_api_get("/api/forum/search", params=params)
    if not isinstance(data, dict):
        raise QueryUnavailable("YourTJ 搜索未返回预期的数据结构")
    if data.get("searchUnavailable"):
        return {
            "status": "unverified",
            "detail": "YourTJ 搜索服务当前不可用（searchUnavailable），未降级为 0 条结果",
            "source": source,
        }

    items = []
    for row in data.get("topics") or []:
        if isinstance(row, dict):
            item = _format_topic_summary(row, source)
            item["kind"] = "topic"
            items.append(item)
    for row in data.get("courses") or []:
        if isinstance(row, dict):
            cid = row.get("id")
            items.append({
                "kind": "course",
                "id": cid,
                "code": row.get("primaryCode") or "",
                "title": row.get("name") or "",
                "department": row.get("department") or "",
                "credit": format_credit(row.get("creditX10")),
                "teacher": row.get("teacherName") or None,
                "instructors": row.get("instructors") or [],
                "recent_terms": row.get("terms") or [],
                "campus": row.get("campus") or [],
                "url": f"{ORIGIN}/courses/{cid}" if cid else "",
                "source": source,
            })
    for row in data.get("categories") or []:
        if isinstance(row, dict):
            cid = row.get("id")
            slug = row.get("slug") or "_"
            items.append({
                "kind": "category",
                "id": cid,
                "title": row.get("name") or "",
                "slug": row.get("slug") or "",
                "description": row.get("desc") or "",
                "url": f"{ORIGIN}/c/{encode_path_segments(slug)}/{cid}" if cid else "",
                "source": source,
            })
    for row in data.get("users") or []:
        if isinstance(row, dict):
            uid = row.get("id")
            items.append({
                "kind": "user",
                "id": uid,
                "username": row.get("username") or "",
                "nickname": row.get("nickname") or None,
                "bio": row.get("bio") or None,
                "url": f"{ORIGIN}/u/{uid}" if uid else "",
                "source": source,
            })

    pagination = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
    failed_scopes = [str(s) for s in (data.get("failedScopes") or []) if s]
    totals = (
        f"话题 {data.get('total', 0)}、课程 {data.get('coursesTotal', 0)}、"
        f"分类 {data.get('categoriesTotal', 0)}、用户 {data.get('usersTotal', 0)}"
    )
    page_info = f"第 {pagination.get('page') or page}/{data.get('totalPages') or 1} 页"
    result = {
        "status": "partial" if failed_scopes else "ok",
        "scope": f"搜索「{cleaned}」（范围 {scope}）：{totals}；{page_info}",
        "page": pagination.get("page") or page,
        "has_next": bool(pagination.get("hasNext")),
        "next_page": pagination.get("nextPage") if pagination.get("hasNext") else None,
        "items": items,
    }
    if failed_scopes:
        result["failed_scopes"] = failed_scopes
        result["errors"] = [{"scope": name, "detail": "该搜索索引暂时不可用"} for name in failed_scopes]
        result["detail"] = f"部分搜索索引不可用（{', '.join(failed_scopes)}），其余结果已保留"
    return result
