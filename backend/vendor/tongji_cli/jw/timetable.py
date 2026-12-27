import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

from playwright.sync_api import Error

from tongji_cli.common import QueryUnavailable
from tongji_cli.jw.records import TIMETABLE_QUERY, query_data, term_input


SEMESTERS = "https://api.tongji.edu.cn/v1/rt/teaching_info/semester"
SEMESTER_CACHE_TTL = 24 * 60 * 60
TABLE_WAIT_SECONDS = 12


def timetable(page, day):
    return timetable_range(page, [day])[0]["items"]


def dated_days(page, days):
    for menu in ("我的课表", "我的课程", "我的课表"):
        link = page.get_by_text(menu, exact=True).first
        if link.is_visible():
            try:
                link.click(timeout=3000)
            except Error:
                raise QueryUnavailable("教务课表菜单暂不可用") from None
            if menu == "我的课表":
                break
    # One snapshot for all requested dates keeps the browser on the same visible week.
    tables = [
        table.get_by_role("row").evaluate_all("""rows => rows.map(row =>
            Array.from(row.cells, cell => cell.rowSpan !== 1 || cell.colSpan !== 1
                ? null : cell.innerText.trim()))""")
        for frame in page.frames
        for table in frame.locator("table:visible").all()
    ]
    return [{"date": day.isoformat(), "items": _courses_on_date(tables, day)} for day in days]


def _courses_on_date(tables, day):
    # 只接受带实际日期的列。周几相同不能说明当前页面属于本周。
    formats = (day.isoformat(), f"{day.year}年{day.month}月{day.day}日", f"{day.year}/{day.month}/{day.day}")
    date_pattern = re.compile(r"(?<!\d)(?:" + "|".join(map(re.escape, formats)) + r")(?!\d)")
    for rows in tables:
        for offset, headers in enumerate(rows[:-1]):
            if not headers or not re.search(r"节次|时间|节数", headers[0] or ""):
                continue
            column = next((i for i, value in enumerate(headers) if date_pattern.search(value or "")), None)
            if column is None:
                continue
            courses = []
            for cells in rows[offset + 1:]:
                if len(cells) != len(headers) or None in cells:
                    raise QueryUnavailable("教务课表含合并单元格，需核对页面格式")
                if cells[column]:
                    courses.append({"period": cells[0], "detail": cells[column]})
            return courses
    raise QueryUnavailable("尚未识别当天课表，请核对 1 系统的当前教学周和页面布局")


def graduate_timetable(page, day):
    return graduate_schedule(page, [day])["items"][0]["items"]


def timetable_range(page, days):
    return timetable_data(page, days)["items"]


def timetable_data(page, days):
    path = urlsplit(page.url).path
    if path == "/GraduateStudentTimeTable" or page.get_by_text("个人课表", exact=True).filter(visible=True).count():
        result = graduate_schedule(page, days)
    else:
        result = {"items": dated_days(page, days)}
    source = urlsplit(page.url)._replace(query="", fragment="").geturl()
    for row in result["items"]:
        row["source"] = source
    return result


def graduate_schedule(page, days):
    pending = set()
    responses = []

    def started(request):
        if request.method != "OPTIONS" and urlsplit(request.url).path == TIMETABLE_QUERY:
            pending.add(request)

    def failed(request):
        if request.failure in ("net::ERR_CONNECTION_RESET", "net::ERR_TIMED_OUT", "net::ERR_NETWORK_CHANGED"):
            pending.discard(request)

    def capture(response):
        if response.request.method != "OPTIONS" and urlsplit(response.url).path == TIMETABLE_QUERY:
            pending.discard(response.request)
            responses.append(response)

    page.on("request", started)
    page.on("requestfailed", failed)
    page.on("response", capture)
    try:
        if urlsplit(page.url).path != "/GraduateStudentTimeTable":
            page.goto(urljoin(page.url, "/GraduateStudentTimeTable"), wait_until="commit")
            if urlsplit(page.url).path != "/GraduateStudentTimeTable":
                return {"items": dated_days(page, days)}
        header = page.locator("table.el-table__header").filter(has_text="上课时间").first
        page_deadline = time.monotonic() + 2 * TABLE_WAIT_SECONDS
        header.wait_for(timeout=TABLE_WAIT_SECONDS * 1000)
        rows, terms = _graduate_rows(page, header, responses, pending, page_deadline)
    finally:
        page.remove_listener("request", started)
        page.remove_listener("requestfailed", failed)
        page.remove_listener("response", capture)
    labels = [s.strip() for s in header.locator("th").all_inner_texts()]
    fields = [labels.index(name) for name in ("课程名称", "上课时间", "上课地点")]
    campus_field = labels.index("校区") if "校区" in labels else None
    calendar = semester_list()
    schedules = []
    for cells in rows:
        if len(cells) <= max(*fields, campus_field or 0):
            raise QueryUnavailable("教务课程列表列数与表头不一致")
        title, schedule, locations = (cells[i].strip() for i in fields)
        campus = cells[campus_field].strip() if campus_field is not None else None
        for weekday, period, weeks in schedule_slots(schedule):
            slot = {"title": title, "weekday": "一二三四五六日".index(weekday) + 1,
                    "period": period, "weeks": sorted(weeks)}
            schedules.append((slot, locations, campus))
    result = []
    for day in days:
        semester, week = term_and_week(day, calendar, terms)
        courses = [{"period": slot["period"], "detail": slot["title"],
                    "locations_as_listed": location, "campus": campus}
                   for slot, location, campus in schedules
                   if slot["weekday"] == day.isoweekday() and week in slot["weeks"]]
        courses.sort(key=lambda item: int(item["period"].split("-")[0]))
        result.append({"date": day.isoformat(), "semester": semester, "teaching_week": week, "items": courses})
    return {"items": result, "semester": result[0]["semester"],
            "semester_slots": [slot for slot, _, _ in schedules]}


