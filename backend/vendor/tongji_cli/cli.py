import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

from tongji_cli.browser_session import CHANNEL
from tongji_cli.campus import commands as campus
from tongji_cli.canvas import commands as canvas
from tongji_cli.common import QueryUnavailable, SHANGHAI, failure
from tongji_cli.display import display
from tongji_cli.jw import commands as jw
from tongji_cli.library import commands as library
from tongji_cli.media import commands as media
from tongji_cli.portal import commands as portal
from tongji_cli.schedule import schedule_items, week_view
from tongji_cli.session import run as session_run
from tongji_cli.yourtj import commands as yourtj

_BOARD_SITES = ("jw", "canvas", "card")
_SITE_CHOICES = (
    "jw",
    "canvas",
    "service",
    "library",
    "space",
    "card",
    "stadium",
    "media",
    "yourtj",
)


def _signed_in_queries(args, now, handler):
    from tongji_cli.auth import signed_in_queries

    return signed_in_queries(args, now, handler)


def _run_board_sync(args, now):
    """Publish each completed source without waiting for slower sites or closing the browser."""
    from playwright.sync_api import sync_playwright
    from tongji_cli.browser_session import PROFILE, open_session

    progress_dir = os.environ.get("TONGJI_BOARD_PROGRESS_DIR")
    sites = args.site or _BOARD_SITES
    os.umask(0o077)
    PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    results = {}

    with sync_playwright() as engine:
        context = open_session(engine, PROFILE, interactive=False, no_viewport=True)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            for site in sites:
                entry = _read_board_site(site, context, page, now.date(), args.week)
                results[site] = entry
                if progress_dir:
                    # The parent polls the directory while stdout still holds the final response.
                    path = Path(progress_dir) / f"{site}.json"
                    pending = path.with_suffix(".tmp")
                    pending.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
                    pending.replace(path)
        finally:
            context.close()
    return results


def _read_board_site(site, context, page, day, week):
    from playwright.sync_api import Error as PlaywrightError
    from tongji_cli.auth import visit
    from tongji_cli.campus.guides import card_balance
    from tongji_cli.canvas.api import board_tasks
    from tongji_cli.jw.timetable import timetable_range

    try:
        state = visit(page, site, False)
        if state != "authenticated":
            return {"status": state}
        if site == "jw":
            monday = day - timedelta(days=day.weekday()) + timedelta(weeks=int(week == "next"))
            dates = [monday + timedelta(days=i) for i in range(7)]
            return {"status": state, "items": timetable_range(page, dates)}
        if site == "canvas":
            return {"status": state, "items": board_tasks(context, day), "overdue_known": True}
        return {"status": state, "items": card_balance(page)}
    except (PlaywrightError, AssertionError, QueryUnavailable, OSError, ValueError, KeyError, TypeError) as error:
        if page.is_closed():
            raise
        return failure(error)


