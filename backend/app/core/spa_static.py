"""Self-contained SPA static file server for desktop and single-origin deployments."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from app.core.errors import AppError

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DIST_DIR = _REPO_ROOT / "frontend" / "dist"


def resolve_frontend_dist_dir(dist_dir: Path | None = None) -> Path | None:
    """Resolve the built frontend `dist` directory if it exists and contains `index.html`."""
    if dist_dir is not None:
        candidate = dist_dir
    else:
        env_dir = os.environ.get("FRONTEND_DIST_DIR", "").strip()
        candidate = Path(env_dir) if env_dir else _DEFAULT_DIST_DIR

    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None

    if not resolved.is_dir():
        return None
    if not (resolved / "index.html").is_file():
        return None
    return resolved


def _has_traversal_segment(raw_value: str) -> bool:
    if "\x00" in raw_value or "\\" in raw_value:
        return True
    parts = raw_value.split("/")
    return ".." in parts


def _request_has_traversal(request: Request, full_path: str) -> bool:
    if _has_traversal_segment(full_path):
        return True
    raw_path_bytes = request.scope.get("raw_path")
    if isinstance(raw_path_bytes, (bytes, bytearray)) and raw_path_bytes:
        decoded_once = unquote(raw_path_bytes.decode("latin-1"))
        decoded_twice = unquote(decoded_once)
        if _has_traversal_segment(decoded_once) or _has_traversal_segment(decoded_twice):
            return True
    return False


def _resolve_safe_static_file(resolved_dist: Path, relative_path: str) -> Path | None:
    """Resolve `relative_path` strictly inside `resolved_dist`, rejecting traversal/symlinks."""
    if not relative_path:
        return None

    candidate = resolved_dist / relative_path
    try:
        resolved_candidate = candidate.resolve(strict=False)
    except OSError as exc:
        raise AppError(404, "NOT_FOUND", "资源不存在") from exc

    if not resolved_candidate.is_relative_to(resolved_dist):
        raise AppError(404, "NOT_FOUND", "非法文件路径")

    if candidate.is_symlink() and not resolved_candidate.is_relative_to(resolved_dist):
        raise AppError(404, "NOT_FOUND", "非法文件路径")

    if resolved_candidate.is_file():
        return resolved_candidate
    return None


class _ImmutableStaticFiles(StaticFiles):
    """Serve Vite content-hashed `/assets/*` bundles with immutable long-term caching."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        return response


def mount_spa_static(app: FastAPI, dist_dir: Path | None = None) -> bool:
    """Mount built Vue SPA assets and history-mode fallback on `app` without altering OpenAPI."""
    resolved_dist = resolve_frontend_dist_dir(dist_dir)
    if resolved_dist is None:
        return False

    index_html = resolved_dist / "index.html"
    assets_dir = resolved_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", _ImmutableStaticFiles(directory=str(assets_dir)), name="spa-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa_or_static(full_path: str, request: Request) -> FileResponse:
        normalized = full_path.lstrip("/")

        if normalized == "api" or normalized.startswith("api/"):
            raise AppError(404, "NOT_FOUND", "接口不存在")

        if _request_has_traversal(request, full_path):
            raise AppError(404, "NOT_FOUND", "非法文件路径")

        static_file = _resolve_safe_static_file(resolved_dist, normalized)
        if static_file is not None:
            return FileResponse(static_file)

        return FileResponse(index_html, headers={"Cache-Control": "no-cache"})

    return True
