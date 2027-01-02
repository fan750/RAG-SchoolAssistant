from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import import_module
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.main import create_app
from app.modules.auth.tongji_iam import _issue_tongji_iam_session
from app.modules.campus_adapter import delivery
from app.modules.campus_adapter.runner import BROWSER_LOCK

PATH = "/api/v1/insights/canvas/23/42/"
FORM = """
<!doctype html>
<meta charset=utf-8>
<div id="submit_assignment">
<div id="submit_online_upload_form">
<input type="file" multiple>
<button onclick="sendFiles()">Submit Assignment</button>
</div>
<div id="submit_online_url_form">
<input id="online-url-input">
<button onclick="send({url: document.getElementById('online-url-input').value})">提交</button>
</div>
<div id="submit_online_text_entry_form">
<iframe id="submission_body_ifr" srcdoc='<body contenteditable="true"></body>'></iframe>
<button onclick="send({body: document.querySelector('iframe').contentDocument.body.innerText})">
提交</button>
</div>
</div>
<script>
function send(value) {
    return fetch('/hand-in', {method:'POST', body:JSON.stringify(value)})
}
async function sendFiles() {
    const files = [...document.querySelector('input[type=file]').files]
    send(await Promise.all(files.map(async f => [f.name, await f.text()])))
}
</script>
"""


@pytest.fixture()
def hud(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "vendor"))
    browser = import_module("tongji_cli.browser_session")
    monkeypatch.setattr(browser, "PROFILE", tmp_path / "isolated")
    monkeypatch.setattr(import_module("tongji_cli.canvas.api"), "CANVAS", "http://127.0.0.1:1")
    app = create_app(enable_campus_tools=False)
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        yield client
    delivery._reviews.clear()


def sign_in(hud: TestClient, db: Session) -> None:
    response = Response()
    _issue_tongji_iam_session(db, get_settings(), response)
    hud.headers["cookie"] = response.headers["set-cookie"].split(";")[0]


@pytest.fixture()
def canvas(
    monkeypatch: pytest.MonkeyPatch, hud: TestClient, db_session: Session
) -> Iterator[dict[str, Any]]:
    sign_in(hud, db_session)
    api = import_module("tongji_cli.canvas.api")
    site: dict[str, Any] = {
        "owner": 7,
        "attempt": None,
        "writes": [],
        "form_count": 0,
        "receipt": {},
        "task": {
            "id": 42,
            "course_id": 23,
            "name": "实验",
            "allowed_extensions": ["txt"],
            "allowed_attempts": 2,
            "group_category_id": 10,
            "submission_types": ["online_upload", "online_url", "online_text_entry"],
        },
    }

    unlocked: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            assignment = "/courses/23/assignments/42"
            if not (path.startswith("/api/v1/") or path == assignment):
                self.send_response(404)
                self.end_headers()
                return
            if not BROWSER_LOCK.locked():
                unlocked.append(self.path)
                self.send_error(500)
                return
            content_type = "application/json"
            data: Any
            if path == "/api/v1/users/self/profile":
                data = {"id": site["owner"]}
            elif path == "/api/v1/courses":
                data = [{"id": 23, "name": "实验课"}]
            elif path == "/api/v1" + assignment:
                data = {**site["task"], "html_url": api.CANVAS + assignment}
            elif path == "/api/v1" + assignment + "/submissions/self":
                if site["writes"] and site.get("offline"):
                    self.send_error(503)
                    return
                data = {"assignment_id": 42, "user_id": site["owner"], "attempt": site["attempt"]}
                if site["writes"]:
                    data.update(site["receipt"])
            elif path == assignment:
                site["form_count"] += 1
                content_type = "text/html"
                data = FORM
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            self.wfile.write((data if isinstance(data, str) else json.dumps(data)).encode())

        def do_POST(self) -> None:
            assert self.path == "/hand-in"
            if not BROWSER_LOCK.locked():
                unlocked.append(self.path)
            site["writes"].append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setattr(api, "CANVAS", f"http://127.0.0.1:{server.server_port}")
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield site
        finally:
            server.shutdown()
            thread.join()
            assert not unlocked


def test_local_iam_only(hud: TestClient, db_session: Session) -> None:
    url = PATH + "preview"
    assert hud.post(url, json={"text": "x"}).status_code == 401
    hud.get("/api/v1/auth/login", follow_redirects=True)
    assert hud.post(url, json={"text": "x"}).status_code == 403
    sign_in(hud, db_session)
    assert (
        hud.post(url, headers={"Origin": "https://other.invalid"}, json={"text": "x"}).status_code
        == 403
    )
    for body in [
        {"files": []},
        {"text": "x", "url": "private"},
        {"files": [{"name": "../../private", "base64": "eA=="}]},
        {"files": [{"name": "C:\\private", "base64": "eA=="}]},
        {"files": [{"name": "x", "base64": "??"}]},
        {"files": [{"name": "x", "base64": "eA=="}] * 2},
    ]:
        response = hud.post(url, json=body)
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)
        assert "private" not in response.text


