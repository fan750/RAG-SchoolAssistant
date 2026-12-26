import json
import os
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

from tongji_cli.browser_session import PROFILE, open_session
from tongji_cli.common import QueryUnavailable


def export(path):
    target = Path(path)
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as error:
        raise QueryUnavailable("输出文件已存在，请换一个新文件名") from error
    PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with sync_playwright() as engine:
        context = open_session(engine, PROFILE)
        try:
            state = context.storage_state()
        finally:
            context.close()
    state.pop("origins", None)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(state, handle, ensure_ascii=False)
    return {"status": "ok", "cookies": len(state["cookies"]), "path": str(target)}


def read_cookies(path):
    try:
        state = json.loads(Path(path).read_text())
    except OSError as error:
        raise QueryUnavailable(f"无法读取登录态文件：{error.strerror}") from error
    except ValueError as error:
        raise QueryUnavailable("登录态文件不是有效的 JSON") from error
    if not isinstance(state, dict) or not isinstance(state.get("cookies"), list):
        raise QueryUnavailable("登录态文件缺少 cookies 列表")
    return state["cookies"]


def restore(path):
    cookies = read_cookies(path)
    PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with sync_playwright() as engine:
        context = open_session(engine, PROFILE)
        try:
            context.add_cookies(cookies)
        except Error as error:
            raise QueryUnavailable("登录态文件里的 cookie 无法导入") from error
        finally:
            context.close()
    return {"status": "ok", "imported": len(cookies)}


def run(args):
    if args.operation == "export":
        return export(args.path)
    return restore(args.path)
