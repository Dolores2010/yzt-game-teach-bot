"""ChromaDB 向量库封装：初始化、文档入库、相似度检索、字面关键词检索。

向量由 :mod:`app.core.embeddings` 在外部计算后传入，因此 Chroma 不需要内置
embedding function，也不会触发额外模型下载。

**双索引**：同一批切片同时写入两套集合——网关 ``BAAI/bge-m3``（语义，检索质量高）
与本地字符 n-gram 哈希（纯离线，必定可用）。检索优先走远程集合，网关不可达时
自动落到本地集合，保证断网仍能答疑。集合按「后端 + 维度」命名隔离，
详见 :mod:`app.db.vector_collections`。
"""
from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from typing import Dict, List, Optional

from app.core import embeddings
from app.core.config import settings
from app.core.embeddings import OllamaError
from app.db import vector_collections as vc
from app.db.vector_collections import KIND_LOCAL, KIND_REMOTE

logger = logging.getLogger("yzt")

# Chroma 底层是单文件 SQLite + HNSW 索引，并发写会争抢文件锁；而「删除/新增
# 切片的同时有检索在读同一集合」在原生索引层并不是安全的组合（读到的可能是
# 正在被改写的内存结构，最坏情况是整个进程直接消失）。因此读写统一串行化：
# 单次查询是毫秒级，教学场景下这点串行完全可以接受，换来的是「不会莫名崩溃」。
_INDEX_LOCK = threading.RLock()


def _read(fn, *args, **kwargs):
    """在索引锁内执行一次读操作（供 ``asyncio.to_thread`` 调用）。"""
    with _INDEX_LOCK:
        return fn(*args, **kwargs)


def _add_batch(collection, ids: List[str], texts: List[str],
               vectors: List[List[float]], metadatas: List[Dict]) -> None:
    """把一批切片写入单个集合（串行化，供 ``asyncio.to_thread`` 调用）。"""
    with _INDEX_LOCK:
        collection.add(ids=ids, documents=texts, embeddings=vectors, metadatas=metadatas)


def _query(collection, vector: List[float], top_k: int, where: Optional[Dict]) -> Dict:
    """向量检索（在线程池中执行，避免阻塞事件循环）。"""
    return _read(collection.query, query_embeddings=[vector], n_results=top_k, where=where)


def _count(collection) -> int:
    """集合切片数（同样走索引锁，避免与写入/删除交错）。"""
    return _read(collection.count)


def _build_metadatas(chunks: List[Dict], extra_meta: Optional[Dict]) -> List[Dict]:
    """组装每个切片的元数据（doc / page / file_id / folder_id / term_id）。"""
    extra_meta = extra_meta or {}
    file_meta = (
        {"file_id": str(extra_meta["file_id"]),
         "folder_id": str(extra_meta.get("folder_id") or "")}
        if extra_meta.get("file_id")
        else {}
    )
    # term_id 恒写入（无学期归属的切片记为空串，检索时视为全学期通用）
    file_meta["term_id"] = str(extra_meta.get("term_id") or "")
    return [
        {"doc": str(c.get("doc", "unknown")), "page": int(c.get("page") or 0), **file_meta}
        for c in chunks
    ]


