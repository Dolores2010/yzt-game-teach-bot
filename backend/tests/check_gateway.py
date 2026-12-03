"""网关连通性自检（手动运行）：换机器后第一时间确认远程模型是否可用。

不接受任何硬编码密钥——地址、密钥、代理一律取自 ``backend/.env``
（经 :mod:`app.core.config`），与后端运行时读的是同一份配置。这样「脚本能通
但后端不通」的情况可以直接排除掉配置差异这一项。

只用 ``httpx``（已在 requirements.txt 中），不额外引入 ``requests``。

用法（backend 目录下，已激活环境）::

    python tests/check_gateway.py

校外需先在 backend/.env 配置 ``LLM_PROXY``（跳板机）；校园网内留空即可。
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app.core.config import settings  # noqa: E402


def _mask(secret: str) -> str:
    """密钥脱敏：只保留尾 4 位，避免自检输出被贴进聊天/工单时泄漏。"""
    if not secret:
        return "<未设置>"
    return f"{'*' * 8}{secret[-4:]}" if len(secret) > 4 else "*" * len(secret)


def _client() -> httpx.AsyncClient:
    """构造与后端完全一致的 HTTP 客户端。

    ``trust_env=False`` 是关键：机器上残留的 HTTP_PROXY / HTTPS_PROXY
    （翻墙工具关掉后常常还留着）会把请求劫走，导致「浏览器能开、脚本不通」。
    """
    return httpx.AsyncClient(
        timeout=settings.LLM_TIMEOUT,
        trust_env=False,
        proxy=settings.LLM_PROXY or None,
    )


def _headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {settings.LLM_API_KEY}"}


async def check_models(client: httpx.AsyncClient) -> Optional[List[Dict[str, Any]]]:
    """拉取模型列表，返回 None 表示链路不通。"""
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/models"
    print(f"\n[1/3] GET {url}")
    try:
        resp = await client.get(url, headers=_headers())
    except httpx.ProxyError as exc:
        print(f"  ✗ 代理不可用：{exc}")
        print("    校外需在 backend/.env 配置 LLM_PROXY 指向跳板机；校内应留空。")
        return None
    except httpx.ConnectError as exc:
        print(f"  ✗ 连不上：{exc}")
        print("    网关是内网域名，校外必须经跳板机；确认 DNS 能解析或代理已配置。")
        return None
    except httpx.TimeoutException:
        print("  ✗ 超时")
        return None

    if resp.status_code == 401:
        print("  ✗ 401 认证失败：LLM_API_KEY 无效或已过期")
        return None
    if resp.status_code != 200:
        print(f"  ✗ HTTP {resp.status_code}：{resp.text[:300]}")
        return None

    models = resp.json().get("data", [])
    print(f"  ✓ 可用模型 {len(models)} 个")
    ids = {m.get("id") for m in models}
    for name, model in (("对话", settings.LLM_CHAT_MODEL), ("嵌入", settings.LLM_EMBED_MODEL)):
        mark = "✓" if model in ids else "✗"
        print(f"    {mark} {name}模型 {model}{'' if model in ids else '  ← 不在列表中！'}")
    return models


async def check_chat(client: httpx.AsyncClient) -> bool:
    """跑一次最小对话请求。"""
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions"
    print(f"\n[2/3] POST {url}  model={settings.LLM_CHAT_MODEL}")
    payload = {
        "model": settings.LLM_CHAT_MODEL,
        # max_tokens 不能给太小：推理型模型会先输出思维链，额度太少会导致
        # content 为空串，看起来像通过实则没拿到正文。
        "messages": [{"role": "user", "content": "只回复两个字符：OK"}],
        "max_tokens": 64,
        "stream": False,
    }
    try:
        resp = await client.post(url, headers=_headers(), json=payload)
    except Exception as exc:  # 自检脚本，任何异常都只需如实打印
        print(f"  ✗ {type(exc).__name__}: {exc}")
        return False
    if resp.status_code != 200:
        print(f"  ✗ HTTP {resp.status_code}：{resp.text[:300]}")
        return False
    content = (resp.json()["choices"][0]["message"].get("content") or "").strip()
    if not content:
        print("  ✗ 链路通但正文为空：模型可能把额度耗在思维链上，或只返回了 reasoning_content")
        return False
    print(f"  ✓ 回复 {content[:40]!r}")
    return True


async def check_embeddings(client: httpx.AsyncClient) -> bool:
    """跑一次嵌入请求，并打印维度——维度决定 Chroma 集合命名，必须核对。"""
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/embeddings"
    print(f"\n[3/3] POST {url}  model={settings.LLM_EMBED_MODEL}")
    payload = {"model": settings.LLM_EMBED_MODEL, "input": ["连通性测试"]}
    try:
        resp = await client.post(url, headers=_headers(), json=payload)
    except Exception as exc:
        print(f"  ✗ {type(exc).__name__}: {exc}")
        return False
    if resp.status_code != 200:
        print(f"  ✗ HTTP {resp.status_code}：{resp.text[:300]}")
        return False
    dim = len(resp.json()["data"][0]["embedding"])
    print(f"  ✓ 维度 {dim}（对应集合 {settings.CHROMA_COLLECTION}_remote{dim}）")
    return True


async def main() -> None:
    print("=" * 62)
    print("元·智体 —— 远程大模型网关自检")
    print("=" * 62)
    print(f"  base_url  {settings.LLM_BASE_URL}")
    print(f"  api_key   {_mask(settings.LLM_API_KEY)}")
    print(f"  proxy     {settings.LLM_PROXY or '<直连>'}")
    print(f"  backend   CHAT={settings.CHAT_BACKEND}  EMBEDDING={settings.EMBEDDING_BACKEND}")

    if not settings.LLM_API_KEY:
        print("\n✗ LLM_API_KEY 未设置。请在 backend/.env 中填写（模板见 .env.example）。")
        sys.exit(1)

    async with _client() as client:
        if await check_models(client) is None:
            print("\n结论：链路不通，后续两项跳过。")
            print("答疑功能会自动降级为本地抽取式回答，不会报错，但质量下降。")
            sys.exit(1)
        chat_ok = await check_chat(client)
        embed_ok = await check_embeddings(client)

    print("\n" + "=" * 62)
    if chat_ok and embed_ok:
        print("✓ 网关全部就绪，课堂小助手可用远程模型。")
    else:
        print("✗ 部分接口不可用，详见上方输出。")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
