"""封装大模型调用（生成答案，支持流式输出）。

优先使用远程 OpenAI 兼容 API，支持非流式和流式两种模式：
- :func:`chat`         非流式，返回完整文本；
- :func:`chat_stream`  流式，异步逐段产出增量文本（用于 SSE）。
"""
from __future__ import annotations

import json
import re
from typing import AsyncGenerator, Dict, List

import httpx

from app.core.config import settings
from app.core.embeddings import OllamaError, http_client_kwargs

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def _strip_think(text: str) -> str:
    """移除部分模型（如 qwen3）输出的 ``<think>…</think>`` 推理块。"""
    return _THINK_RE.sub("", text).strip()


def _chat_url() -> str:
    return f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions"


def _headers() -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }


async def chat(messages: List[Dict[str, str]]) -> str:
    """非流式对话，返回完整回答文本。

    实现上**聚合流式输出**：部分 OpenAI 兼容网关对 ``stream=false`` 会返回 200 却
    正文为空（本项目网关实测如此），改用流式增量拼接可规避该问题，同时复用
    :func:`chat_stream` 的鉴权与异常处理。跨分片的 ``<think>`` 块在拼接后统一剔除。
    """
    pieces: List[str] = []
    async for piece in chat_stream(messages):
        pieces.append(piece)
    return _strip_think("".join(pieces)).strip()


async def chat_stream(messages: List[Dict[str, str]]) -> AsyncGenerator[str, None]:
    """流式对话，逐段产出增量文本。"""
    payload = {
        "model": settings.LLM_CHAT_MODEL,
        "messages": messages,
        "stream": True,
        "temperature": settings.LLM_TEMPERATURE,
    }
    try:
        async with httpx.AsyncClient(**http_client_kwargs()) as client:
            async with client.stream("POST", _chat_url(), json=payload, headers=_headers()) as resp:
                if resp.status_code >= 400:
                    # 流式响应的正文必须显式 aread()，且只能在 stream 上下文内读取
                    # （出了 async with 流已关闭，取 .text 会抛 ResponseNotRead——该异常
                    # 不是 OllamaError，会穿透 CHAT_BACKEND=auto 的降级分支）。
                    # 正文里通常带着真正的失败原因，如 401 的 "Authentication Fails"。
                    detail = (await resp.aread()).decode("utf-8", "replace").strip()
                    raise OllamaError(
                        f"大模型流式调用失败 (HTTP {resp.status_code})：{detail[:200]}。"
                        f"请确认模型 '{settings.LLM_CHAT_MODEL}' 存在且 API Key 有效。"
                    )
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        if line.startswith("data:"):
                            line = line[5:].strip()
                        if line == "[DONE]":
                            break
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield _strip_think(content)
    except httpx.HTTPError as exc:
        raise OllamaError(
            f"无法连接大模型服务（{settings.LLM_BASE_URL}）：{exc}。"
        ) from exc