from tongji_cli.yourtj import courses, forum, personal, pk, wiki
from tongji_cli.yourtj.api import LoginRequired


PERSONAL_OPS = {"unread", "notifications", "my", "bookmarks", "drafts", "messages", "message", "inbox-mail"}


def is_personal(args):
    return args.command == "yourtj" and args.operation in PERSONAL_OPS


def configure(commands):
    ytj = commands.add_parser("yourtj", help="YourTJ（f.yourtj.de）学生社区论坛、课评、Wiki、公开排课目录与个人只读查询")
    ops = ytj.add_subparsers(dest="operation", required=True)

    # 论坛（公开只读）
    ops.add_parser("categories", help="列出 YourTJ 论坛分类目录")

    topics = ops.add_parser("topics", help="分页列出全站或指定分类的话题")
    topics.add_argument("--sort", choices=forum.SORTS, default="latest", help="排序方式，默认 latest")
    topics.add_argument("--category", help="分类 ID、slug 或分类名称，省略查全站")
    topics.add_argument("--page", type=int, default=1, help="页码，默认 1")

    topic = ops.add_parser("topic", help="查看单个论坛话题").add_subparsers(dest="action", required=True)
    topic_show = topic.add_parser("show", help="读取话题正文与回复楼层，或导出 Markdown")
    topic_show.add_argument("topic_id", type=int, help="话题 ID")
    topic_show.add_argument("--after", type=int, help="读取指定楼层号之后的回复")
    topic_show.add_argument("--limit", type=int, help="单次返回的楼层条数（1-50）")
    topic_show.add_argument("--markdown", action="store_true", help="读取 /p/posts/<id>.md 原文")

    search = ops.add_parser("search", help="聚合搜索话题、课程、分类与用户")
    search.add_argument("query", help="搜索关键词（最多 100 字）")
    search.add_argument("--scope", choices=forum.SEARCH_SCOPES, default="all", help="搜索范围，默认 all")
    search.add_argument("--page", type=int, default=1, help="话题分页页码，默认 1")

    # 课评（公开只读）
    course_list = ops.add_parser("courses", help="检索 YourTJ 课程评价目录")
    course_list.add_argument("--keyword", help="课程名、课号、别名或教师关键词")
    course_list.add_argument("--department", action="append", help="开课学院，可重复传入（按并集筛选）")
    course_list.add_argument("--term", action="append", help="学期代码如 2025-2026-1，可重复传入")
    course_list.add_argument("--campus", action="append", help="校区，可重复传入")
    course_list.add_argument("--instructor", action="append", help="教师姓名，可重复传入")
    course_list.add_argument("--with-reviews", action="store_true", help="仅看有可见评价的课程")
    course_list.add_argument("--sort", choices=["default", "rating"], default="default", help="排序方式")
    course_list.add_argument("--page", type=int, default=1, help="页码，默认 1")
    course_list.add_argument("--size", type=int, default=20, help="每页条数（1-50），默认 20")

    course = ops.add_parser("course", help="查看单门课程详情或评价").add_subparsers(dest="action", required=True)
    course_show = course.add_parser("show", help="查看课程详情、开课列表、关联课程与缓存的 AI 摘要状态")
    course_show.add_argument("course_id", type=int, help="yourtj courses 返回的课程 ID")

    course_rev = course.add_parser("reviews", help="分页读取课程可见评价")
    course_rev.add_argument("course_id", type=int, help="yourtj courses 返回的课程 ID")
    course_rev.add_argument("--offering", type=int, help="仅看指定开课 offeringId 的评价")
    course_rev.add_argument("--cursor", help="上一页返回的 next_cursor 游标")
    course_rev.add_argument("--limit", type=int, default=20, help="每页条数（1-50），默认 20")

    # 校园 Wiki（公开只读）
    wiki_cmd = ops.add_parser("wiki", help="查询 YourTJ 校园 Wiki 知识库").add_subparsers(dest="action", required=True)
    wiki_cmd.add_parser("home", help="查看 Wiki 命名空间概览与最近更新")
    wiki_tree = wiki_cmd.add_parser("tree", help="列出 Wiki 层级目录树")
    wiki_tree.add_argument("--namespace", help="按命名空间名称筛选")
    wiki_search = wiki_cmd.add_parser("search", help="按段落检索 Wiki 页面")
    wiki_search.add_argument("query", help="检索关键词（最多 100 字）")
    wiki_search.add_argument("--limit", type=int, default=12, help="最多返回的页面数（1-20），默认 12")
    wiki_show = wiki_cmd.add_parser("show", help="读取指定路径的 Wiki 页面正文")
    wiki_show.add_argument("path", help="Wiki 页面相对路径，例如 同济新手教程/index")
    wiki_show.add_argument("--comments", action="store_true", help="附带读取该页面评论区楼层")
    wiki_show.add_argument("--limit", type=int, default=20, help="附带评论条数上限（1-50），默认 20")

    # PK 公开排课目录（公开只读）
    pk_cmd = ops.add_parser("pk", help="查询 YourTJ PK 公开本科排课目录").add_subparsers(dest="action", required=True)
    pk_cmd.add_parser("terms", help="列出可用排课学期编号及最近同步时间")
    pk_cmd.add_parser("campuses", help="列出 PK 校区字典")
    pk_cmd.add_parser("faculties", help="列出 PK 开课学院字典")
    pk_cmd.add_parser("section-times", help="查看 PK 节次起止时间表")

    pk_majors = pk_cmd.add_parser("majors", help="按年级列出可选专业代码")
    pk_majors.add_argument("--grade", type=int, required=True, help="年级，例如 2024")
    pk_majors.add_argument("--term", type=int, help="PK 学期 calendarId（可选）")

    pk_search = pk_cmd.add_parser("search", help="按课名、课号、教师、校区或学院检索本科课程（最多 100 门）")
    pk_search.add_argument("--term", type=int, help="PK 学期 calendarId，默认最新学期")
    pk_search.add_argument("--name", help="课程名称关键词")
    pk_search.add_argument("--code", help="课程代码或课号")
    pk_search.add_argument("--teacher", help="教师姓名")
    pk_search.add_argument("--teacher-code", help="教师工号")
    pk_search.add_argument("--campus", help="校区编号或名称")
    pk_search.add_argument("--faculty", help="学院编号或名称")

    pk_major = pk_cmd.add_parser("major", help="按年级和专业代码查询专业计划课程")
    pk_major.add_argument("--grade", type=int, required=True, help="年级，例如 2024")
    pk_major.add_argument("--major", required=True, help="yourtj pk majors 返回的专业代码")
    pk_major.add_argument("--term", type=int, help="PK 学期 calendarId，默认最新学期")

    pk_slot = pk_cmd.add_parser("slot", help="按星期与节次组查询占用该时段的课程")
    pk_slot.add_argument("--day", type=int, required=True, choices=range(1, 8), metavar="1-7", help="星期 1-7（周一至周日）")
    pk_slot.add_argument("--section", type=int, required=True, choices=range(1, 7), metavar="1-6", help="节次组 1-6（1-2/3-4/5-6/7-8/9/10-12 节）")
    pk_slot.add_argument("--term", type=int, help="PK 学期 calendarId，默认最新学期")
    pk_slot.add_argument("--all", dest="include_all", action="store_true", help="包含全部课程性质")

    pk_detail = pk_cmd.add_parser("detail", help="按课程代码查询该学期教学班明细与上课安排")
    pk_detail.add_argument("course_code", help="课程代码")
    pk_detail.add_argument("--term", type=int, help="PK 学期 calendarId，默认最新学期")
    pk_detail.add_argument("--with-reviews", action="store_true", help="附带查询课程评课摘要")

    # 个人只读（需先 tongji login --site yourtj）
    ops.add_parser("unread", help="查看本人未读通知、私信与站内信概览（需先 login --site yourtj）")

    notif = ops.add_parser("notifications", help="分页查看本人通知（需先 login --site yourtj）")
    notif.add_argument("--category", choices=personal.NOTIFICATION_CATEGORIES, default="all", help="通知分类，默认 all")
    notif.add_argument("--unread", dest="unread_only", action="store_true", help="仅看未读通知")
    notif.add_argument("--cursor", type=int, help="上一页返回的 next_cursor 通知 ID")
    notif.add_argument("--limit", type=int, default=20, help="每页条数（1-50），默认 20")

    my_cmd = ops.add_parser("my", help="查看本人已发布的话题或回复（需先 login --site yourtj）").add_subparsers(dest="action", required=True)
    for sub_name, sub_help in (("topics", "查看本人已发布的话题"), ("replies", "查看本人已发布的回复")):
        sub = my_cmd.add_parser(sub_name, help=sub_help)
        sub.add_argument("--cursor", type=int, help="上一页返回的 next_cursor")
        sub.add_argument("--limit", type=int, default=20, help="每页条数（1-30），默认 20")

    bmk = ops.add_parser("bookmarks", help="查看本人收藏列表（需先 login --site yourtj）")
    bmk.add_argument("--page", type=int, default=1, help="页码，默认 1")

    drf = ops.add_parser("drafts", help="查看本人草稿箱（需先 login --site yourtj）")
    drf.add_argument("--page", type=int, default=1, help="页码，默认 1")

    ops.add_parser("messages", help="列出本人私信会话列表（需先 login --site yourtj）")

    msg = ops.add_parser("message", help="读取单个私信会话记录（需先 login --site yourtj）").add_subparsers(dest="action", required=True)
    msg_show = msg.add_parser("show", help="分页读取指定会话的历史消息（只读，不标已读）")
    msg_show.add_argument("conv_id", type=int, help="yourtj messages 返回的会话 conv_id")
    msg_show.add_argument("--before", type=int, help="翻页加载早于该消息 ID 的记录")
    msg_show.add_argument("--limit", type=int, default=30, help="每页条数（1-100），默认 30")

    mail = ops.add_parser("inbox-mail", help="查看官方站内信（只读，需先 login --site yourtj）").add_subparsers(dest="action", required=True)
    mail_list = mail.add_parser("list", help="分页列出官方站内信（不标已读）")
    mail_list.add_argument("--filter", dest="mail_filter", choices=personal.INBOX_MAIL_FILTERS, default="all", help="筛选范围，默认 all")
    mail_list.add_argument("--cursor", type=int, help="上一页返回的 next_cursor")
    mail_list.add_argument("--limit", type=int, default=20, help="每页条数（1-50），默认 20")
    mail_show = mail.add_parser("show", help="读取指定站内信正文与附件状态（只读，不标已读）")
    mail_show.add_argument("delivery_id", type=int, help="yourtj inbox-mail list 返回的 delivery_id")


