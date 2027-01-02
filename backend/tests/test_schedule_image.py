import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.external_gateways import llm_client

ENDPOINT = "/api/v1/insights/schedule-image"
IMAGE = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42m"
    "Nk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def test_schedule_image_needs_a_session_and_explicit_reader(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {"image": IMAGE, "reader": "model"}
    assert client.post(ENDPOINT, json=payload).status_code == 401
    client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:student:测试用户:user"},
        follow_redirects=False,
    )
    calls: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "明天两点开会"}}]})

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:8321/v1")
    with httpx.Client(transport=httpx.MockTransport(reply)) as gateway:
        monkeypatch.setattr(llm_client, "_SHARED_HTTPX_CLIENT", gateway)
        assert client.post(ENDPOINT, json={"image": IMAGE}).status_code == 422
        url = {**payload, "image": "https://example.org/calendar.png"}
        assert client.post(ENDPOINT, json=url).status_code == 422
        local = client.post(ENDPOINT, json={**payload, "reader": "mac"})
        assert local.json() == {"text": ""}
        assert not calls
        result = client.post(ENDPOINT, json=payload)
        assert result.json() == {"text": "明天两点开会"}
        assert "no-store" in result.headers["cache-control"]
        assert len(calls) == 1
        message = json.loads(calls[0].content)["messages"][-1]
        assert message["content"] == [{"type": "image_url", "image_url": {"url": IMAGE}}]
