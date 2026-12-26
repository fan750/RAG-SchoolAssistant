"""Unified OpenAPI ErrorResponse handling and X-Request-ID middleware."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorResponseBody(BaseModel):
    code: str
    message: str
    detail: dict[str, Any] | None = None
    request_id: str


class AppError(Exception):
    """Domain or boundary error serialized as OpenAPI ErrorResponse."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.detail = detail


def get_request_id(request: Request) -> str:
    req_id = getattr(request.state, "request_id", None)
    if isinstance(req_id, str) and req_id:
        return req_id
    generated = str(uuid.uuid4())
    request.state.request_id = generated
    return generated


def register_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def attach_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        body = ErrorResponseBody(
            code=exc.code,
            message=exc.message,
            detail=exc.detail,
            request_id=get_request_id(request),
        )
        return JSONResponse(status_code=exc.status_code, content=body.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        body = ErrorResponseBody(
            code="VALIDATION_ERROR",
            message="请求参数校验失败",
            detail={"errors": exc.errors()},
            request_id=get_request_id(request),
        )
        return JSONResponse(status_code=422, content=body.model_dump())

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        body = ErrorResponseBody(
            code="INTERNAL_SERVER_ERROR",
            message="服务内部异常",
            detail=None,
            request_id=get_request_id(request),
        )
        return JSONResponse(status_code=500, content=body.model_dump())
