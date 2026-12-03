"""降级路径冒烟测试（手动运行）：意图拆解超时、远程嵌入失效不得删库。

用法（backend 目录下）::

    python tests/smoke_degrade.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings  # noqa: E402
from app.db import vector_collections as vc  # noqa: E402
from app.db import vector_store  # noqa: E402
from app.services import rag_retrieval, rag_service  # noqa: E402


def _snapshot() -> dict:
    return {col.name: col.count() for col in vc.existing_collections()}


async def main() -> None:
    before = _snapshot()
    print(f"基线集合：{before}")

    print("\n=== 1. 意图拆解超时（RAG_INTENT_TIMEOUT=0.001）===")
    original_timeout = settings.RAG_INTENT_TIMEOUT
    settings.RAG_INTENT_TIMEOUT = 0.001  # type: ignore[assignment]
    subs, kws = await rag_retrieval.decompose("这门课多少学时")
    print(f"  退化结果：子查询={subs} 正则关键词={kws}")
    result = await rag_service.answer_question("这门课多少学时", user_id="smoke-degrade")
    print(f"  仍能出答案：{result['answer'][:120]}")
    settings.RAG_INTENT_TIMEOUT = original_timeout  # type: ignore[assignment]

    print("\n=== 2. 远程嵌入失效（模型名写错）===")
    original_model = settings.LLM_EMBED_MODEL
    settings.LLM_EMBED_MODEL = "does-not-exist/bogus"  # type: ignore[assignment]
    result = await rag_service.answer_question("这门课多少学时", user_id="smoke-degrade")
    print(f"  降级本地索引后仍能出答案：{result['answer'][:120]}")
    print(f"  检索到来源 {len(result['sources'])} 条")
    settings.LLM_EMBED_MODEL = original_model  # type: ignore[assignment]

    after = _snapshot()
    print(f"\n事后集合：{after}")
    print("删库防护：" + ("通过（切片数未变）" if after == before else "★失败★ 切片数发生变化"))


if __name__ == "__main__":
    asyncio.run(main())
