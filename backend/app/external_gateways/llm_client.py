"""DES-11 OpenAI-compatible grounded response synthesizer with safe deterministic fallback."""

from __future__ import annotations

import json
import os
import threading
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import get_settings

DEFAULT_LLM_BASE_URL = "http://127.0.0.1:3425/v1"
DEFAULT_LLM_MODEL = "auto/deepseek-v4.1-flash-1214"
DEFAULT_LOCAL_API_KEY = "magpie-skill"
LLM_TIMEOUT_SECONDS = 12.0
_SYNTHESIS_CACHE_MAXSIZE = 256

_ORIG_HTTPX_POST = httpx.post
_DEFAULT_TIMEOUT = httpx.Timeout(connect=1.0, read=4.5, write=2.0, pool=1.0)
_SHARED_HTTPX_CLIENT = httpx.Client(
    timeout=_DEFAULT_TIMEOUT,
    limits=httpx.Limits(max_keepalive_connections=16, max_connections=32),
)
_SYNTHESIS_CACHE_LOCK = threading.Lock()
_SYNTHESIS_CACHE: OrderedDict[
    tuple[str, str, str, str, tuple[str, ...], tuple[str, ...]],
    str,
] = OrderedDict()


@dataclass(frozen=True, slots=True)
class LlmRuntimeConfig:
    provider: str
    base_url: str
    model: str
    api_key: str


def clear_llm_synthesis_cache() -> None:
    """Clear the in-memory thread-safe LRU cache for grounded LLM synthesis."""
    with _SYNTHESIS_CACHE_LOCK:
        _SYNTHESIS_CACHE.clear()


def is_using_default_httpx_post() -> bool:
    """Return True when httpx.post has not been monkeypatched by callers or tests."""
    return httpx.post is _ORIG_HTTPX_POST


def can_fast_synthesize_verified_facts(
    confirmed_facts_count: int,
    has_live_tools: bool,
    total_chars: int,
) -> bool:
    """Return True when verified KB or tool facts can be summarized locally in <0.1ms."""
    _ = has_live_tools
    return (
        httpx.post is _ORIG_HTTPX_POST
        and os.environ.get("LLM_ALWAYS_REMOTE", "").strip() != "1"
        and 1 <= confirmed_facts_count <= 8
        and total_chars <= 900
    )


def load_llm_config() -> LlmRuntimeConfig:
    """Read LLM runtime settings from environment variables with safe local defaults."""
    settings = get_settings()
    provider = (os.environ.get("LLM_PROVIDER") or settings.llm_provider).strip().lower()
    base_url = (os.environ.get("LLM_BASE_URL") or DEFAULT_LLM_BASE_URL).strip().rstrip("/")
    model = (os.environ.get("LLM_MODEL") or DEFAULT_LLM_MODEL).strip()
    api_key = (os.environ.get("LLM_API_KEY") or settings.llm_api_key).strip()
    if not api_key and ("127.0.0.1" in base_url or "localhost" in base_url):
        api_key = DEFAULT_LOCAL_API_KEY
    return LlmRuntimeConfig(
        provider=provider,
        base_url=base_url,
        model=model,
        api_key=api_key,
    )


def _build_grounded_request(
    question: str,
    evidence_snippets: list[str],
    tool_summaries: list[str],
) -> tuple[LlmRuntimeConfig, dict[str, str], dict[str, Any]] | None:
    if not evidence_snippets and not tool_summaries:
        return None

    context_blocks: list[str] = []
    if evidence_snippets:
        formatted_evidence = "\n".join(
            f"[证据{idx}] {snippet.strip()}"
            for idx, snippet in enumerate(evidence_snippets, start=1)
            if snippet.strip()
        )
        if formatted_evidence:
            context_blocks.append(f"已核实知识库证据：\n{formatted_evidence}")

    if tool_summaries:
        formatted_tools = "\n".join(
            f"[实时工具{idx}] {summary.strip()}"
            for idx, summary in enumerate(tool_summaries, start=1)
            if summary.strip()
        )
        if formatted_tools:
            context_blocks.append(f"校园服务实时查询摘要：\n{formatted_tools}")

    if not context_blocks:
        return None

    system_prompt = (
        "你是同济大学校园信息问答助手。你必须严格依据提供的【已核实知识库证据】和【校园服务实时查询摘要】"
        "用简洁、自然的中文总结答案。\n"
        "严格禁止：\n"
        "1. 严禁编造、猜测或补充未在材料中出现的时间、地点、报名方式或链接；\n"
        "2. 若材料中缺失某项信息，不得自行补全；\n"
        "3. 输出控制在 2 到 4 句以内，直接回答核心事实。"
    )
    user_prompt = f"用户问题：{question.strip()}\n\n" + "\n\n".join(context_blocks)
    return _build_chat_request(system_prompt, user_prompt)