def arguments():
    shared = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    shared.add_argument("--json", action="store_true")
    options, argv = shared.parse_known_args()
    parser = argparse.ArgumentParser(description="同济校园查询；所有命令均支持 --json")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("login", "status"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--site", choices=["all", *_SITE_CHOICES], help="默认检查教务和 Canvas；all 包括一网通办、图书馆、空间预约、一卡通、体育场馆、教学媒体平台和 YourTJ")
    for name, help_text in (("today", "今日课表、今日截止作业"), ("week", "未来七个上海日期的课表和作业")):
        commands.add_parser(name, help=help_text)
    board_sync = commands.add_parser("board-sync", help="单浏览器会话按顺序同步课表、Canvas 待办与一卡通余额")
    board_sync.add_argument("--week", choices=["this", "next"], default="this")
    board_sync.add_argument("--site", choices=_BOARD_SITES, action="append", help="仅刷新指定来源，可重复指定")
    jw.configure(commands)
    media.configure(commands)
    canvas.configure(commands)
    campus.configure(commands)
    session = commands.add_parser("session", help="导出或导入登录态的 cookie，用于在另一台机器或配置目录恢复")
    session_ops = session.add_subparsers(dest="operation", required=True)
    for operation in ("export", "import"):
        session_ops.add_parser(operation).add_argument("path")
    library.configure(commands)
    portal.configure(commands)
    yourtj.configure(commands)
    args = parser.parse_args(argv)
    if args.command == "jw" and args.operation == "withdrawals":
        if args.apply and not args.term:
            parser.error("withdrawals --apply 需要指定 --term")
        if (args.term or args.preview) and not args.apply:
            parser.error("withdrawals 的 --term 与 --preview 需要搭配 --apply")
    args.json = options.json
    return args


def site_items(args, site, context, page, now):
    day = now.date()
    if args.command in {"today", "week"}:
        return schedule_items(args, site, context, page, day)
    if site == "stadium":
        return campus.sports_items(args, page)
    if site == "card":
        return campus.card_items(args, page, day)
    if site == "space":
        return library.space_items(args, page)
    if site == "jw":
        return jw.run(args, page, day)
    if site == "media":
        return media.run(args, page)
    if site == "yourtj":
        return yourtj.run_personal(args, context, page)
    return canvas.run(args, context, page, now)


def run(args):
    now = datetime.now(SHANGHAI)
    if args.command == "board-sync":
        return display(_run_board_sync(args, now), args.json)
    if (args.command == "library" and args.operation in {"study", "rooms"} and args.action == "reserve"
            and not args.preview and not sys.stdin.isatty()):
        return display({"library": {"status": "unverified", "detail": "请在交互终端运行，或加 --preview 核对所选预约"}}, args.json)
    if args.command == "sports" and args.operation == "reserve" and not args.preview and not sys.stdin.isatty():
        return display({"sports": {"status": "unverified", "detail": "请在交互终端运行以完成场馆下单，或加 --preview 查看金额"}}, args.json)
    if args.command == "sports" and args.operation in {"slots", "orders", "reserve"}:
        args.site = "stadium"
        return display({"sports": _signed_in_queries(args, now, site_items)["stadium"]}, args.json)
    if args.command == "session":
        try:
            entry = session_run(args)
        except (QueryUnavailable, OSError) as error:
            entry = failure(error)
        return display({"session": entry}, args.json)
    if args.command == "card" and args.operation in {"balance", "transactions"}:
        return display(_signed_in_queries(args, now, site_items), args.json)
    if args.command == "library" and (args.operation in {"reservations", "study", "rooms"} or
                                      (args.operation == "seats" and args.action in {"availability", "list", "reserve"})):
        args.site = "space"
        return display({"library": _signed_in_queries(args, now, site_items)["space"]}, args.json)
    if args.command == "yourtj":
        if yourtj.is_personal(args):
            args.site = "yourtj"
            return display(_signed_in_queries(args, now, site_items), args.json)
        try:
            entry = yourtj.run_public(args)
        except (QueryUnavailable, OSError, ValueError, KeyError, TypeError) as error:
            entry = failure(error)
        return display({"yourtj": entry}, args.json)
    if args.command in {"calendar", "rooms", "bus", "library", "service", "notices", "sports", "clinic", "card", "dorm"}:
        try:
            if args.command == "service":
                entry = portal.run(args)
            elif args.command == "library":
                entry = library.run(args)
            else:
                entry = campus.run(args, now.date())
        except (QueryUnavailable, OSError, ValueError, KeyError, TypeError) as error:
            entry = failure(error)
        return display({args.command: entry}, args.json)
    results = _signed_in_queries(args, now, site_items)
    if args.command == "week":
        results = week_view(results, now.date())
    return display(results, args.json)


def main():
    try:
        return run(arguments())
    except Exception as error:
        if error.__class__.__module__.startswith("playwright"):
            browser = "Chrome" if CHANNEL == "chrome" else "Playwright Chromium"
            detail = str(error).strip()
            if "SingletonLock" in detail or "ProcessSingleton" in detail:
                sys.exit(f"专用 {browser} 正被另一条 tongji 命令使用，请在它结束后重试。")
            first_line = detail.splitlines()[0].strip() if detail else ""
            if "Executable doesn't exist" in detail or "download new browsers" in detail:
                sys.exit(f"{browser} 可执行文件缺失（{first_line}）。请确认已安装浏览器后重试。")
            if first_line:
                sys.exit(f"{browser} 未完成操作（{first_line}）。请保持专用窗口打开后重试。")
            sys.exit(f"{browser} 未完成操作。请保持专用窗口打开后重试。")
        raise
