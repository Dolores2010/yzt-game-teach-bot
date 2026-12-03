"""混合检索 + 网关联通性冒烟测试（手动运行，不纳入 CI）。

用法（backend 目录下、激活虚拟环境）::

    python tests/smoke_rag.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core import embeddings, llm  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db import vector_collections as vc  # noqa: E402
from app.db import vector_store  # noqa: E402
from app.services import rag_retrieval, rag_service  # noqa: E402

QUESTIONS = ["课程基本信息", "这门课多少学时", "Rust 的所有权规则"]


async def main() -> None:
    print("=== 配置 ===")
    print(f"base_url={settings.LLM_BASE_URL}  chat={settings.LLM_CHAT_MODEL}")
    print(f"embed={settings.LLM_EMBED_MODEL}  proxy={'已配置' if settings.LLM_PROXY else '直连'}")
    print(f"CHAT_BACKEND={settings.CHAT_BACKEND}  EMBEDDING_BACKEND={settings.EMBEDDING_BACKEND}")

    print("\n=== 集合 ===")
    for col in vc.existing_collections():
        print(f"  {col.name}: {col.count()} 片")
    print(f"  count() = {vector_store.count()}")

    print("\n=== 网关连通 ===")
    try:
        vec = (await embeddings.remote_embed_texts(["测试"]))[0]
        print(f"  embeddings OK, dim={len(vec)}")
    except Exception as exc:
        print(f"  embeddings FAIL: {exc}")
    try:
        reply = await llm.chat([{"role": "user", "content": "只回复 OK"}])
        print(f"  chat OK: {reply[:40]!r}")
    except Exception as exc:
        print(f"  chat FAIL: {exc}")

    print("\n=== 意图拆解 ===")
    for q in QUESTIONS[:2]:
        subs, kws = await rag_retrieval.decompose(q)
        print(f"  {q} -> 子查询={subs} 关键词={kws}")

    print("\n=== 字面通道 ===")
    for kw in ("学时", "学分", "先修"):
        hits = vector_store.keyword_search(kw, 5, None)
        print(f"  $contains {kw!r}: {len(hits)} 命中")

    print("\n=== 端到端问答 ===")
    for q in QUESTIONS:
        result = await rag_service.answer_question(q, user_id="smoke-test")
        print(f"\n[问] {q}")
        print(f"[答] {result['answer'][:400]}")
        print(f"[源] {result['sources']}")


if __name__ == "__main__":
    asyncio.run(main())
