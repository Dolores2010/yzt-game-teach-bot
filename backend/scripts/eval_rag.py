"""课堂小助手检索质量评测：在自建语料 + 标注问题上算命中率。

为什么只评检索、不评生成：检索完全离线、可复现、不产生任何外发请求；
生成质量要么依赖网关（结果随网关波动），要么需要人工逐条打分。检索命中率
是生成质量的上限——检索不到，后面一定答不好，因此它是最值得先量化的指标。

隔离性：评测使用独立的临时 Chroma 目录与独立集合名（``eval_rag_*``），
**不会读写教学用的向量库**。默认强制本地哈希向量（``EMBEDDING_BACKEND=local``），
所以任何机器、断网都能跑；加 ``--remote`` 则改用网关 ``bge-m3`` 对照。

用法：
    python -m scripts.eval_rag            # 离线（本地向量）
    python -m scripts.eval_rag --remote   # 使用网关嵌入（需可用）
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from app.core.config import settings

EVAL_DIR = Path(__file__).resolve().parent.parent / "eval"
GOLDEN_PATH = EVAL_DIR / "rag_golden.json"
CORPUS_DIR = EVAL_DIR / "corpus"


def _prepare_store() -> Path:
    """把向量库指向独立临时目录，避免污染教学数据。"""
    tmp = Path(tempfile.mkdtemp(prefix="yzt_eval_chroma_"))
    settings.CHROMA_DIR = tmp
    settings.CHROMA_COLLECTION = "eval_rag"
    # 防御：若本进程已创建过客户端，重置缓存让它按新路径重建
    from app.db import vector_collections as vc
    vc._client = None  # noqa: SLF001 - 评测脚本需要换库
    vc._collections.clear()  # noqa: SLF001
    return tmp


async def _ingest() -> int:
    from app.db import vector_store
    from app.services.document_processor import chunk_blocks

    count = 0
    for path in sorted(CORPUS_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        chunks = chunk_blocks([{"text": text, "page": 0}], path.stem)
        count += await vector_store.add_chunks(chunks)
    return count


async def _evaluate_async(backend: str) -> dict[str, Any]:
    settings.EMBEDDING_BACKEND = backend
    # 先探针：--remote 时若网关不通，向量会静默降级到本地，数字看着像远程结果实则不是
    probe_error = None
    if backend != "local":
        from app.core import embeddings
        try:
            await embeddings.remote_embed_texts(["检索评测连通性探针"])
        except Exception as exc:  # noqa: BLE001 - 网关任何异常都只影响标注
            probe_error = f"{type(exc).__name__}: {exc}"[:300]
    chroma_dir = _prepare_store()
    chunk_count = await _ingest()

    from app.db import vector_store

    payload = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    items = payload["items"]
    rows: list[dict[str, Any]] = []
    for item in items:
        hits = await vector_store.similarity_search(item["question"], top_k=3)
        docs = [str(h.get("doc") or "") for h in hits]
        texts = " ".join(str(h.get("text") or "") for h in hits)
        top_score = hits[0].get("score") if hits else None
        if item.get("answerable"):
            rank = next((i + 1 for i, doc in enumerate(docs) if doc == item["doc"]), None)
            keywords = item.get("keywords") or []
            keyword_hit = any(k in texts for k in keywords) if keywords else None
            rows.append({"question": item["question"], "answerable": True,
                         "expectedDoc": item["doc"], "docs": docs, "rank": rank,
                         "keywordHit": keyword_hit, "topScore": top_score})
        else:
            rows.append({"question": item["question"], "answerable": False,
                         "docs": docs, "rank": None, "keywordHit": None,
                         "topScore": top_score})

    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    top1 = sum(1 for r in answerable if r["rank"] == 1)
    top3 = sum(1 for r in answerable if r["rank"] is not None and r["rank"] <= 3)
    mrr = (sum(1 / r["rank"] for r in answerable if r["rank"]) / len(answerable)
           if answerable else 0.0)
    kw_rows = [r for r in answerable if r["keywordHit"] is not None]
    kw_hit = sum(1 for r in kw_rows if r["keywordHit"])

    def _mean(values: list[float]) -> float | None:
        return round(sum(values) / len(values), 4) if values else None

    doc_count = len(sorted(p.stem for p in CORPUS_DIR.glob("*.md")))
    return {
        "backend": backend,
        "degraded": probe_error is not None,
        "degradeReason": probe_error,
        "chromaDir": str(chroma_dir),
        "chunks": chunk_count,
        "documents": sorted(p.stem for p in CORPUS_DIR.glob("*.md")),
        "docCount": doc_count,
        # 随机瞎猜的 Top-1 期望命中率：各文档切片数相近时约等于 1/文档数
        "top1Baseline": round(1 / doc_count, 4) if doc_count else None,
        "rows": rows,
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "top1": top1,
        "top3": top3,
        "top1Rate": _mean([1.0 if r["rank"] == 1 else 0.0 for r in answerable]),
        "top3Rate": round(top3 / len(answerable), 4) if answerable else None,
        "mrr": round(mrr, 4) if answerable else None,
        "keywordRate": round(kw_hit / len(kw_rows), 4) if kw_rows else None,
        "answerableScore": _mean([r["topScore"] for r in answerable
                                  if r["topScore"] is not None]),
        "unanswerableScore": _mean([r["topScore"] for r in unanswerable
                                    if r["topScore"] is not None]),
    }


def evaluate(backend: str = "local") -> dict[str, Any]:
    """同步入口：内部用一次事件循环完成入库与检索。"""
    return asyncio.run(_evaluate_async(backend))


def _main() -> int:
    backend = "auto" if "--remote" in sys.argv[1:] else "local"
    result = evaluate(backend)
    if result["degraded"]:
        print("!! 网关向量不可用，本次已降级为本地哈希向量，数字不代表远程效果")
        print(f"!! 原因：{result['degradeReason']}")
    actual = "远程（网关）" if backend != "local" and not result["degraded"] else "本地哈希"
    print(f"=== RAG 检索评测（请求后端={result['backend']}，实跑={actual}，"
          f"{result['chunks']} 个切片 / {len(result['documents'])} 篇语料）===")
    print(f"可答问题 {result['answerable']} 条：Top-1 {result['top1Rate']}，"
          f"Top-3 {result['top3Rate']}，MRR {result['mrr']}，"
          f"内容命中 {result['keywordRate']}")
    print(f"随机基线（{result['docCount']} 篇文档）：Top-1 {result['top1Baseline']}")
    print(f"无答问题 {result['unanswerable']} 条：最高相似度均值 "
          f"{result['unanswerableScore']}（可答侧 {result['answerableScore']}）")
    for row in result["rows"]:
        if row["answerable"] and row["rank"] != 1:
            print(f"  [未命中] {row['question']} → 期望 {row['expectedDoc']}，"
                  f"实得 {row['docs']}")
    # 明确要求远程却降级了 → 非零退出，避免把本地结果当成网关结果
    return 1 if result["degraded"] else 0


if __name__ == "__main__":
    raise SystemExit(_main())
