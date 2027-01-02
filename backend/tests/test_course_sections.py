"""Public schedule details must be scoped to the selected YourTJ course."""

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

PATH = "/api/v1/campus-services/courses/explore"


def test_sections_only_read_the_selected_class(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def read(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args[1:])
        item = {
            "code": "CST2304",
            "term": "2026-2027-1",
            "classes": [
                {
                    "class_code": "CST230401",
                    "teachers": ["王老师"],
                    "arrangements": ["周三 3-4 节", "周五 7-8 节"],
                    "campus": "嘉定",
                }
            ],
        }
        rows = [item, {**item, "code": "CST2305"}]
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"yourtj": {"status": "ok", "items": rows}}), ""
        )

    monkeypatch.setenv("TONGJI_CLI_BIN", "offline-tongji")
    monkeypatch.setattr(subprocess, "run", read)
    params = {"q": "CST2304", "sections": "true", "semester": "120"}
    result = client.get(PATH, params=params)
    assert result.status_code == 200
    assert calls == [["yourtj", "pk", "detail", "CST2304", "--term", "120", "--json"]]
    data = result.json()["data"]
    assert len(data["pk_sections"]) == 1
    row = data["pk_sections"][0]
    assert row["class_code"] == "CST230401"
    assert row["term"] == "2026-2027-1"
    assert row["teachers"] == ["王老师"]
    assert row["arrangements"] == ["周三 3-4 节", "周五 7-8 节"]


def test_sections_reject_topics_and_flags(client: TestClient) -> None:
    for code in ["--help", "数据结构", "CST 2304"]:
        assert client.get(PATH, params={"q": code, "sections": "true"}).status_code == 422


def test_course_reviews_return_only_public_text(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def read(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args[1:])
        rows = [{"body": "期末没有笔试。", "author": "匿名", "id": 14}, {"body": ""}]
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"yourtj": {"status": "ok", "items": rows}}), ""
        )

    monkeypatch.setenv("TONGJI_CLI_BIN", "offline-tongji")
    monkeypatch.setattr(subprocess, "run", read)
    response = client.get("/api/v1/campus-services/courses/123/reviews")
    assert response.status_code == 200
    assert response.json()["data"] == {"reviews": ["期末没有笔试。"]}
    assert response.json()["official_portal_url"] == "https://f.yourtj.de/courses/123"
    assert calls == [["yourtj", "course", "reviews", "123", "--limit", "8", "--json"]]