def test_files_are_previewed_then_sent_once(canvas: dict[str, Any], hud: TestClient) -> None:
    files = [{"name": "报告.txt", "base64": "YWJj"}, {"name": "b.txt", "base64": "MQ=="}]
    canvas["receipt"] = {
        "attempt": 1,
        "submitted_at": "2026-12-25T00:00:00Z",
        "submission_type": "online_upload",
        "attachments": [
            {"display_name": "报告.txt", "size": 3},
            {"display_name": "b.txt", "size": 1},
        ],
    }
    response = hud.post(PATH + "preview", json={"files": files})
    assert response.status_code == 200, response.text
    preview = response.json()
    ticket = {"ticket": preview.pop("ticket")}
    assert preview == {
        "course_id": 23,
        "assignment_id": 42,
        "attempt": 0,
        "group": True,
        "title": "实验",
        "remaining": 2,
    }
    assert not canvas["form_count"] and not canvas["writes"]
    assert hud.post(PATH + "receipt", json=ticket).status_code == 409
    assert hud.post(PATH.replace("/42/", "/43/") + "submit", json=ticket).status_code == 409
    assert hud.post(PATH + "submit", json={**ticket, "text": "override"}).status_code == 422
    response = hud.post(PATH + "submit", json=ticket)
    assert response.json() == {
        "status": "submitted",
        "attempt": 1,
        "submitted_at": "2026-12-25T08:00:00+08:00",
    }
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    assert canvas["writes"] == [[["报告.txt", "abc"], ["b.txt", "1"]]]


def test_lost_receipt_only_reads_again(canvas: dict[str, Any], hud: TestClient) -> None:
    canvas.update(offline=True, attempt=1)
    canvas["receipt"] = {
        "attempt": 2,
        "submitted_at": "2026-12-25T00:00:00Z",
        "submission_type": "online_url",
        "url": "https://other.invalid",
    }
    url = "https://example.invalid/file"
    response = hud.post(PATH + "preview", json={"url": url}).json()
    assert response["remaining"] == 1
    ticket = {"ticket": response["ticket"]}
    assert hud.post(PATH + "submit", json=ticket).json()["status"] == "uncertain"
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    assert hud.post(PATH + "receipt", json=ticket).json()["status"] == "uncertain"
    canvas["offline"] = False
    assert hud.post(PATH + "receipt", json=ticket).json()["status"] == "uncertain"
    canvas["receipt"]["url"] = url
    assert hud.post(PATH + "receipt", json=ticket).json()["status"] == "submitted"
    assert canvas["writes"] == [{"url": url}]


def test_confirm_rechecks_attempt_and_account(
    canvas: dict[str, Any], hud: TestClient, db_session: Session
) -> None:
    def preview() -> dict[str, str]:
        result = hud.post(PATH + "preview", json={"text": "实验答案"})
        return {"ticket": result.json()["ticket"]}

    ticket = preview()
    canvas["owner"] = 8
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    assert hud.post(PATH + "receipt", json=ticket).status_code == 409
    ticket = preview()
    canvas["attempt"] = 1
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    ticket = preview()
    assert hud.post(PATH + "discard", json=ticket).status_code == 204
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    ticket = preview()
    sign_in(hud, db_session)
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    assert not canvas["form_count"] and not canvas["writes"]


def test_text_resubmission(canvas: dict[str, Any], hud: TestClient) -> None:
    canvas.update(attempt=1)
    canvas["receipt"] = {
        "attempt": 2,
        "submitted_at": "2026-12-25T00:00:00Z",
        "submission_type": "online_text_entry",
        "body": "<p>实验答案</p>",
    }
    response = hud.post(PATH + "preview", json={"text": "实验答案"})
    assert "实验答案" not in response.text
    ticket = {"ticket": response.json()["ticket"]}
    assert hud.post(PATH + "submit", json=ticket).json()["status"] == "submitted"
    assert canvas["writes"] == [{"body": "实验答案"}]


def test_expiry_and_eligibility(
    canvas: dict[str, Any], hud: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(delivery, "MAX_BYTES", 1)
    response = hud.post(PATH + "preview", json={"files": [{"name": "x.txt", "base64": "eHg="}]})
    assert response.status_code == 413 and "Canvas" in response.text
    response = hud.post(
        PATH + "preview", json={"files": [{"name": "private.doc", "base64": "eA=="}]}
    )
    assert response.status_code == 409 and "private" not in response.text
    canvas["attempt"] = 2
    assert hud.post(PATH + "preview", json={"text": "x"}).status_code == 409
    canvas["task"]["allowed_attempts"] = -1
    monkeypatch.setattr(delivery, "REVIEW_SECONDS", 0)
    response = hud.post(PATH + "preview", json={"files": [{"name": "x.txt", "base64": "eA=="}]})
    assert response.json()["remaining"] is None
    ticket = {"ticket": response.json()["ticket"]}
    assert hud.post(PATH + "submit", json=ticket).status_code == 409
    assert not canvas["form_count"] and not canvas["writes"]
