from tongji_cli.common import QueryUnavailable
from tongji_cli.yourtj.api import ORIGIN, public_pk_get, public_pk_post


WEEKDAYS = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
PK_SECTION_GROUPS = {
    1: "第 1-2 节",
    2: "第 3-4 节",
    3: "第 5-6 节",
    4: "第 7-8 节",
    5: "第 9 节",
    6: "第 10-12 节",
}


def terms():
    rows, source = public_pk_get("/api/pk/calendars")
    if not isinstance(rows, list):
        raise QueryUnavailable("YourTJ PK 学期目录未返回预期列表")
    latest_update = None
    errors = []
    try:
        latest_update, _ = public_pk_get("/api/pk/latest-update")
    except QueryUnavailable as error:
        errors.append({"source": f"{ORIGIN}/api/pk/latest-update", "detail": str(error)})

    items = [
        {
            "calendar_id": row.get("calendarId"),
            "term": row.get("calendarName") or "",
            "start_date": row.get("startDate"),
            "end_date": row.get("endDate"),
            "source": source,
        }
        for row in rows
        if isinstance(row, dict)
    ]
    suffix = f"；最近同步日期 {latest_update}" if latest_update else ""
    result = {
        "status": "partial" if errors else "ok",
        "scope": f"PK 排课学期目录（共 {len(items)} 个学期{suffix}）",
        "items": items,
    }
    if latest_update:
        result["latest_update"] = latest_update
    if errors:
        result["errors"] = errors
        result["detail"] = "学期列表已读取，但最近同步时间未能核实"
    return result


def _resolve_term(term_id):
    if term_id is not None:
        if term_id < 1:
            raise QueryUnavailable("--term 学期编号须为正整数")
        return term_id, f"calendarId={term_id}"
    rows, _ = public_pk_get("/api/pk/calendars")
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict) or not rows[0].get("calendarId"):
        raise QueryUnavailable("未能从 YourTJ PK 获取默认最新学期编号，请使用 --term 手动指定")
    return int(rows[0]["calendarId"]), rows[0].get("calendarName") or f"calendarId={rows[0]['calendarId']}"


def campuses():
    rows, source = public_pk_get("/api/pk/campuses")
    if not isinstance(rows, list):
        raise QueryUnavailable("YourTJ PK 校区列表未返回预期结构")
    items = [
        {
            "campus_id": row.get("campusId"),
            "campus": row.get("campusName") or "",
            "source": source,
        }
        for row in rows
        if isinstance(row, dict)
    ]
    return {"status": "ok", "scope": f"PK 校区字典，共 {len(items)} 项", "items": items}


def faculties():
    rows, source = public_pk_get("/api/pk/faculties")
    if not isinstance(rows, list):
        raise QueryUnavailable("YourTJ PK 学院列表未返回预期结构")
    items = [
        {
            "faculty_id": row.get("facultyId"),
            "faculty": row.get("facultyName") or "",
            "source": source,
        }
        for row in rows
        if isinstance(row, dict)
    ]
    return {"status": "ok", "scope": f"PK 开课学院字典，共 {len(items)} 项", "items": items}


def section_times():
    data, source = public_pk_get("/api/pk/section-times")
    raw_list = data.get("sectionTimes") if isinstance(data, dict) else None
    if not isinstance(raw_list, list):
        raise QueryUnavailable("YourTJ PK 节次时间表未返回预期结构")
    items = [
        {
            "section": row.get("section"),
            "start_time": row.get("start"),
            "end_time": row.get("end"),
            "source": source,
        }
        for row in raw_list
        if isinstance(row, dict)
    ]
    max_rows = data.get("maxRowsDefault")
    return {
        "status": "ok",
        "scope": f"PK 节次时间表（共 {len(items)} 节，默认行数 {max_rows}）",
        "items": items,
    }


def majors(*, grade, term=None):
    if grade < 1:
        raise QueryUnavailable("--grade 年级须为正整数，例如 2024")
    body = {"grade": grade}
    if term is not None:
        if term < 1:
            raise QueryUnavailable("--term 学期编号须为正整数")
        body["calendarId"] = term
    rows, source = public_pk_post("/api/pk/majors", body)
    if not isinstance(rows, list):
        raise QueryUnavailable("YourTJ PK 专业列表未返回预期结构")
    items = [
        {
            "code": row.get("code") or "",
            "title": row.get("name") or "",
            "source": source,
        }
        for row in rows
        if isinstance(row, dict)
    ]
    term_note = f"、学期 {term}" if term is not None else ""
    return {
        "status": "ok",
        "scope": f"PK {grade} 级专业列表{term_note}，共 {len(items)} 项",
        "items": items,
    }


