"""Text embeddings with a reliable local backend and optional remote API."""
from __future__ import annotations

import hashlib
import logging
import math
import re
import unicodedata
from typing import List

import httpx

from app.core.config import settings

logger = logging.getLogger("yzt")


class OllamaError(RuntimeError):
    """大模型服务调用异常（连接失败 / 模型缺失 / 返回异常）。"""


def _embed_url() -> str:
    return f"{settings.LLM_BASE_URL.rstrip('/')}/embeddings"


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }


def http_client_kwargs() -> dict:
    """构造 ``httpx`` 客户端参数：走 ``settings.LLM_PROXY``，且不读系统代理。

    ``trust_env=False`` 是必须的——开发机上常残留指向本地翻墙工具的
    ``HTTP_PROXY`` / ``HTTPS_PROXY``，httpx 默认会读它，会把网关请求劫持到
    一个早已失效的端口上。出校跳板机地址一律由 ``LLM_PROXY`` 显式指定。
    本模块与 :mod:`app.core.llm` 共用此函数（llm 已依赖本模块，放这里可避免循环导入）。
    """
    kwargs: dict = {"timeout": settings.LLM_TIMEOUT, "trust_env": False}
    if settings.LLM_PROXY:
        kwargs["proxy"] = settings.LLM_PROXY
    return kwargs


async def _embed_remote(texts: List[str]) -> List[List[float]]:
    payload = {
        "model": settings.LLM_EMBED_MODEL,
        "input": texts,
    }
    try:
        async with httpx.AsyncClient(**http_client_kwargs()) as client:
            resp = await client.post(_embed_url(), json=payload, headers=_headers())
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        raise OllamaError(
            f"向量化失败 (HTTP {exc.response.status_code})：{exc.response.text}。"
            f"请确认嵌入模型 '{settings.LLM_EMBED_MODEL}' 存在且 API Key 有效。"
        ) from exc
    except httpx.HTTPError as exc:
        raise OllamaError(
            f"无法连接大模型服务（{settings.LLM_BASE_URL}）：{exc}。"
        ) from exc

    embeddings = [item.get("embedding") for item in (data.get("data") or []) if item.get("embedding")]
    if len(embeddings) != len(texts):
        raise OllamaError("向量化返回数量与输入不一致。")
    return embeddings


def _feature_hash(feature: str, dimension: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, "big")
    return raw % dimension, 1.0 if raw & 1 else -1.0


def _local_embedding(text: str) -> List[float]:
    """Build a deterministic multilingual character n-gram vector offline."""
    dimension = max(64, settings.LOCAL_EMBEDDING_DIM)
    vector = [0.0] * dimension
    normalized = unicodedata.normalize("NFKC", text).lower()
    chars = "".join(ch for ch in normalized if unicodedata.category(ch)[0] in {"L", "N"})

    features: list[tuple[str, float]] = []
    features.extend((f"c:{ch}", 0.5) for ch in chars)
    features.extend((f"b:{chars[i:i + 2]}", 1.5) for i in range(max(0, len(chars) - 1)))
    features.extend((f"t:{chars[i:i + 3]}", 1.0) for i in range(max(0, len(chars) - 2)))
    features.extend((f"w:{word}", 2.0) for word in re.findall(r"[a-z0-9_]+", normalized))

    for feature, weight in features:
        index, sign = _feature_hash(feature, dimension)
        vector[index] += sign * weight

    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


async def embed_texts(texts: List[str]) -> List[List[float]]:
    """Embed a batch using the configured local, remote, or auto backend."""
    if not texts:
        return []

    backend = settings.EMBEDDING_BACKEND
    if backend == "remote":
        return await _embed_remote(texts)
    if backend == "auto":
        try:
            return await _embed_remote(texts)
        except OllamaError as exc:
            logger.warning("远程向量服务不可用，已切换本地向量：%s", exc)
    elif backend != "local":
        logger.warning("未知 EMBEDDING_BACKEND=%s，已使用本地向量", backend)
    return [_local_embedding(text) for text in texts]


async def embed_text(text: str) -> List[float]:
    """单条文本向量化。"""
    result = await embed_texts([text])
    if not result:
        raise OllamaError("向量化返回空结果。")
    return result[0]


# ---------------------------------------------------------------------------
# 双索引（remote + local 两套向量并存）专用入口
#
# 上面的 embed_texts 会在 auto 模式下静默降级到本地向量，调用方无从得知拿到的是
# 哪一种——而向量库必须按「后端 + 维度」分集合存放，绝不能把 1024 维的 bge-m3
# 向量和 512 维的本地哈希向量混进同一个 collection。故显式拆成两个函数。
# ---------------------------------------------------------------------------

def local_embed_texts(texts: List[str]) -> List[List[float]]:
    """本地确定性字符 n-gram 向量（纯 CPU、无网络依赖，必定成功）。"""
    return [_local_embedding(text) for text in texts]


async def remote_embed_texts(texts: List[str]) -> List[List[float]]:
    """调用网关嵌入模型；不可用时抛 :class:`OllamaError`（不静默降级）。"""
    if not texts:
        return []
    return await _embed_remote(texts)


def remote_enabled() -> bool:
    """当前配置是否要求使用远程嵌入（``remote`` / ``auto``）。"""
    return settings.EMBEDDING_BACKEND in ("remote", "auto")