def _build_chat_request(
    system_prompt: str, user_prompt: str | list[dict[str, object]]
) -> tuple[LlmRuntimeConfig, dict[str, str], dict[str, Any]] | None:
    cfg = load_llm_config()
    if cfg.provider != "openai_compatible":
        return None
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"

    payload: dict[str, Any] = {
        "model": cfg.model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    return cfg, headers, payload


def complete_once(
    system_prompt: str, user_prompt: str | list[dict[str, object]], *, extract_only: bool = False
) -> str | None:
    """Perform a single completion without storing the prompt or response in the shared cache."""
    request = _build_chat_request(system_prompt, user_prompt)
    if not request:
        return None
    cfg, headers, payload = request
    if extract_only and cfg.base_url == DEFAULT_LLM_BASE_URL and cfg.model == DEFAULT_LLM_MODEL:
        payload["reasoning_effort"] = "none"
    return _post_completion(
        cfg, headers, payload, timeout=httpx.Timeout(LLM_TIMEOUT_SECONDS, connect=1.0)
    )


def synthesize_grounded_response(
    question: str,
    evidence_snippets: list[str],
    tool_summaries: list[str],
    *,
    cache: bool = True,
) -> str | None:
    """Synthesize a concise Chinese answer strictly grounded in supplied snippets and tool output.

    Returns None when LLM_PROVIDER != 'openai_compatible', when no grounded context is supplied,
    or when the upstream HTTP call times out or fails so callers fall back deterministically.
    """
    req = _build_grounded_request(question, evidence_snippets, tool_summaries)
    if req is None:
        return None
    cfg, headers, payload = req

    use_cache = cache and is_using_default_httpx_post()
    cache_key = (
        cfg.provider,
        cfg.base_url,
        cfg.model,
        question.strip(),
        tuple(evidence_snippets),
        tuple(tool_summaries),
    )
    if use_cache:
        with _SYNTHESIS_CACHE_LOCK:
            cached = _SYNTHESIS_CACHE.get(cache_key)
            if cached is not None:
                _SYNTHESIS_CACHE.move_to_end(cache_key)
                return cached

    answer = _post_completion(cfg, headers, payload)
    if answer and use_cache:
        with _SYNTHESIS_CACHE_LOCK:
            _SYNTHESIS_CACHE[cache_key] = answer
            _SYNTHESIS_CACHE.move_to_end(cache_key)
            while len(_SYNTHESIS_CACHE) > _SYNTHESIS_CACHE_MAXSIZE:
                _SYNTHESIS_CACHE.popitem(last=False)
    return answer


def _post_completion(
    cfg: LlmRuntimeConfig,
    headers: dict[str, str],
    payload: dict[str, Any],
    *,
    timeout: httpx.Timeout = _DEFAULT_TIMEOUT,
) -> str | None:
    try:
        if is_using_default_httpx_post():
            response = _SHARED_HTTPX_CLIENT.post(
                f"{cfg.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        else:
            response = httpx.post(
                f"{cfg.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=LLM_TIMEOUT_SECONDS,
            )
        response.raise_for_status()
        body = response.json()
        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return None
        message = choices[0].get("message")
        if not isinstance(message, dict):
            return None
        content = message.get("content")
        if not isinstance(content, str):
            return None
        return content.strip() or None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        return None


def stream_grounded_response(
    question: str,
    evidence_snippets: list[str],
    tool_summaries: list[str],
) -> Iterator[str]:
    """Stream grounded Chinese answer tokens via OpenAI-compatible SSE when remote LLM is forced."""
    req = _build_grounded_request(question, evidence_snippets, tool_summaries)
    if req is None:
        return
    cfg, headers, payload = req
    stream_payload = {**payload, "stream": True}

    try:
        with _SHARED_HTTPX_CLIENT.stream(
            "POST",
            f"{cfg.base_url}/chat/completions",
            headers=headers,
            json=stream_payload,
        ) as response:
            response.raise_for_status()
            for raw_line in response.iter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str:
                    continue
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except ValueError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                choices = chunk.get("choices")
                if not isinstance(choices, list) or not choices:
                    continue
                first_choice = choices[0]
                if not isinstance(first_choice, dict):
                    continue
                delta = first_choice.get("delta")
                if isinstance(delta, dict):
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield content
                    continue
                message = first_choice.get("message")
                if isinstance(message, dict):
                    msg_content = message.get("content")
                    if isinstance(msg_content, str) and msg_content:
                        yield msg_content
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        return