def _format_pk_course_summary(row, source):
    campus = row.get("campus") or row.get("campus_list") or []
    return {
        "code": row.get("courseCode") or "",
        "title": row.get("courseName") or "",
        "faculty": row.get("facultyI18n") or row.get("faculty") or "",
        "credit": row.get("credit"),
        "course_nature": row.get("courseNature") or [],
        "campus": campus,
        "source": source,
    }


def search(
    *,
    term=None,
    name=None,
    code=None,
    teacher=None,
    teacher_code=None,
    campus=None,
    faculty=None,
):
    filters = {
        "courseName": (name or "").strip(),
        "courseCode": (code or "").strip(),
        "teacherName": (teacher or "").strip(),
        "teacherCode": (teacher_code or "").strip(),
        "campus": (campus or "").strip(),
        "faculty": (faculty or "").strip(),
    }
    active = {k: v for k, v in filters.items() if v}
    if not active:
        raise QueryUnavailable("请至少提供一个检索条件（--name / --code / --teacher / --teacher-code / --campus / --faculty）")
    cal_id, term_label = _resolve_term(term)
    body = {"calendarId": cal_id, **active}
    data, source = public_pk_post("/api/pk/course-search", body)
    raw_courses = data.get("courses") if isinstance(data, dict) else None
    if not isinstance(raw_courses, list):
        raise QueryUnavailable("YourTJ PK 课程检索未返回预期结构")
    items = [_format_pk_course_summary(row, source) for row in raw_courses if isinstance(row, dict)]
    size_limit = data.get("sizeLimit") or 100
    cap_note = f"（已达单次上限 {size_limit} 条，可补充条件进一步缩小）" if len(items) >= size_limit else ""
    return {
        "status": "ok",
        "scope": f"PK 课程检索（{term_label}）：命中 {len(items)} 门课程{cap_note}",
        "calendar_id": cal_id,
        "size_limit": size_limit,
        "items": items,
    }


def _format_teachers(raw_teachers):
    if not isinstance(raw_teachers, list):
        return []
    out = []
    for t in raw_teachers:
        if isinstance(t, dict):
            name = (t.get("teacherName") or "").strip()
            code = (t.get("teacherCode") or "").strip()
            if name and code:
                out.append(f"{name} ({code})")
            elif name or code:
                out.append(name or code)
        elif t:
            out.append(str(t))
    return out


def _format_arrangements(raw_arrangements):
    if not isinstance(raw_arrangements, list):
        return []
    out = []
    for arr in raw_arrangements:
        if not isinstance(arr, dict):
            continue
        text = (arr.get("arrangementText") or "").strip()
        if text:
            out.append(text)
            continue
        parts = []
        day = arr.get("occupyDay")
        if day in WEEKDAYS:
            parts.append(WEEKDAYS[day])
        times = arr.get("occupyTime")
        if isinstance(times, list) and times:
            parts.append(f"第{times[0]}-{times[-1]}节" if len(times) > 1 else f"第{times[0]}节")
        room = (arr.get("occupyRoom") or "").strip()
        if room:
            parts.append(room)
        if parts:
            out.append(" ".join(parts))
    return out


def _format_teaching_class(row):
    item = {
        "class_code": row.get("code") or "",
        "campus": row.get("campus") or None,
        "teaching_language": row.get("teachingLanguage") or None,
        "teachers": _format_teachers(row.get("teachers")),
        "arrangements": _format_arrangements(row.get("arrangementInfo")),
    }
    if row.get("teachingClassId") is not None:
        item["teaching_class_id"] = row["teachingClassId"]
    if row.get("isExclusive") is not None:
        item["is_exclusive"] = bool(row["isExclusive"])
    return item


