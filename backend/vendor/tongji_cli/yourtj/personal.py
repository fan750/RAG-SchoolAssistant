from tongji_cli.common import QueryUnavailable
from tongji_cli.yourtj.api import (
    ORIGIN,
    LoginRequired,
    absolute_url,
    format_author,
    plain_text,
    session_api_get,
    session_api_post,
    session_page_json,
)


NOTIFICATION_CATEGORIES = ("all", "mentions", "replies", "likes", "following", "system")
INBOX_MAIL_FILTERS = ("all", "unread", "claimable", "archived")
CHAT_MSG_TYPES = {1: "text", 2: "image", 3: "voice"}


def unread(context):
    data, source = session_api_get(context, "/api/forum/unread-status")
    if not isinstance(data, dict):
        raise QueryUnavailable("YourTJ 未读状态未返回预期结构")
    record = {
        "notifications": bool(data.get("notifications")),
        "notification_count": data.get("notificationCount"),
        "messages": bool(data.get("messages")),
        "message_count": data.get("messageCount"),
        "inbox_mail": bool(data.get("inboxMail")),
        "inbox_unread_count": data.get("unreadCount"),
        "inbox_claimable": bool(data.get("claimable")),
        "moderation_reports": bool(data.get("moderationReports")),
        "badge_style": data.get("badgeStyle"),
        "badge_categories": data.get("badgeCategories") or [],
        "source": source,
    }
    if data.get("latestNotificationType"):
        record["latest_notification_type"] = data["latestNotificationType"]
    if data.get("latestUnreadId"):
        record["latest_unread_id"] = data["latestUnreadId"]
    return {
        "status": "ok",
        "scope": "本人 YourTJ 未读概览",
        "items": [record],
    }


def notifications(context, *, category="all", unread_only=False, cursor=None, limit=20):
    if category not in NOTIFICATION_CATEGORIES:
        raise QueryUnavailable(f"不支持的通知分类：{category}")
    if cursor is not None and cursor < 0:
        raise QueryUnavailable("--cursor 须为非负整数")
    if not (1 <= limit <= 50):
        raise QueryUnavailable("--limit 须在 1 到 50 之间")

    params = {"category": category, "limit": limit}
    if unread_only:
        params["filter"] = "unread"
    if cursor:
        params["cursor"] = cursor
    data, source = session_api_get(context, "/api/forum/notifications", params=params)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise QueryUnavailable("YourTJ 通知列表未返回预期结构")

    items = []
    for row in data["items"]:
        if not isinstance(row, dict):
            continue
        topic = row.get("topic") if isinstance(row.get("topic"), dict) else {}
        item = {
            "id": row.get("id"),
            "event_type": row.get("eventType") or "",
            "is_read": bool(row.get("isRead")),
            "created_at": row.get("createdAt"),
            "title": row.get("title") or "",
            "content": row.get("content") or "",
            "actor": format_author(row.get("actor")),
            "source": source,
        }
        if topic.get("id"):
            item["topic_id"] = topic["id"]
        if topic.get("title"):
            item["topic_title"] = topic["title"]
        if topic.get("url"):
            item["url"] = absolute_url(topic["url"])
        items.append(item)

    has_next = bool(data.get("hasNext"))
    next_cursor = data.get("nextCursor") if has_next else None
    unread_count = data.get("unreadCount")
    filter_label = "仅未读" if unread_only else "全部"
    suffix = f"；还有下一页（--cursor {next_cursor}）" if next_cursor else ""
    return {
        "status": "ok",
        "scope": f"通知（分类 {category}，{filter_label}，当前未读 {unread_count} 条，本次返回 {len(items)} 条{suffix}）",
        "unread_count": unread_count,
        "has_next": has_next,
        "next_cursor": next_cursor,
        "items": items,
    }


