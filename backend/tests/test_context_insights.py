"""End-to-end requests through the normal session guard and CLI parser, offline."""

import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.external_gateways import llm_client
from app.persistence.models import QaTurn

ASSIGNMENT = "/api/v1/insights/canvas/301/52"
NOTICE = "/api/v1/insights/notice"
CHECKLIST = "/api/v1/insights/checklist"


@pytest.fixture()
def signed_in(client: TestClient) -> TestClient:
    response = client.get(
        "/api/v1/auth/callback",
        params={"code": "mock:student:测试用户:user"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    return client


def test_insights_require_login(client: TestClient) -> None:
    assert client.get(ASSIGNMENT).status_code == 401
    assert client.post(NOTICE, json={"title": "招生", "text": "仅限毕业班"}).status_code == 401
    assert client.post(CHECKLIST, json={"excerpt": "提交报告"}).status_code == 401


def canvas_source(monkeypatch: pytest.MonkeyPatch, block: dict[str, object]) -> None:
    def read(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert args[1:] == ["canvas", "assignment", "show", "52", "--course", "301", "--json"]
        assert kwargs["shell"] is False
        return subprocess.CompletedProcess(args, 0, json.dumps({"canvas": block}), "")

    monkeypatch.setenv("TONGJI_CLI_BIN", "offline-tongji")
    monkeypatch.setattr(subprocess, "run", read)


def test_only_selected_assignment_is_read(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch, db_session: Session
) -> None:
    text = "选择一个网络拓扑进行分析。提交实验报告和截图。限 10 页 PDF。参考附件 A。"
    task = {
        "id": 52,
        "course_id": 301,
        "title": "实验报告 1",
        "due": "2026-12-29T14:00:00+08:00",
        "instructions": text,
        "submission_types": ["online_upload", "online_url"],
    }
    other = {**task, "course_id": 302, "instructions": "同名作业，不应展示"}
    canvas_source(monkeypatch, {"status": "authenticated", "items": [other, task]})
    response = signed_in.get(ASSIGNMENT)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    data = response.json()
    assert data["status"] == "ok"
    assert data["title"] == task["title"]
    assert data["source_url"] == "https://canvas.tongji.edu.cn/courses/301/assignments/52"
    assert data["due_at"] == task["due"]
    assert data["original"] == text
    facts = {item["label"]: item["text"] for item in data["facts"]}
    assert facts.pop("提交方式") == "上传文件 / 提交链接"
    assert facts["格式限制"] == "限 10 页 PDF。"
    assert len(facts) == 4
    assert all(sentence in text for sentence in facts.values())
    assert db_session.scalar(select(QaTurn)) is None


@pytest.mark.parametrize(
    ("block", "status"),
    [
        ({"status": "login_required"}, "login_required"),
        ({"status": "unreachable"}, "unavailable"),
        ({"status": "authenticated", "items": [{"id": 52, "course_id": 301}]}, "unavailable"),
        (
            {
                "status": "authenticated",
                "items": [{"id": 53, "course_id": 301, "title": "A", "instructions": "提交报告"}],
            },
            "unavailable",
        ),
        (
            {
                "status": "authenticated",
                "items": [{"id": 52, "course_id": 301, "title": "A", "instructions": ""}],
            },
            "empty",
        ),
    ],
)
def test_missing_assignment_does_not_invent_content(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch, block: dict[str, object], status: str
) -> None:
    canvas_source(monkeypatch, block)
    data = signed_in.get(ASSIGNMENT).json()
    assert data["status"] == status
    assert data["notice"]
    assert data["original"] == ""
    assert data["facts"] == []


def test_notice_preserves_evidence_and_eligibility_conditions(signed_in: TestClient) -> None:
    text = (
        "仅限毕业班，不含延期毕业的同学。报名截止至 12 月 31 日。需准备申请表。请登录一系统办理。"
    )
    payload = {"title": "毕业申请", "text": text, "url": "https://1.tongji.edu.cn/workbench"}
    response = signed_in.post(NOTICE, json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["original"] == text
    assert data["source_url"] == payload["url"]
    assert data["due_at"] is None
    facts = {item["label"]: item["text"] for item in data["facts"]}
    assert facts["适用对象"] == "仅限毕业班，不含延期毕业的同学。"
    assert facts["截止时间"] == "报名截止至 12 月 31 日。"
    assert facts["所需材料"] == "需准备申请表。"
    assert facts["办理方式"] == "请登录一系统办理。"


def test_notice_without_details_cannot_be_summarized_from_title(signed_in: TestClient) -> None:
    payload = {"title": "毕业生申请须知", "text": ""}
    data = signed_in.post(NOTICE, json=payload).json()
    assert data["status"] == "empty"
    assert data["facts"] == []
    assert data["source_url"] is None
    assert signed_in.post(NOTICE, json={**payload, "url": "file:///local"}).status_code == 422
    assert signed_in.get("/api/v1/insights/canvas/1/0").status_code == 422


def test_notice_retains_line_broken_field_values(signed_in: TestClient) -> None:
    text = "适用对象：\n2026 届毕业生\n截止时间：\n12 月 29 日 15:00\n申请材料：\n身份证及复印件"
    data = signed_in.post(NOTICE, json={"title": "材料收取", "text": text}).json()
    facts = {fact["label"]: fact["text"] for fact in data["facts"]}
    assert "2026 届毕业生" in facts["适用对象"]
    assert "12 月 29 日 15:00" in facts["截止时间"]
    assert "身份证及复印件" in facts["所需材料"]


def test_answering_about_an_excerpt_requires_a_session_and_a_configured_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    url = "/api/v1/insights/ask"
    payload = {"question": "交几页？", "excerpt": "不超过五页"}
    assert client.post(url, json=payload).status_code == 401
    client.get("/api/v1/auth/callback", params={"code": "mock:reader:测试用户:user"})
    assert client.post(url, json=payload).json() == {"answer": None}


@contextmanager
def model_reply(
    monkeypatch: pytest.MonkeyPatch, content: str | None
) -> Iterator[list[httpx.Request]]:
    calls: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if content is None:
            return httpx.Response(503)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:8321/v1")
    with httpx.Client(transport=httpx.MockTransport(reply)) as gateway:
        monkeypatch.setattr(llm_client, "_SHARED_HTTPX_CLIENT", gateway)
        yield calls


def test_explicit_insight_ask_uses_only_redacted_excerpt_without_saving(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch, db_session: Session
) -> None:
    payload = {"question": "最多多少页？", "excerpt": "编号 12345678，最多五页。"}
    with model_reply(monkeypatch, "最多五页。") as calls:
        info = signed_in.post(NOTICE, json={"title": "通知", "text": payload["excerpt"]})
        assert info.json()["model_name"] and not calls
        for _ in range(2):
            result = signed_in.post("/api/v1/insights/ask", json=payload)
            assert result.json() == {"answer": "最多五页。"}
        assert len(calls) == 2
        prompt = json.loads(calls[0].content)["messages"][-1]["content"]
        assert "最多五页" in prompt and "12345678" not in prompt
    assert db_session.scalar(select(QaTurn)) is None


def test_checklist_sends_only_one_redacted_source_and_keeps_verbatim_evidence(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch, db_session: Session
) -> None:
    evidence = "每组仅组长提交一份报告，个人选题除外。"
    text = "编号 12345678。" + evidence
    excerpt = text.ljust(11_999, "甲") + "尾"
    item = {"text": "由组长提交小组报告，个人选题除外", "quote": evidence}
    with model_reply(monkeypatch, json.dumps({"items": [item]})) as calls:
        for _ in range(2):
            result = signed_in.post(CHECKLIST, json={"excerpt": excerpt})
            assert result.headers["cache-control"] == "private, no-store"
            assert result.json() == {"status": "ok", "items": [item]}
        assert len(calls) == 2
        assert calls[0].extensions["timeout"]["read"] == llm_client.LLM_TIMEOUT_SECONDS
        messages = json.loads(calls[0].content)["messages"]
        assert [m["role"] for m in messages] == ["system", "user"]
        assert messages[1]["content"] == excerpt.replace("12345678", "[REDACTED_ID]")
    assert db_session.scalar(select(QaTurn)) is None


def test_checklist_never_presents_unverified_steps_as_a_complete_list(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [
        {"text": "交报告", "quote": "交报告。"},
        {"text": "用学号命名", "quote": "命名示例为 [REDACTED_ID]_Lab3.zip。"},
    ]
    excerpt = "交报告。命名示例为 12345678_Lab3.zip。"
    with model_reply(monkeypatch, json.dumps({"items": items})):
        result = signed_in.post(CHECKLIST, json={"excerpt": excerpt})
        assert result.json() == {"status": "unavailable", "items": []}


def test_checklist_rejects_metadata_and_never_truncates_input(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with model_reply(monkeypatch, None) as calls:
        for payload in [{"excerpt": "甲" * 12_001}, {"excerpt": "交报告", "course_id": 301}]:
            assert signed_in.post(CHECKLIST, json=payload).status_code == 422
        assert signed_in.post(CHECKLIST, json={"excerpt": "   "}).json()["status"] == "empty"
        monkeypatch.setenv("LLM_PROVIDER", "mock")
        assert signed_in.post(CHECKLIST, json={"excerpt": "交报告"}).json() == {
            "status": "unavailable",
            "items": [],
        }
        assert not calls


@pytest.mark.parametrize(
    ("content", "status"),
    [
        ('{"items":[]}', "empty"),
        (None, "unavailable"),
        ("请交报告", "unavailable"),
        ('{"items":[{"text":"交报告"}]}', "unavailable"),
        ('{"items":[{"text":"交报告","quote":" "}]}', "unavailable"),
        ('{"items":[{"text":"交报告","quote":"需交 PDF"}]}', "unavailable"),
    ],
)
def test_checklist_distinguishes_no_requirements_from_unusable_model_output(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch, content: str | None, status: str
) -> None:
    with model_reply(monkeypatch, content) as calls:
        result = signed_in.post(CHECKLIST, json={"excerpt": "参考材料见附件"})
        assert len(calls) == 1
        assert result.json() == {"status": status, "items": []}


def test_notice_keeps_deadline_when_the_same_sentence_names_the_audience(
    signed_in: TestClient,
) -> None:
    text = "本科生请于 5 月 8 日前提交申请表。"
    result = signed_in.post(NOTICE, json={"title": "申请", "text": text}).json()
    assert {fact["label"]: fact["text"] for fact in result["facts"]} == {
        "适用对象": text,
        "截止时间": text,
        "办理方式": text,
        "所需材料": text,
    }


def test_digest_only_selects_original_sentences_on_explicit_request(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    quote = "申请人请到四平路校区，延期毕业者除外。"
    text = "编号 12345678。" + quote
    with model_reply(monkeypatch, '{"办理方式":[2]}') as calls:
        signed_in.post(NOTICE, json={"title": "申请", "text": text})
        assert not calls
        result = signed_in.post(f"{NOTICE}/digest", json={"excerpt": text})
        assert result.headers["cache-control"] == "private, no-store"
        assert result.json() == {"facts": [{"label": "办理方式", "text": quote}]}
        assert len(calls) == 1
        prompt = json.loads(calls[0].content)["messages"][-1]["content"]
        assert "12345678" not in prompt and quote in prompt


@pytest.mark.parametrize("answer", [None, "错误", '{"截止时间":[1,2]}', '{"未知":[1]}'])
def test_digest_never_shows_unsupported_quotes(
    signed_in: TestClient, monkeypatch: pytest.MonkeyPatch, answer: str | None
) -> None:
    with model_reply(monkeypatch, answer):
        response = signed_in.post(f"{NOTICE}/digest", json={"excerpt": "截至周五。"})
        assert response.json() == {"facts": []}
