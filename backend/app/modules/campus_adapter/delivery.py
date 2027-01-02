from __future__ import annotations

import asyncio
import base64
import secrets
import sys
from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from playwright.sync_api import Page, sync_playwright
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.core.privacy import hash_campus_uid
from app.modules.auth.guard import resolve_optional_actor
from app.modules.auth.tongji_iam import TONGJI_IAM_SUBJECT_KEY
from app.modules.campus_adapter.runner import _VENDOR_DIR, _browser_turn, register_cache_reset_hook
from app.persistence.database import get_db, release_read_session_if_clean
from app.persistence.models import User

MAX_BYTES = 25 * 1024 * 1024
REVIEW_SECONDS = 600


class DeliveryRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            origin = request.headers.get("origin")
            if (
                request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
                or request.client is None
                or request.client.host not in {"127.0.0.1", "::1"}
                or origin not in {None, f"{request.url.scheme}://{request.url.netloc}"}
                or request.headers.get("sec-fetch-site") == "cross-site"
                or request.headers.get("content-type", "").split(";")[0] != "application/json"
            ):
                raise HTTPException(403, "请在本机校园助手中提交作业")
            try:
                response = await handler(request)
            except RequestValidationError:
                # The global validation response includes the rejected input.
                raise HTTPException(422, "请选择文件、文本或网址中的一种提交方式") from None
            response.headers["Cache-Control"] = "private, no-store"
            return response

        return handle


router = APIRouter(
    prefix="/api/v1/insights/canvas/{course_id}/{assignment_id}",
    route_class=DeliveryRoute,
)


@dataclass(frozen=True)
class Target:
    session: UUID
    course: int
    assignment: int

    @property
    def path(self) -> str:
        return f"courses/{self.course}/assignments/{self.assignment}"


