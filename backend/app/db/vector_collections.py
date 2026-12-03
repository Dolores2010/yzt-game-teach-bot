"""Chroma 集合解析：按「嵌入后端 + 向量维度」分集合存放。

**为什么要拆集合**：Chroma 的一个 collection 只接受固定维度的向量。本项目同时
维护两套嵌入——网关 ``BAAI/bge-m3``（1024 维）与本地字符 n-gram 哈希（512 维）——
若共用一个集合，维度一冲突就会报错。改动前的处理方式是捕获异常后调
``_rebuild_collection()`` **删除并重建整个集合**，等于嵌入后端一抖动就把整个
知识库静默清空。

现在把后端与维度编进集合名（如 ``course_materials_remote1024`` /
``course_materials_local512``），物理上不可能撞维度，那段删库逻辑随之删除。
"""
from __future__ import annotations

import threading
from typing import Dict, List

import chromadb

from app.core.config import settings

KIND_REMOTE = "remote"
KIND_LOCAL = "local"

_client = None
_collections: Dict[str, object] = {}  # 集合名 -> Collection，进程内缓存
# Chroma 的 PersistentClient 内部持有 SQLite 连接；首次创建和集合缓存写入
# 都必须串行，否则并发上传时可能出现「client instance already exists」或
# 同一集合被重复创建。仅保护初始化，不包裹 query/add。
_init_lock = threading.RLock()


def get_client():
    """获取持久化客户端单例（线程安全）。"""
    global _client
    if _client is not None:
        return _client
    with _init_lock:
        if _client is None:
            settings.ensure_dirs()
            _client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
    return _client


def collection_name(kind: str, dim: int) -> str:
    """集合名 = ``{基础名}_{后端}{维度}``。"""
    return f"{settings.CHROMA_COLLECTION}_{kind}{dim}"


def get_collection(kind: str, dim: int):
    """获取（或创建）指定后端 + 维度的集合，使用余弦距离。"""
    name = collection_name(kind, dim)
    col = _collections.get(name)
    if col is not None:
        return col
    with _init_lock:
        col = _collections.get(name)
        if col is None:
            col = get_client().get_or_create_collection(
                name=name, metadata={"hnsw:space": "cosine"}
            )
            _collections[name] = col
    return col


def local_collection():
    """本地哈希向量集合（维度由 ``LOCAL_EMBEDDING_DIM`` 决定）。"""
    return get_collection(KIND_LOCAL, max(64, settings.LOCAL_EMBEDDING_DIM))


def _own_names() -> List[str]:
    """列出本项目自己的集合名（按基础名前缀过滤，且排除遗留的裸名集合）。

    遗留集合（改造前那个不带后端/维度后缀的 ``course_materials``）刻意不纳入：
    它里面是旧的 512 维哈希向量，重建索引后即为无用数据，由
    ``scripts/reindex_all.py`` 统一清理，避免在正常读写路径里误碰。
    """
    prefix = f"{settings.CHROMA_COLLECTION}_"
    return sorted(
        c.name for c in get_client().list_collections() if c.name.startswith(prefix)
    )


def existing_collections() -> List[object]:
    """返回磁盘上已存在的全部本项目集合（用于统计 / 删除等跨集合操作）。"""
    result = []
    with _init_lock:
        for name in _own_names():
            if name not in _collections:
                _collections[name] = get_client().get_or_create_collection(
                    name=name, metadata={"hnsw:space": "cosine"}
                )
            result.append(_collections[name])
    return result


def preferred_read_collection():
    """挑一个用于「无需向量」的读取（如字面关键词检索）的集合。

    两套集合的 ``documents`` 与 ``metadatas`` 完全一致，只是向量不同，
    因此任选其一即可；优先 remote（通常更全），其次任意非空集合。
    """
    candidates = existing_collections()
    for col in candidates:
        if f"_{KIND_REMOTE}" in col.name and col.count() > 0:
            return col
    for col in candidates:
        if col.count() > 0:
            return col
    return None


def drop_all() -> None:
    """删除本项目全部集合（仅用于测试 / 全量重建索引）。"""
    global _collections
    with _init_lock:
        client = get_client()
        for name in _own_names():
            try:
                client.delete_collection(name)
            except Exception:
                pass
        _collections = {}