def my_content(context, content_type, *, cursor=None, limit=20):
    if content_type not in {"topic", "post"}:
        raise QueryUnavailable("内容类型须为 topic 或 post")
    if cursor is not None and cursor < 0:
        raise QueryUnavailable("--cursor 须为非负整数")
    if not (1 <= limit <= 30):
        raise QueryUnavailable("--limit 须在 1 到 30 之间")

    params = {"contentType": content_type, "limit": limit}
    if cursor:
        params["cursorId"] = cursor
    data, source = session_api_get(context, "/api/forum/user/my-content", params=params)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise QueryUnavailable("YourTJ 本人内容列表未返回预期结构")

    items = []
    for row in data["items"]:
        if not isinstance(row, dict):
            continue
        item = {
            "id": row.get("id"),
            "content_type": row.get("contentType") or content_type,
            "title": row.get("title") or "",
            "created_at": row.get("createdAt"),
            "process_status": row.get("processStatus"),
            "has_published_version": bool(row.get("hasPublishedVersion")),
            "source": source,
        }
        if row.get("excerpt"):
            item["excerpt"] = row["excerpt"]
        elif row.get("content"):
            item["body"] = row["content"]
        if row.get("topicId"):
            item["topic_id"] = row["topicId"]
            post_no = row.get("postNo")
            if post_no:
                item["post_no"] = post_no
                item["url"] = f"{ORIGIN}/p/post/{row['topicId']}/{post_no}"
            else:
                item["url"] = f"{ORIGIN}/p/post/{row['topicId']}"
        elif content_type == "topic" and row.get("id"):
            item["url"] = f"{ORIGIN}/p/post/{row['id']}"
        items.append(item)

    has_more = bool(data.get("hasMore"))
    next_cursor = data.get("nextCursorId") if has_more else None
    label = "发帖" if content_type == "topic" else "回复"
    suffix = f"；还有下一页（--cursor {next_cursor}）" if next_cursor else ""
    return {
        "status": "ok",
        "scope": f"本人已发布{label}：本次返回 {len(items)} 条{suffix}",
        "has_more": has_more,
        "next_cursor": next_cursor,
        "items": items,
    }


def _viewer_id(context):
    payload, _ = session_page_json(context, "/notifications")
    layout = payload.get("layout") if isinstance(payload, dict) else None
    viewer = layout.get("viewer") if isinstance(layout, dict) else None
    if not isinstance(viewer, dict) or not viewer.get("isAuthenticated") or not viewer.get("id"):
        raise LoginRequired("YourTJ 未登录或无法识别当前用户身份，请运行 tongji login --site yourtj")
    return int(viewer["id"])


def bookmarks(context, *, page=1):
    if page < 1:
        raise QueryUnavailable("页码须为大于等于 1 的整数")
    uid = _viewer_id(context)
    params = {"page": page} if page > 1 else None
    payload, source = session_page_json(context, f"/u/{uid}/bookmarks", params=params)
    props = payload.get("props")
    if not isinstance(props, dict) or not isinstance(props.get("bookmarks"), list):
        raise QueryUnavailable("YourTJ 收藏页面未返回预期结构")

    items = []
    for row in props["bookmarks"]:
        if not isinstance(row, dict):
            continue
        item = {
            "id": row.get("id"),
            "type": row.get("type") or "",
            "topic_id": row.get("topicId"),
            "title": row.get("title") or "",
            "author": format_author(row.get("author")),
            "bookmarked_at": row.get("bookmarkedAt"),
            "url": absolute_url(row.get("url")),
            "source": source,
        }
        if row.get("postId"):
            item["post_id"] = row["postId"]
        if row.get("postNo"):
            item["post_no"] = row["postNo"]
        if row.get("excerpt"):
            item["excerpt"] = row["excerpt"]
        items.append(item)

    pagination = props.get("pagination") if isinstance(props.get("pagination"), dict) else {}
    has_next = bool(pagination.get("hasNext"))
    suffix = "（还有下一页）" if has_next else "（已到末页）"
    return {
        "status": "ok",
        "scope": f"本人收藏，第 {pagination.get('page') or page} 页，共 {len(items)} 项{suffix}",
        "page": pagination.get("page") or page,
        "has_next": has_next,
        "next_page": pagination.get("nextPage") if has_next else None,
        "items": items,
    }