def _target(
    request: Request,
    course_id: PositiveInt,
    assignment_id: PositiveInt,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Target:
    actor = resolve_optional_actor(request, db, settings)
    if actor is None:
        raise HTTPException(401, "请先登录同济统一认证")
    user = db.get(User, actor.user_id)
    iam_hash = hash_campus_uid(TONGJI_IAM_SUBJECT_KEY, settings.campus_uid_hash_salt)
    if not user or user.campus_uid_hash != iam_hash:
        raise HTTPException(403, "请使用同济统一认证账号提交作业")
    release_read_session_if_clean(db)
    return Target(actor.session_id, course_id, assignment_id)


Destination = Annotated[Target, Depends(_target)]


class Upload(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, pattern=r"^[^/\\:\x00-\x1f]+$")
    base64: str


class Files(BaseModel, extra="forbid"):
    files: list[Upload] = Field(min_length=1)


class Text(BaseModel, extra="forbid"):
    text: str


class Link(BaseModel, extra="forbid"):
    url: str


class Ticket(BaseModel, extra="forbid"):
    ticket: str


class Preview(Ticket):
    course_id: int
    assignment_id: int
    title: str
    attempt: int
    remaining: int | None
    group: bool


class Outcome(BaseModel):
    status: Literal["submitted", "uncertain"] = "uncertain"
    attempt: int | None = None
    submitted_at: str | None = None


Material = dict[str, bytes] | Text | Link


def _material(payload: Files | Text | Link) -> Material:
    if not isinstance(payload, Files):
        return payload
    files: dict[str, bytes] = {}
    size = 0
    for item in payload.files:
        if item.name in {".", ".."} or item.name in files:
            raise HTTPException(422, "请检查文件名并去掉同名文件")
        try:
            files[item.name] = base64.b64decode(item.base64, validate=True)
        except ValueError:
            raise HTTPException(422, "无法读取文件，请重新选择") from None
        size += len(files[item.name])
        if size > MAX_BYTES:
            raise HTTPException(413, "文件总大小超过 25 MiB，请在 Canvas 原站提交")
    return files


@dataclass
class Review:
    owner: int
    attempt: int
    group: int | None
    summary: dict[str, Any]
    material: Material | None

    def mark_sending(self, previous: dict[str, Any]) -> None:
        if previous["user_id"] != self.owner or (previous["attempt"] or 0) != self.attempt:
            raise HTTPException(409, "账号或提交次数已变化，请重新核对")
        self.material = None


_reviews: dict[tuple[Target, str], Review] = {}
register_cache_reset_hook(_reviews.clear)


@router.post("/preview")
async def preview(target: Destination, payload: Files | Text | Link) -> Preview:
    review, remaining = await run_in_threadpool(_preview, target, payload)
    ticket = secrets.token_urlsafe()
    key = (target, ticket)
    _reviews[key] = review
    asyncio.get_running_loop().call_later(REVIEW_SECONDS, _reviews.pop, key, None)
    return Preview(
        ticket=ticket,
        course_id=target.course,
        assignment_id=target.assignment,
        title=review.summary["title"],
        attempt=review.attempt,
        remaining=remaining,
        group=bool(review.group),
    )


@router.post("/discard", status_code=204)
def discard(target: Destination, payload: Ticket) -> None:
    _reviews.pop((target, payload.ticket), None)


def _review(target: Target, ticket: Ticket) -> Review:
    review = _reviews.get((target, ticket.ticket))
    if not review:
        raise HTTPException(409, "预览已失效，请重新核对作业")
    return review


@router.post("/submit")
def submit(target: Destination, payload: Ticket) -> Outcome:
    with _browser_turn(False, None):
        review = _review(target, payload)
        if review.material is None:
            raise HTTPException(409, "已经确认过这份材料，请核对回执")
        try:
            with _canvas() as page:
                _check_review(page, target, review)
                result = _deliver(page, target, review.material, review)
                if result["action"] == "submitted":
                    return _receipt(page, target, review)
                return Outcome()
        except HTTPException:
            if review.material is None:
                return Outcome()
            _reviews.pop((target, payload.ticket), None)
            raise


@router.post("/receipt")
def receipt(target: Destination, payload: Ticket) -> Outcome:
    with _browser_turn(False, None):
        review = _review(target, payload)
        if review.material is not None:
            raise HTTPException(409, "尚未确认提交")
        try:
            with _canvas() as page:
                return _receipt(page, target, review)
        except HTTPException:
            return Outcome()


def _check_review(page: Page, target: Target, review: Review) -> None:
    owner, record = _submission(page, target)
    task = _assignment(page, target, review.attempt)
    if (
        owner != review.owner
        or (record["attempt"] or 0) != review.attempt
        or task.get("group_category_id") != review.group
        or task["name"] != review.summary["title"]
    ):
        raise HTTPException(409, "账号、作业或提交次数已变更，请重新预览")


def _preview(target: Target, payload: Files | Text | Link) -> tuple[Review, int | None]:
    material = _material(payload)
    with _browser_turn(False, None), _canvas() as page:
        owner, record = _submission(page, target)
        attempt = record["attempt"] or 0
        task = _assignment(page, target, attempt)
        summary = _deliver(page, target, material)
        limit = task.get("allowed_attempts")
        remaining = limit - attempt if limit and limit > 0 else None
        return Review(owner, attempt, task.get("group_category_id"), summary, material), remaining


@contextmanager
def _canvas() -> Iterator[Page]:
    if str(_VENDOR_DIR) not in sys.path:
        sys.path.insert(0, str(_VENDOR_DIR))
    browser = import_module("tongji_cli.browser_session")
    try:
        with sync_playwright() as engine, browser.open_session(engine, browser.PROFILE) as context:
            yield context.pages[0] if context.pages else context.new_page()
    except HTTPException:
        raise
    except import_module("tongji_cli.common").QueryUnavailable as error:
        message = str(error)
        if "的扩展名不符合课程要求" in message:
            message = "文件扩展名不符合课程要求，请核对 Canvas 原文"
        raise HTTPException(409, message) from None
    except Exception:
        raise HTTPException(409, "无法核实作业，请先在 Canvas 检查登录状态和提交记录") from None


def _submission(page: Page, target: Target) -> tuple[int, dict[str, Any]]:
    api = import_module("tongji_cli.canvas.api")
    profile, _ = api.request(page.context, api.endpoint("users/self/profile", {}))
    record, _ = api.request(page.context, api.endpoint(target.path + "/submissions/self", {}))
    owner = profile["id"]
    if (
        not owner
        or record["user_id"] != owner
        or record["assignment_id"] != target.assignment
        or "attempt" not in record
    ):
        raise HTTPException(409, "无法核对本人的作业记录，请打开 Canvas 检查")
    return owner, record


def _assignment(page: Page, target: Target, attempt: int) -> dict[str, Any]:
    api = import_module("tongji_cli.canvas.api")
    task, _ = api.request(page.context, api.endpoint(target.path, {}))
    if (
        task["id"] != target.assignment
        or task["course_id"] != target.course
        or task["html_url"] != f"{api.CANVAS}/{target.path}"
    ):
        raise HTTPException(409, "Canvas 返回的课程或作业不一致，请重新打开作业")
    limit = task.get("allowed_attempts")
    if limit is not None and limit >= 0 and attempt >= limit:
        raise HTTPException(409, "这份作业已没有剩余提交次数")
    return dict(task)


def _deliver(
    page: Page, target: Target, material: Material, review: Review | None = None
) -> dict[str, Any]:
    vendor = import_module("tongji_cli.canvas.submit")
    with TemporaryDirectory() as folder:
        paths = []
        if isinstance(material, dict):
            for index, (name, content) in enumerate(material.items()):
                path = Path(folder) / str(index) / name
                path.parent.mkdir()
                path.write_bytes(content)
                paths.append(path)
        [summary] = vendor.submit(
            page.context,
            page,
            str(target.course),
            target.assignment,
            paths,
            review is None,
            before_click=review.mark_sending if review else None,
            text=material.text if isinstance(material, Text) else None,
            url=material.url if isinstance(material, Link) else None,
        )
    if summary["course_id"] != target.course or summary["id"] != target.assignment:
        raise HTTPException(409, "Canvas 返回的课程或作业不一致")
    return dict(summary)


def _receipt(page: Page, target: Target, review: Review) -> Outcome:
    vendor = import_module("tongji_cli.canvas.submit")
    owner, record = _submission(page, target)
    if (
        owner == review.owner
        and record["attempt"] == review.attempt + 1
        and record.get("submitted_at")
        and vendor.matches_submission(record, review.summary)
    ):
        return Outcome(
            status="submitted",
            attempt=record["attempt"],
            submitted_at=vendor.canvas_api.local_timestamp(record["submitted_at"]),
        )
    return Outcome()
