"""HTTP-to-CLI coverage for public department archives."""

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from app.modules.campus_adapter.runner import TongjiCliRunner, reset_runner, set_runner

BASE = "/api/v1/campus-services/notices"


def test_departments_and_queries_keep_distinct_upstream_pages(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    responses = [
        {"items": [{"title": "第一页"}], "has_next": True},
        {"items": [{"title": "第二页"}], "has_next": False},
        {"items": [], "has_next": True},
        {"items": [{"title": "嘉定学术讲座"}], "has_next": False},
    ]
    calls: list[list[str]] = []

    def send(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd[1:-1])
        body = {"notices": {"status": "ok", **responses.pop(0)}}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(body), "")

    monkeypatch.setattr(subprocess, "run", send)
    set_runner(TongjiCliRunner(binary="/test/cli", enable_swr=True))
    try:
        first = client.get(f"{BASE}/latest?source=jiading").json()["data"]
        second = client.get(f"{BASE}/latest?source=jiading&page=2").json()["data"]
        assert first["page"] == 1 and first["has_next"] and first["items"][0]["title"] == "第一页"
        assert second["page"] == 2 and not second["has_next"]
        assert second["items"][0]["title"] == "第二页"
        assert client.get(f"{BASE}/latest?source=jiading&page=1").json()["data"] == first
        unmatched = client.get(BASE, params={"keyword": "讲座"}).json()["data"]
        assert unmatched["items"] == [] and unmatched["has_next"]
        params = {"keyword": "讲座", "page": 2, "source": "jiading"}
        matched = client.get(BASE, params=params).json()["data"]
        assert not matched["has_next"] and matched["items"][0]["title"] == "嘉定学术讲座"
        assert client.get(f"{BASE}/latest?page=0").status_code == 422
        assert client.get(BASE, params={**params, "source": "unknown"}).status_code == 422
        assert calls == [
            ["notices", "list", "--source", "jiading", "--page", "1"],
            ["notices", "list", "--source", "jiading", "--page", "2"],
            ["notices", "search", "讲座", "--pages", "1"],
            ["notices", "search", "讲座", "--pages", "1", "--page", "2", "--source", "jiading"],
        ]
    finally:
        reset_runner()