def run_public(args):
    try:
        if args.operation == "categories":
            return forum.categories()
        if args.operation == "topics":
            return forum.topics(sort=args.sort, category=args.category, page=args.page)
        if args.operation == "topic":
            return forum.topic_show(
                args.topic_id,
                after=args.after,
                limit=args.limit,
                markdown=args.markdown,
            )
        if args.operation == "search":
            return forum.search(args.query, scope=args.scope, page=args.page)
        if args.operation == "courses":
            return courses.courses(
                keyword=args.keyword,
                departments=args.department,
                terms=args.term,
                campuses=args.campus,
                instructors=args.instructor,
                with_reviews=args.with_reviews,
                sort=args.sort,
                page=args.page,
                size=args.size,
            )
        if args.operation == "course":
            if args.action == "show":
                return courses.course_show(args.course_id)
            return courses.course_reviews(
                args.course_id,
                offering_id=args.offering,
                cursor=args.cursor,
                limit=args.limit,
            )
        if args.operation == "wiki":
            if args.action == "home":
                return wiki.wiki_home()
            if args.action == "tree":
                return wiki.wiki_tree(namespace=args.namespace)
            if args.action == "search":
                return wiki.wiki_search(args.query, limit=args.limit)
            return wiki.wiki_show(args.path, comments=args.comments, limit=args.limit)
        if args.operation == "pk":
            if args.action == "terms":
                return pk.terms()
            if args.action == "campuses":
                return pk.campuses()
            if args.action == "faculties":
                return pk.faculties()
            if args.action == "section-times":
                return pk.section_times()
            if args.action == "majors":
                return pk.majors(grade=args.grade, term=args.term)
            if args.action == "search":
                return pk.search(
                    term=args.term,
                    name=args.name,
                    code=args.code,
                    teacher=args.teacher,
                    teacher_code=args.teacher_code,
                    campus=args.campus,
                    faculty=args.faculty,
                )
            if args.action == "major":
                return pk.by_major(grade=args.grade, major=args.major, term=args.term)
            if args.action == "slot":
                return pk.by_slot(
                    day=args.day,
                    section=args.section,
                    term=args.term,
                    include_all=args.include_all,
                )
            return pk.detail(args.course_code, term=args.term, with_reviews=args.with_reviews)
    except LoginRequired as error:
        return {"status": "login_required", "detail": str(error)}
    raise ValueError(f"unsupported yourtj public operation: {args.operation}")


def run_personal(args, context, page):
    del page
    try:
        if args.operation == "unread":
            return personal.unread(context)
        if args.operation == "notifications":
            return personal.notifications(
                context,
                category=args.category,
                unread_only=args.unread_only,
                cursor=args.cursor,
                limit=args.limit,
            )
        if args.operation == "my":
            content_type = "topic" if args.action == "topics" else "post"
            return personal.my_content(context, content_type, cursor=args.cursor, limit=args.limit)
        if args.operation == "bookmarks":
            return personal.bookmarks(context, page=args.page)
        if args.operation == "drafts":
            return personal.drafts(context, page=args.page)
        if args.operation == "messages":
            return personal.messages(context)
        if args.operation == "message":
            return personal.message_show(context, args.conv_id, before_id=args.before, limit=args.limit)
        if args.operation == "inbox-mail":
            if args.action == "list":
                return personal.inbox_mail_list(
                    context,
                    mail_filter=args.mail_filter,
                    cursor=args.cursor,
                    limit=args.limit,
                )
            return personal.inbox_mail_show(context, args.delivery_id)
    except LoginRequired as error:
        return {"status": "login_required", "detail": str(error)}
    raise ValueError(f"unsupported yourtj personal operation: {args.operation}")