def drafts(context, *, page=1):
    if page < 1:
        raise QueryUnavailable("页码须为大于等于 1 的整数")
    params = {"page": page} if page > 1 else None
    payload, source = session_page_json(context, "/drafts", params=params)
    props = payload.get("props")
    if not isinstance(props, dict) or not isinstance(props.get("drafts"), list):
        raise QueryUnavailable("YourTJ 草稿箱未返回预期结构")

    items = []
    for row in props["drafts"]:
        if not isinstance(row, dict):
            continue
        cats = [
            c.get("name")
            for c in (row.get("categories") or [])
            if isinstance(c, dict) and c.get("name")
        ]
        item = {
            "id": row.get("id"),
            "title": row.get("title") or "",
            "categories": cats,
            "created_at": row.get("createdAt"),
            "updated_at": row.get("updatedAt"),
            "edit_url": absolute_url(row.get("editUrl")),
            "source": source,
        }
        if row.get("description"):
            item["excerpt"] = row["description"]
        items.append(item)

    pagination = props.get("pagination") if isinstance(props.get("pagination"), dict) else {}
    has_next = bool(pagination.get("hasNext"))
    total = props.get("total", len(items))
    suffix = "（还有下一页）" if has_next else "（已到末页）"
    return {
        "status": "ok",
        "scope": f"本人草稿箱（总计 {total} 篇），第 {pagination.get('page') or page} 页{suffix}",
        "total": total,
        "page": pagination.get("page") or page,
        "has_next": has_next,
        "next_page": pagination.get("nextPage") if has_next else None,
        "items": items,
    }


def messages(context):
    payload, source = session_page_json(context, "/messages")
    props = payload.get("props")
    if not isinstance(props, dict) or not isinstance(props.get("conversations"), list):
        raise QueryUnavailable("YourTJ 私信会话列表未返回预期结构")

    items = []
    for row in props["conversations"]:
        if not isinstance(row, dict):
            continue
        item = {
            "conv_id": row.get("convId"),
            "peer_id": row.get("peerId"),
            "peer_username": row.get("peerUsername") or "",
            "peer_nickname": row.get("peerNickname") or None,
            "last_message": row.get("lastMsg") or "",
            "last_message_time": row.get("lastMsgTime"),
            "unread_count": row.get("unreadCount", 0),
            "url": absolute_url(row.get("peerUrl")),
            "source": source,
        }
        items.append(item)
    return {
        "status": "ok",
        "scope": f"本人私信会话，共 {len(items)} 个对话",
        "items": items,
    }


def message_show(context, conv_id, *, before_id=None, limit=30):
    if conv_id < 1:
        raise QueryUnavailable("会话 ID 须为正整数")
    if before_id is not None and before_id < 1:
        raise QueryUnavailable("--before 消息 ID 须为正整数")
    if not (1 <= limit <= 100):
        raise QueryUnavailable("--limit 须在 1 到 100 之间")

    body = {"convId": conv_id, "limit": limit}
    if before_id is not None:
        body["beforeId"] = before_id
    data, source = session_api_post(context, "/api/forum/chat/messages", body)
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        raise QueryUnavailable("YourTJ 私信记录未返回预期结构")

    items = []
    for row in data["list"]:
        if not isinstance(row, dict):
            continue
        item = {
            "id": row.get("id"),
            "sender_id": row.get("senderId"),
            "is_self": bool(row.get("isSelf")),
            "msg_type": CHAT_MSG_TYPES.get(row.get("msgType"), str(row.get("msgType"))),
            "is_read": bool(row.get("isRead")),
            "created_at": row.get("createdAt"),
            "body": row.get("content") or "",
            "source": source,
        }
        if row.get("replyToMessageId"):
            item["reply_to_message_id"] = row["replyToMessageId"]
        items.append(item)

    has_more = bool(data.get("hasMoreBefore"))
    next_before = data.get("nextBeforeId") if has_more else None
    suffix = f"；还有更早消息（--before {next_before}）" if next_before else ""
    return {
        "status": "ok",
        "scope": f"私信会话 #{conv_id}：返回 {len(items)} 条消息{suffix}",
        "has_more_before": has_more,
        "next_before_id": next_before,
        "latest_id": data.get("latestId"),
        "items": items,
    }


