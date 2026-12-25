from tongji_cli.common import QueryUnavailable
from tongji_cli.yourtj.api import (
    ORIGIN,
    format_author,
    format_credit,
    plain_text,
    public_api_get,
)


def _format_rating(value):
    if value is None:
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _format_course_card(row, source):
    cid = row.get("id")
    item = {
        "id": cid,
        "code": row.get("primaryCode") or "",
        "title": row.get("name") or "",
        "department": row.get("department") or "",
        "credit": format_credit(row.get("creditX10")),
        "teacher": row.get("teacherName") or None,
        "instructors": row.get("instructors") or [],
        "recent_terms": row.get("recentTerms") or [],
        "rating_avg": _format_rating(row.get("ratingAvg")),
        "review_count": row.get("reviewCount", 0),
        "url": f"{ORIGIN}/courses/{cid}" if cid else "",
        "source": source,
    }
    if row.get("aliases"):
        item["aliases"] = row["aliases"]
    return item


def courses(
    *,
    keyword=None,
    departments=None,
    terms=None,
    campuses=None,
    instructors=None,
    with_reviews=False,
    sort="default",
    page=1,
    size=20,
):
    if page < 1:
        raise QueryUnavailable("页码须为大于等于 1 的整数")
    if not (1 <= size <= 50):
        raise QueryUnavailable("--size 须在 1 到 50 之间")
    params = [("page", page), ("size", size)]
    if keyword and keyword.strip():
        params.append(("keyword", keyword.strip()))
    for dept in departments or ():
        if dept and dept.strip():
            params.append(("department", dept.strip()))
    for term in terms or ():
        if term and term.strip():
            params.append(("term", term.strip()))
    for campus in campuses or ():
        if campus and campus.strip():
            params.append(("campus", campus.strip()))
    for inst in instructors or ():
        if inst and inst.strip():
            params.append(("instructor", inst.strip()))
    if with_reviews:
        params.append(("onlyWithReviews", "true"))
    if sort == "rating":
        params.append(("sortBy", "rating"))

    data, source = public_api_get("/api/forum/courses", params=params)
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        raise QueryUnavailable("YourTJ 课程目录未返回预期的列表结构")
    items = [_format_course_card(row, source) for row in data["list"] if isinstance(row, dict)]
    total = data.get("total", len(items))
    has_next = bool(data.get("hasNext"))
    suffix = "（还有下一页）" if has_next else "（已到末页）"
    return {
        "status": "ok",
        "scope": f"共匹配 {total} 门课程，第 {data.get('page') or page} 页{suffix}",
        "total": total,
        "page": data.get("page") or page,
        "size": data.get("size") or size,
        "has_next": has_next,
        "items": items,
    }


def _format_related_card(row):
    cid = row.get("id")
    item = {
        "id": cid,
        "code": row.get("primaryCode") or "",
        "title": row.get("name") or "",
        "department": row.get("department") or "",
        "rating_avg": _format_rating(row.get("ratingAvg")) if row.get("ratingCount") else None,
        "review_count": row.get("reviewCount", 0),
        "url": f"{ORIGIN}/courses/{cid}" if cid else "",
    }
    if row.get("teacherName"):
        item["teacher"] = row["teacherName"]
    elif row.get("instructors"):
        item["instructors"] = row["instructors"]
    return item


def _format_rating_distribution(raw):
    if not isinstance(raw, list) or len(raw) != 5:
        return None
    return {f"{idx}星": count for idx, count in enumerate(raw, start=1)}