async def add_chunks(chunks: List[Dict], extra_meta: Optional[Dict] = None) -> int:
    """将切片写入向量库（双写：本地集合 + 远程集合）。

    ``chunks``: ``[{"text": str, "doc": str, "page": int}]``，内部自动计算向量。
    返回成功入库的切片数。

    ``extra_meta``：可选。课程资料按文件精确索引时传入
    ``{"file_id": str, "folder_id": str, "term_id": str}``，使删除/重建可按
    ``file_id`` 精确定位（避免同名文件互相串号），并让检索可按学期隔离。
    传 ``None``（默认）时 ``term_id`` 记为空串 = 全学期通用。

    本地向量恒写（纯 CPU，是断网时的兜底索引）；远程向量在
    ``EMBEDDING_BACKEND`` 为 ``remote`` / ``auto`` 时追加写入——``auto`` 下
    网关不可达只记警告，``remote`` 下则抛出。
    """
    if not chunks:
        return 0

    texts = [c["text"] for c in chunks]
    metadatas = _build_metadatas(chunks, extra_meta)
    ids = [uuid.uuid4().hex for _ in chunks]  # 两套集合共用同一批 id，便于对齐

    # 本地向量是纯 CPU 计算，切片多时可达数秒，必须离开事件循环
    local_vecs = await asyncio.to_thread(embeddings.local_embed_texts, texts)
    await asyncio.to_thread(
        _add_batch, vc.get_collection(KIND_LOCAL, len(local_vecs[0])),
        ids, texts, local_vecs, metadatas,
    )

    if embeddings.remote_enabled():
        try:
            remote_vecs = await embeddings.remote_embed_texts(texts)
            await asyncio.to_thread(
                _add_batch, vc.get_collection(KIND_REMOTE, len(remote_vecs[0])),
                ids, texts, remote_vecs, metadatas,
            )
        except OllamaError as exc:
            if settings.EMBEDDING_BACKEND == "remote":
                raise
            logger.warning("远程向量不可用，本批切片仅写入本地索引：%s", exc)

    return len(chunks)


def _term_filter(term_id: Optional[str]) -> Optional[Dict]:
    """学期过滤条件：本学期切片 + ``term_id`` 为空串的通用切片。"""
    return {"term_id": {"$in": [term_id, ""]}} if term_id else None


def _format_hits(docs, metas, dists) -> List[Dict]:
    """把 Chroma 返回的并列数组整理成统一的 chunk 结构。"""
    results: List[Dict] = []
    for text, meta, dist in zip(docs, metas, dists):
        meta = meta or {}
        results.append({
            "text": text,
            "doc": meta.get("doc", "unknown"),
            "page": meta.get("page", 0),
            # 余弦距离 -> 近似相似度
            "score": round(1 - dist, 4) if dist is not None else None,
        })
    return results


async def similarity_search(query: str, top_k: Optional[int] = None,
                            term_id: Optional[str] = None) -> List[Dict]:
    """语义相似度检索，返回 Top-K 片段（含来源与相似度分数）。

    优先使用远程 ``bge-m3`` 集合；网关不可达或该集合为空时，自动降级到本地
    哈希集合（效果弱但保证可用）。``term_id`` 非空时只检索该学期的切片，
    同时保留 ``term_id`` 为空串的通用切片。
    """
    top_k = top_k or settings.TOP_K
    where = _term_filter(term_id)

    if embeddings.remote_enabled():
        try:
            vec = (await embeddings.remote_embed_texts([query]))[0]
            col = vc.get_collection(KIND_REMOTE, len(vec))
            if await asyncio.to_thread(_count, col) > 0:
                res = await asyncio.to_thread(_query, col, vec, top_k, where)
                hits = _format_hits((res.get("documents") or [[]])[0],
                                    (res.get("metadatas") or [[]])[0],
                                    (res.get("distances") or [[]])[0])
                if hits:
                    return hits
        except OllamaError as exc:
            logger.warning("远程向量检索不可用，已降级本地索引：%s", exc)

    col = vc.local_collection()
    if await asyncio.to_thread(_count, col) == 0:
        return []
    vec = (await asyncio.to_thread(embeddings.local_embed_texts, [query]))[0]
    res = await asyncio.to_thread(_query, col, vec, top_k, where)
    return _format_hits((res.get("documents") or [[]])[0],
                        (res.get("metadatas") or [[]])[0],
                        (res.get("distances") or [[]])[0])


