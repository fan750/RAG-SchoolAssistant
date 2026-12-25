"""Tests for self-contained SPA static file serving, API 404 isolation, and path traversal."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import AppError, register_error_handlers
from app.core.spa_static import (
    _resolve_safe_static_file,
    mount_spa_static,
    resolve_frontend_dist_dir,
)


def _build_spa_fixture(tmp_path: Path) -> Path:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><body><div id='app'>Tongji HUD SPA</div></body></html>",
        encoding="utf-8",
    )
    (dist_dir / "favicon.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8"
    )
    (assets_dir / "main.js").write_text("console.info('tongji-hud-bundle');", encoding="utf-8")
    (assets_dir / "theme.css").write_text(":root { --hud-bg: #282828; }", encoding="utf-8")
    return dist_dir


def _build_test_app(dist_dir: Path | None) -> tuple[FastAPI, bool]:
    app = FastAPI(title="SPA Static Test App")
    register_error_handlers(app)

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    mounted = mount_spa_static(app, dist_dir=dist_dir)
    return app, mounted


async def _asgi_raw_get(app: FastAPI, raw_path: str) -> tuple[int, str]:
    """Invoke ASGI app with an unnormalized path (simulating `curl --path-as-is`)."""
    status_code = 0
    chunks: list[bytes] = []

    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": raw_path,
        "raw_path": raw_path.encode("latin-1"),
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8765),
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(bytes(message.get("body", b"")))

    await app(scope, receive, send)
    return status_code, b"".join(chunks).decode("utf-8", errors="replace")


def test_resolve_and_mount_returns_false_when_dist_missing_or_incomplete(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    assert resolve_frontend_dist_dir(missing) is None

    empty_dir = tmp_path / "empty-dist"
    empty_dir.mkdir()
    assert resolve_frontend_dist_dir(empty_dir) is None

    app, mounted = _build_test_app(empty_dir)
    assert mounted is False
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/workbench").status_code == 404


def test_spa_routes_serve_index_html_and_keep_openapi_clean(tmp_path: Path) -> None:
    dist_dir = _build_spa_fixture(tmp_path)
    assert resolve_frontend_dist_dir(dist_dir) == dist_dir.resolve()

    app, mounted = _build_test_app(dist_dir)
    assert mounted is True

    # Catch-all route MUST NOT pollute the OpenAPI 3.1 contract.
    schema_paths = app.openapi()["paths"]
    assert "/{full_path}" not in schema_paths
    assert "/api/v1/health" in schema_paths

    with TestClient(app) as client:
        for route in ("/", "/workbench", "/hud", "/stats", "/portal", "/chat", "/admin"):
            resp = client.get(route)
            assert resp.status_code == 200, f"Expected 200 on {route}, got {resp.status_code}"
            assert "text/html" in resp.headers["content-type"]
            assert "Tongji HUD SPA" in resp.text


def test_static_assets_and_root_files_are_served(tmp_path: Path) -> None:
    dist_dir = _build_spa_fixture(tmp_path)
    app, mounted = _build_test_app(dist_dir)
    assert mounted is True

    with TestClient(app) as client:
        js_resp = client.get("/assets/main.js")
        assert js_resp.status_code == 200
        assert "tongji-hud-bundle" in js_resp.text

        css_resp = client.get("/assets/theme.css")
        assert css_resp.status_code == 200
        assert "--hud-bg: #282828" in css_resp.text

        icon_resp = client.get("/favicon.svg")
        assert icon_resp.status_code == 200
        assert "<svg" in icon_resp.text


def test_api_paths_preserve_json_404_and_existing_api_routes(tmp_path: Path) -> None:
    dist_dir = _build_spa_fixture(tmp_path)
    app, mounted = _build_test_app(dist_dir)
    assert mounted is True

    with TestClient(app) as client:
        ok = client.get("/api/v1/health")
        assert ok.status_code == 200
        assert ok.json() == {"status": "ok"}

        for missing_api in ("/api/v1/nonexistent", "/api", "/api/unknown/resource"):
            resp = client.get(missing_api)
            assert resp.status_code == 404
            assert resp.headers["content-type"].startswith("application/json")
            body = resp.json()
            assert body["code"] == "NOT_FOUND"
            assert body["request_id"]
            assert "Tongji HUD SPA" not in resp.text


def test_path_traversal_and_symlink_escape_are_rejected_with_404(tmp_path: Path) -> None:
    dist_dir = _build_spa_fixture(tmp_path)
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("TOP_SECRET_OUTSIDE_DIST", encoding="utf-8")

    # Symlink placed inside dist_dir pointing outside dist_dir.
    escaped_link = dist_dir / "leak.txt"
    escaped_link.symlink_to(outside_secret)

    app, mounted = _build_test_app(dist_dir)
    assert mounted is True

    with pytest.raises(AppError) as exc_info:
        _resolve_safe_static_file(dist_dir.resolve(), "../../etc/passwd")
    assert exc_info.value.status_code == 404

    with TestClient(app) as client:
        encoded_and_symlink_paths = (
            "/%2e%2e/%2e%2e/etc/passwd",
            "/%2e%2e/outside_secret.txt",
            "/assets/%2e%2e/%2e%2e/outside_secret.txt",
            "/leak.txt",
        )
        for bad_path in encoded_and_symlink_paths:
            resp = client.get(bad_path)
            assert resp.status_code == 404, (
                f"Traversal {bad_path!r} returned {resp.status_code}: {resp.text[:120]}"
            )
            assert "TOP_SECRET_OUTSIDE_DIST" not in resp.text
            assert "root:" not in resp.text
            assert "Tongji HUD SPA" not in resp.text

    # Raw unnormalized dot-segments directly against ASGI (`curl --path-as-is` equivalent).
    raw_traversal_paths = (
        "/../../etc/passwd",
        "/sub/../../../etc/passwd",
        "/assets/../../outside_secret.txt",
    )
    for raw_path in raw_traversal_paths:
        status_code, body_text = asyncio.run(_asgi_raw_get(app, raw_path))
        assert status_code == 404, f"Raw ASGI traversal {raw_path!r} returned {status_code}"
        assert "TOP_SECRET_OUTSIDE_DIST" not in body_text
        assert "root:" not in body_text
        assert "Tongji HUD SPA" not in body_text