def by_major(*, grade, major, term=None):
    if grade < 1:
        raise QueryUnavailable("--grade 年级须为正整数")
    major_code = (major or "").strip()
    if not major_code:
        raise QueryUnavailable("--major 专业代码不能为空")
    cal_id, term_label = _resolve_term(term)
    rows, source = public_pk_post(
        "/api/pk/courses-by-major",
        {"calendarId": cal_id, "grade": grade, "code": major_code},
    )
    if not isinstance(rows, list):
        raise QueryUnavailable("YourTJ PK 专业计划课程未返回预期结构")

    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        classes = [
            _format_teaching_class(cls)
            for cls in (row.get("courses") or [])
            if isinstance(cls, dict)
        ]
        items.append({
            "code": row.get("courseCode") or "",
            "title": row.get("courseName") or "",
            "faculty": row.get("facultyI18n") or row.get("faculty") or "",
            "credit": row.get("credit"),
            "grade": row.get("grade"),
            "course_nature": row.get("courseNature") or [],
            "classes": classes,
            "source": source,
        })
    return {
        "status": "ok",
        "scope": f"PK 专业计划课（{term_label}，{grade} 级专业 {major_code}）：共 {len(items)} 门课程",
        "calendar_id": cal_id,
        "items": items,
    }


def by_slot(*, day, section, term=None, include_all=False):
    if day not in WEEKDAYS:
        raise QueryUnavailable("--day 须为 1 到 7（周一至周日）")
    if section not in PK_SECTION_GROUPS:
        raise QueryUnavailable("--section 须为 1 到 6（对应 1-2 / 3-4 / 5-6 / 7-8 / 9 / 10-12 节）")
    cal_id, term_label = _resolve_term(term)
    data, source = public_pk_post(
        "/api/pk/courses-by-time",
        {
            "calendarId": cal_id,
            "day": day,
            "section": section,
            "includeAll": bool(include_all),
        },
    )
    if not isinstance(data, dict) or not isinstance(data.get("courses"), list):
        raise QueryUnavailable("YourTJ PK 按时段查课未返回预期结构")

    auxiliary_ready = data.get("auxiliaryReady", True)
    items = [_format_pk_course_summary(row, source) for row in data["courses"] if isinstance(row, dict)]
    mode = "全部课程性质" if include_all else "默认选课筛选范围"
    scope = f"PK 按时段查课（{term_label}，{WEEKDAYS[day]} {PK_SECTION_GROUPS[section]}，{mode}）：共 {len(items)} 门课程"
    result = {
        "status": "ok",
        "scope": scope,
        "calendar_id": cal_id,
        "auxiliary_ready": bool(auxiliary_ready),
        "items": items,
    }
    if auxiliary_ready is False:
        result["status"] = "partial" if items else "unverified"
        result["detail"] = "PK 时段索引尚未就绪（auxiliaryReady=false），当前结果可能不完整"
    return result


def detail(course_code, *, term=None, with_reviews=False):
    cleaned = (course_code or "").strip()
    if not cleaned:
        raise QueryUnavailable("请提供课程代码")
    cal_id, term_label = _resolve_term(term)
    rows, source = public_pk_post(
        "/api/pk/course-details",
        {"calendarId": cal_id, "courseCode": cleaned},
    )
    if not isinstance(rows, list):
        raise QueryUnavailable("YourTJ PK 教学班明细未返回预期结构")

    classes = [_format_teaching_class(row) for row in rows if isinstance(row, dict)]
    record = {
        "code": cleaned,
        "calendar_id": cal_id,
        "term": term_label,
        "classes": classes,
        "source": source,
    }

    errors = []
    if with_reviews:
        try:
            brief, _ = public_pk_get(
                "/api/pk/course-review-brief",
                params={"courseCode": cleaned, "calendarId": cal_id},
            )
            if isinstance(brief, dict):
                record["review_brief"] = {
                    "course_id": brief.get("courseId"),
                    "title": brief.get("courseName") or None,
                    "teacher": brief.get("teacherName") or None,
                    "rating_avg": brief.get("ratingAvg"),
                    "review_count": brief.get("reviewCount", 0),
                    "classes": [
                        {
                            "class_code": c.get("classCode") or "",
                            "offering_id": c.get("offeringId"),
                            "teachers": c.get("teachers") or [],
                            "rating_avg": c.get("ratingAvg"),
                            "review_count": c.get("reviewCount", 0),
                        }
                        for c in (brief.get("classes") or [])
                        if isinstance(c, dict)
                    ],
                }
        except QueryUnavailable as error:
            errors.append({"source": f"{ORIGIN}/api/pk/course-review-brief", "detail": str(error)})

    result = {
        "status": "partial" if errors else "ok",
        "scope": f"PK 课程 {cleaned}（{term_label}）：共 {len(classes)} 个教学班",
        "items": [record],
    }
    if errors:
        result["errors"] = errors
        result["detail"] = "教学班明细已读取，但评课摘要未能获取"
    return result