def keyword_search(keyword: str, top_k: Optional[int] = None,
                   term_id: Optional[str] = None) -> List[Dict]:
    """字面关键词检索：返回正文**包含**该关键词的切片。

    走 Chroma 的 ``where_document={"$contains": ...}``，完全不依赖向量，
    因此网关挂掉也能用。这是语义通道的兜底——「问学时就该找到写着学时的那页」，
    而本地哈希向量在这类查询上几乎必然失手。
    """
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    col = vc.preferred_read_collection()
    if col is None:
        return []
    try:
        got = _read(
            col.get,
            where=_term_filter(term_id),
            where_document={"$contains": keyword},
            limit=top_k or settings.TOP_K,
            include=["documents", "metadatas"],
        )
    except Exception as exc:  # Chroma 对部分过滤组合会抛错，降级为无结果
        logger.warning("字面检索失败（关键词=%s）：%s", keyword, exc)
        return []
    docs = got.get("documents") or []
    metas = got.get("metadatas") or []
    # get() 不返回距离，字面命中不参与打分（RRF 只用排名）
    return _format_hits(docs, metas, [None] * len(docs))


async def keyword_search_async(keyword: str, top_k: Optional[int] = None,
                               term_id: Optional[str] = None) -> List[Dict]:
    """``keyword_search`` 的异步入口：Chroma 本地读取放到线程池。"""
    return await asyncio.to_thread(keyword_search, keyword, top_k, term_id)


def count(term_id: Optional[str] = None) -> int:
    """当前向量库中的切片数量（两套集合内容一致，取最大值即真实切片数）。"""
    where = _term_filter(term_id)
    counts = [len(_read(col.get, where=where, include=[])["ids"]) if where
              else _count(col)
              for col in vc.existing_collections()]
    return max(counts) if counts else 0


def list_documents(term_id: Optional[str] = None) -> List[Dict]:
    """列出已入库文档及其切片数（按 doc 元数据聚合）。

    返回：``[{"doc": str, "chunks": int}]``，按文档名排序。
    双索引下取各集合的最大值，避免远程集合缺失时把数量算少。
    """
    agg: Dict[str, int] = {}
    for col in vc.existing_collections():
        if _count(col) == 0:
            continue
        per_col: Dict[str, int] = {}
        for meta in (_read(col.get, where=_term_filter(term_id),
                           include=["metadatas"]).get("metadatas") or []):
            doc = (meta or {}).get("doc", "unknown")
            per_col[doc] = per_col.get(doc, 0) + 1
        for doc, n in per_col.items():
            agg[doc] = max(agg.get(doc, 0), n)
    return [{"doc": doc, "chunks": n} for doc, n in sorted(agg.items())]


def _delete_where(where: Dict) -> int:
    """在全部集合中按条件删除，返回删除的切片数（以单集合最大值计）。"""
    removed = 0
    with _INDEX_LOCK:
        for col in vc.existing_collections():
            try:
                ids = (col.get(where=where, include=[]) or {}).get("ids") or []
                if ids:
                    col.delete(where=where)
                    removed = max(removed, len(ids))
            except Exception as exc:  # 无匹配时 Chroma 可能抛错，忽略即可
                logger.debug("删除切片失败（%s）：%s", col.name, exc)
    return removed


def delete_document(doc: str, term_id: Optional[str] = None) -> int:
    """按文档名删除其全部切片，返回删除的切片数（文档不存在返回 0）。"""
    where = {"doc": doc}
    if term_id:
        where = {"$and": [{"doc": doc}, _term_filter(term_id)]}
    return _delete_where(where)


def delete_by_file_id(file_id: str) -> int:
    """按 ``file_id`` 精确删除某个课程资料文件的全部切片。

    返回删除的切片数（不存在返回 0）。课程资料的清除/重建统一走此函数，
    以避免同名文件（跨文件夹）互相串号。
    """
    if not file_id:
        return 0
    return _delete_where({"file_id": str(file_id)})


def delete_by_doc(doc_id: str) -> None:
    """按文档标识删除其所有切片（doc metadata 匹配）。

    云盘「加入知识库」时 chunk 的 doc 字段用 CourseFile.id（唯一），
    故删除文件时可据此精确清理向量，避免残留。
    """
    if not doc_id:
        return
    _delete_where({"doc": doc_id})


def reset_collection() -> None:
    """清空全部集合（删除并重建）。主要用于测试 / 重建索引。"""
    vc.drop_all()