def _graduate_rows(page, header, responses, pending, page_deadline):
    table = header.locator("xpath=ancestor::div[contains(concat(' ', normalize-space(@class), ' '), ' el-table ')][1]")
    rows = table.locator("table.el-table__body tr:visible")
    empty = table.locator(".el-table__empty-text:visible")
    inputs = page.locator("input:visible")
    loading = page.locator(".el-loading-mask:visible")
    start = time.monotonic()
    deadline = min(start + TABLE_WAIT_SECONDS, page_deadline)
    confirmed_empty = None
    retried = False
    while (now := time.monotonic()) < deadline:
        values = rows.evaluate_all("rows => rows.map(row => Array.from(row.cells, cell => cell.innerText))")
        # Element UI displays its empty placeholder before the request completes.
        if not values and responses:
            response = responses[-1]
            responses.clear()
            if retried or response.status not in (500, 502, 503, 504):
                confirmed_empty = query_data(response) == []
        if values or (confirmed_empty and empty.count()):
            terms = inputs.evaluate_all("inputs => inputs.map(input => input.value)")
            if any("学期" in term for term in terms):
                return values, terms
        # A selected semester can appear without the initial query ever starting.
        elif confirmed_empty is None and not retried and not pending and now - start >= 2:
            # A visible header can precede semester selection and the first query by over 12s.
            # Only a still-loading page may use the unused portion of the header wait.
            if loading.count():
                deadline = page_deadline
            else:
                button = _selected_term_filter(page)
                if button and not pending and not responses:
                    retried = True
                    button.click(timeout=min(1000, (deadline - now) * 1000))
        page.wait_for_timeout(100)
    raise QueryUnavailable("教务课表数据或所选学期尚未加载完成")


def _selected_term_filter(page):
    terms = term_input(page).evaluate_all("inputs => inputs.map(input => input.value.trim())")
    if len(terms) != 1 or not re.fullmatch(r"\d{4}-\d{4}学年第[一二三四\d]+学期", terms[0]):
        return None
    button = page.get_by_role("button", name="筛选", exact=True)
    return button if button.count() == 1 and button.is_enabled() else None


def semester_list():
    cache = _semester_cache_path()
    cached = _cached_semesters(cache)
    if cached:
        return cached
    try:
        with urlopen(SEMESTERS, timeout=10) as response:
            result = json.load(response)
    except (OSError, ValueError):
        raise QueryUnavailable("校方学期接口暂不可用") from None
    if (not isinstance(result, dict) or result.get("code") != "A00000"
            or not _is_semester_list(result.get("data"))):
        raise QueryUnavailable("校方学期接口未返回学期列表")
    rows = result["data"]
    if rows:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return rows


def _semester_cache_path():
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        root = Path.home() / "Library" / "Application Support"
    return root / "TongjiHUD" / "public_semesters.json"


def _cached_semesters(cache):
    try:
        if time.time() - cache.stat().st_mtime >= SEMESTER_CACHE_TTL:
            return None
        rows = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return rows if _is_semester_list(rows) else None


def _is_semester_list(rows):
    required = {"semesterName", "ID", "year", "beginDay", "endDay"}
    return isinstance(rows, list) and all(
        isinstance(row, dict) and required <= row.keys() for row in rows
    )


def term_and_week(day, calendar, selected_terms=None):
    terms = {term.replace("学年", "") for term in selected_terms} if selected_terms is not None else None
    for term in calendar:
        if terms is not None and term["semesterName"] not in terms:
            continue
        start = date.fromisoformat(term["beginDay"])
        if start <= day <= date.fromisoformat(term["endDay"]):
            return term["semesterName"], ((day - start).days + start.weekday()) // 7 + 1
    raise QueryUnavailable("所选课表学期与校方当前学期未能对应")


def schedule_slots(schedule):
    slots = re.split(r"[,，;；\s]+(?=星期)", schedule)
    for slot in slots:
        match = re.fullmatch(r"星期([一二三四五六日天])\s*(\d+(?:-\d+)?)节\s*\[([^\]]+)\]", slot.strip())
        if not match:
            raise QueryUnavailable("教务上课时间格式待核对")
        day_name, period, weeks = match.groups()
        first, last = period.split("-")[0], period.split("-")[-1]
        if not 1 <= int(first) <= int(last) <= 99:
            raise QueryUnavailable("教务节次范围待核对")
        active = set()
        for span in re.split(r"[,，、]\s*", weeks):
            bounds = re.fullmatch(r"(\d+)(?:-(\d+))?([单双])?", span.strip())
            if not bounds:
                raise QueryUnavailable("教务上课周次格式待核对")
            start, end, parity = bounds.groups()
            if not 1 <= int(start) <= int(end or start) <= 99:
                raise QueryUnavailable("教务周次范围待核对")
            active.update(w for w in range(int(start), int(end or start) + 1)
                          if parity is None or w % 2 == int(parity == "单"))
        if not active:
            raise QueryUnavailable("未能确定上课周次")
        yield day_name.replace("天", "日"), period, active