def course_show(course_id):
    if course_id < 1:
        raise QueryUnavailable("课程 ID 须为正整数")
    detail, source = public_api_get(f"/api/forum/courses/{course_id}")
    if not isinstance(detail, dict) or not detail.get("id"):
        raise QueryUnavailable("YourTJ 未返回预期的课程详情结构")

    errors = []
    related = None
    try:
        related, _ = public_api_get(f"/api/forum/courses/{course_id}/related")
    except QueryUnavailable as error:
        errors.append({"source": f"{ORIGIN}/api/forum/courses/{course_id}/related", "detail": str(error)})

    summary_resp = None
    try:
        # 必须携带 check=true，只读缓存状态，不触发 AI 生成或消耗限流配额。
        summary_resp, _ = public_api_get(f"/api/forum/courses/{course_id}/summary", params={"check": True})
    except QueryUnavailable as error:
        errors.append({"source": f"{ORIGIN}/api/forum/courses/{course_id}/summary?check=true", "detail": str(error)})

    offerings = []
    for off in detail.get("offerings") or []:
        if not isinstance(off, dict):
            continue
        offerings.append({
            "offering_id": off.get("id"),
            "term": off.get("termCode") or "",
            "term_name": off.get("termName") or None,
            "campus": off.get("campus") or None,
            "faculty": off.get("faculty") or None,
            "class_code": off.get("classCode") or None,
            "class_name": off.get("className") or None,
            "instructors": off.get("instructors") or [],
            "rating_avg": _format_rating(off.get("ratingAvg")),
            "review_count": off.get("reviewCount", 0),
        })

    record = {
        "id": detail["id"],
        "code": detail.get("primaryCode") or "",
        "title": detail.get("name") or "",
        "department": detail.get("department") or "",
        "credit": format_credit(detail.get("creditX10")),
        "teacher": detail.get("teacherName") or None,
        "review_scope": detail.get("reviewScope") or None,
        "rating_avg": _format_rating(detail.get("ratingAvg")),
        "review_count": detail.get("reviewCount", 0),
        "url": f"{ORIGIN}/courses/{detail['id']}",
        "source": source,
    }
    if detail.get("teamInstructors"):
        record["team_instructors"] = detail["teamInstructors"]
    if detail.get("legacyNames"):
        record["legacy_names"] = detail["legacyNames"]
    if detail.get("aliases"):
        record["aliases"] = detail["aliases"]
    dist = _format_rating_distribution(detail.get("ratingDistribution"))
    if dist is not None:
        record["rating_distribution"] = dist
    record["offerings"] = offerings

    if isinstance(summary_resp, dict):
        summary_status = summary_resp.get("status")
        record["ai_summary_status"] = summary_status
        summary_obj = summary_resp.get("summary")
        if summary_status in {"cached", "generated"} and isinstance(summary_obj, dict):
            ai_summary = {
                "consensus": summary_obj.get("consensus") or "",
                "keywords": summary_obj.get("keywords") or [],
                "pros": summary_obj.get("pros") or [],
                "cons": summary_obj.get("cons") or [],
                "generated_at": summary_resp.get("generatedAt"),
                "model": summary_resp.get("model"),
            }
            reps = summary_obj.get("representativeReviews")
            if isinstance(reps, list) and reps:
                ai_summary["representative_reviews"] = [
                    {"sentiment": r.get("sentiment"), "excerpt": r.get("excerpt")}
                    for r in reps if isinstance(r, dict)
                ]
            record["ai_summary"] = ai_summary

    if isinstance(related, dict):
        teacher_others = [_format_related_card(r) for r in (related.get("teacherOtherCourses") or []) if isinstance(r, dict)]
        same_others = [_format_related_card(r) for r in (related.get("sameCourseOtherTeachers") or []) if isinstance(r, dict)]
        if teacher_others:
            record["teacher_other_courses"] = teacher_others
        if same_others:
            record["same_course_other_teachers"] = same_others

    result = {
        "status": "partial" if errors else "ok",
        "scope": f"课程 #{record['id']}《{record['title']}》，共 {len(offerings)} 个开课记录",
        "items": [record],
    }
    if errors:
        result["errors"] = errors
        result["detail"] = "课程基础信息已读取，但部分附属信息（关联课程或 AI 摘要预检）未能获取"
    return result


def course_reviews(course_id, *, offering_id=None, cursor=None, limit=20):
    if course_id < 1:
        raise QueryUnavailable("课程 ID 须为正整数")
    if offering_id is not None and offering_id < 1:
        raise QueryUnavailable("--offering 须为正整数")
    if not (1 <= limit <= 50):
        raise QueryUnavailable("--limit 须在 1 到 50 之间")

    params = {"pageSize": limit}
    if offering_id is not None:
        params["offeringId"] = offering_id
    if cursor:
        params["cursor"] = cursor
    data, source = public_api_get(f"/api/forum/courses/{course_id}/reviews", params=params)
    if not isinstance(data, dict) or not isinstance(data.get("list"), list):
        raise QueryUnavailable("YourTJ 课程评价未返回预期的列表结构")

    items = []
    for row in data["list"]:
        if not isinstance(row, dict):
            continue
        author_obj = row.get("author") if isinstance(row.get("author"), dict) else {}
        body = (row.get("content") or "").strip() or plain_text(row.get("contentHtml") or "")
        items.append({
            "id": row.get("id"),
            "offering_id": row.get("offeringId"),
            "rating": row.get("rating"),
            "author": format_author(author_obj, is_anonymous=True),
            "author_kind": author_obj.get("kind") or "anonymous",
            "helpful_count": row.get("helpfulCount", 0),
            "dislike_count": row.get("dislikeCount", 0),
            "created_at": row.get("createdAt"),
            "updated_at": row.get("updatedAt"),
            "body": body,
            "source": source,
        })

    total = data.get("total", len(items))
    next_cursor = data.get("nextCursor") or None
    suffix = f"；还有下一页（--cursor {next_cursor}）" if next_cursor else ""
    return {
        "status": "ok",
        "scope": f"课程 #{course_id} 共 {total} 条可见评价，本次返回 {len(items)} 条{suffix}",
        "total": total,
        "next_cursor": next_cursor,
        "items": items,
    }
