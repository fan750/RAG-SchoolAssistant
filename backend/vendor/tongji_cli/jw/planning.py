"""Read-only comparisons against the selected personal timetable."""

import re

from tongji_cli.common import QueryUnavailable
from tongji_cli.jw.timetable import schedule_slots
from tongji_cli.yourtj import courses


def occupied(schedule):
    result = set()
    for day, period, weeks in schedule_slots(schedule or ""):
        bounds = period.split("-")
        for section in range(int(bounds[0]), int(bounds[-1]) + 1):
            result.update((day, week, section) for week in weeks)
    return result


def review_match(row):
    # A teaching class can recur with different instructors across terms.
    code = (row.get("新课程序号") or row.get("课程序号") or "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9]{3,32}", code):
        return None
    names = re.sub(r"[（(]\d+[)）]", " ", row.get("教师") or "")
    teachers = set(re.findall(r"[^\s,，、;；]+", names))
    if not teachers or not row.get("课程名称"):
        return None
    data = courses.courses(keyword=code, size=50)
    matches = []
    for card in data["items"]:
        if code not in [card.get("code"), *card.get("aliases", [])]:
            continue
        if card["title"] != row["课程名称"] or not card.get("id"):
            continue
        if set(card.get("instructors") or [card.get("teacher")]) == teachers:
            matches.append(card)
    if len(matches) != 1:
        return None
    card = matches[0]
    return {"course_id": card["id"], "review_count": card["review_count"],
            "rating_avg": card["rating_avg"] if card["review_count"] else None, "url": card["url"]}


def plan_term(rows, slot, with_reviews):
    candidate = occupied(slot) if slot is not None else None
    items = []
    errors = []
    unavailable = False
    for row in rows:
        item = dict(row)
        items.append(item)
        if candidate is not None:
            try:
                overlap = candidate & occupied(row.get("上课时间"))
                item["冲突时段"] = [f"星期{d} 第{w}周 第{s}节" for d, w, s in sorted(overlap)]
            except QueryUnavailable as error:
                item["冲突时段"] = None
                errors.append({"课程名称": row.get("课程名称"), "detail": str(error)})
        if with_reviews and not unavailable:
            try:
                brief = review_match(row)
            except (QueryUnavailable, OSError, KeyError, TypeError, ValueError) as error:
                unavailable = True
                errors.append({"detail": f"已停止查询后续评课：{error}"})
                continue
            if brief:
                item["review_brief"] = brief
            else:
                errors.append({"课程名称": row.get("课程名称"), "detail": "未能在 YourTJ 首页结果中唯一匹配教学班与教师"})
    return {"status": "partial" if errors else "ok", "items": items, "errors": errors}
