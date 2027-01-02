import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.external_gateways import llm_client

PATH = "/api/v1/insights/community-digest"
PAYLOAD = {"groups": [["请问补选时间", "选课冲突怎么办？"], ["求校车时刻表 12345678"]]}


def test_public_titles_need_a_session_for_ai(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    assert client.post(PATH, json=PAYLOAD).status_code == 401
    client.get("/api/v1/auth/callback", params={"code": "mock:reader:测试用户:user"})
    assert client.post(PATH, json=PAYLOAD).json() == {"summaries": []}


@pytest.mark.parametrize(
    ("answer", "summaries"),
    [
        (
            '{"groups":[["补选时间","选课冲突怎么办"],["校车时刻表"]]}',
            ["补选时间、选课冲突怎么办", "校车时刻表"],
        ),
        ('{"groups":[["校车时刻表"],["补选时间"]]}', []),
        ('{"groups":[["补选时间"],["全校学生都支持增开校车"]]}', []),
        ('{"groups":[["补选时间"]]}', []),
        ('{"groups":[["补选时间"],["[REDACTED_ID]"]]}', []),
        ("生成失败", []),
    ],
)
def test_only_extracts_from_matching_redacted_titles_are_shown(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, answer: str, summaries: list[str]
) -> None:
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    client.get("/api/v1/auth/callback", params={"code": "mock:reader:测试用户:user"})
    with httpx.Client(transport=httpx.MockTransport(respond)) as gateway:
        monkeypatch.setattr(llm_client, "_SHARED_HTTPX_CLIENT", gateway)
        result = client.post(PATH, json=PAYLOAD)
    assert result.json() == {"summaries": summaries}
    assert result.headers["cache-control"] == "private, no-store"
    (request,) = requests
    prompt = json.loads(request.content)["messages"][-1]["content"]
    assert "补选时间" in prompt and "校车时刻表" in prompt and "12345678" not in prompt