def inbox_mail_list(context, *, mail_filter="all", cursor=None, limit=20):
    if mail_filter not in INBOX_MAIL_FILTERS:
        raise QueryUnavailable(f"不支持的站内信筛选条件：{mail_filter}")
    if cursor is not None and cursor < 0:
        raise QueryUnavailable("--cursor 须为非负整数")
    if not (1 <= limit <= 50):
        raise QueryUnavailable("--limit 须在 1 到 50 之间")

    body = {"filter": mail_filter, "limit": limit}
    if cursor:
        body["cursor"] = cursor
    data, source = session_api_post(context, "/api/inbox-mail/list", body)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise QueryUnavailable("YourTJ 官方站内信列表未返回预期结构")

    items = []
    for row in data["items"]:
        if not isinstance(row, dict):
            continue
        item = {
            "delivery_id": row.get("deliveryId"),
            "title": row.get("title") or "",
            "summary": row.get("summary") or "",
            "created_at": row.get("createdAt"),
            "is_read": bool(row.get("isRead")),
            "is_archived": bool(row.get("isArchived")),
            "claim_state": row.get("claimState") or "",
            "claimable": bool(row.get("claimable")),
            "source": source,
        }
        if row.get("expiresAt"):
            item["expires_at"] = row["expiresAt"]
        items.append(item)

    next_cursor = data.get("nextCursor") or None
    suffix = f"；还有下一页（--cursor {next_cursor}）" if next_cursor else ""
    return {
        "status": "ok",
        "scope": f"官方站内信（筛选 {mail_filter}）：返回 {len(items)} 封{suffix}",
        "next_cursor": next_cursor,
        "items": items,
    }


def inbox_mail_show(context, delivery_id):
    if delivery_id < 1:
        raise QueryUnavailable("站内信 delivery_id 须为正整数")
    data, source = session_api_post(context, "/api/inbox-mail/detail", {"deliveryId": delivery_id})
    if not isinstance(data, dict) or not isinstance(data.get("item"), dict) or not isinstance(data.get("message"), dict):
        raise QueryUnavailable("YourTJ 官方站内信详情未返回预期结构")

    meta = data["item"]
    msg = data["message"]
    body_text = (msg.get("bodyMarkdown") or "").strip() or plain_text(msg.get("renderedHTML") or "")
    attachments = [
        {
            "id": att.get("id"),
            "key": att.get("key"),
            "kind": att.get("kind"),
            "title": att.get("name") or "",
            "description": att.get("description") or "",
            "status": att.get("status") or "",
            **({"deadline": att["deadline"]} if att.get("deadline") else {}),
        }
        for att in (data.get("attachments") or [])
        if isinstance(att, dict)
    ]
    record = {
        "delivery_id": meta.get("deliveryId") or delivery_id,
        "title": msg.get("title") or meta.get("title") or "",
        "summary": msg.get("summary") or meta.get("summary") or "",
        "created_at": meta.get("createdAt"),
        "is_read": bool(meta.get("isRead")),
        "is_archived": bool(meta.get("isArchived")),
        "claim_state": meta.get("claimState") or "",
        "claimable": bool(meta.get("claimable")),
        "body": body_text,
        "source": source,
    }
    if meta.get("expiresAt"):
        record["expires_at"] = meta["expiresAt"]
    if attachments:
        record["attachments"] = attachments
    return {
        "status": "ok",
        "scope": f"官方站内信 #{record['delivery_id']}《{record['title']}》",
        "items": [record],
    }
