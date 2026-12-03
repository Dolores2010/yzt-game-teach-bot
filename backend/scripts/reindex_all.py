"""一次性全量重建向量索引。

用途：切换嵌入后端（如从本地哈希切到网关 ``BAAI/bge-m3``）后，已入库切片仍是
旧后端的向量，需要重跑一遍让双索引（remote + local）都填满。

顺带清理改造前那个**不带后端/维度后缀**的遗留集合（如 ``course_materials``），
它里面是旧的 512 维哈希向量，重建后即为无用数据。正常读写路径刻意不碰它，
只在此处统一删除。

范围：重建「课程资料」（``material_files`` 表）的全部可解析文件。经云盘
``/api/course/files/*`` 手动入库的 ``CourseFile`` 不在此列——那套体系需在页面上
重新点「加入知识库」。两套并行体系待后续收敛。

用法（在 backend 目录下、激活虚拟环境后）::

    python scripts/reindex_all.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# 允许以脚本方式直接运行（python scripts/reindex_all.py）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db import vector_collections as vc  # noqa: E402
from app.db import vector_store  # noqa: E402
from app.db.models.material import MaterialFile  # noqa: E402
from app.db.session import session_scope  # noqa: E402
from app.services import material_rag  # noqa: E402


def _drop_legacy_collection() -> None:
    """删除改造前的裸名集合（若存在）。"""
    legacy = settings.CHROMA_COLLECTION
    client = vc.get_client()
    names = {c.name for c in client.list_collections()}
    if legacy in names:
        client.delete_collection(legacy)
        print(f"已删除遗留集合：{legacy}")


def _load_files() -> list[dict]:
    """取出全部课程资料文件行（脱离 session，供后续异步重建使用）。"""
    with session_scope() as session:
        rows = session.execute(
            select(MaterialFile).order_by(MaterialFile.uploaded_at)
        ).scalars().all()
        return [row.to_dict() for row in rows]


async def main() -> None:
    print(f"嵌入后端 = {settings.EMBEDDING_BACKEND}，嵌入模型 = {settings.LLM_EMBED_MODEL}")
    _drop_legacy_collection()
    print(f"重建前切片数：{vector_store.count()}")

    files = _load_files()
    print(f"待重建文件数：{len(files)}")
    stats = {"indexed": 0, "skipped": 0, "failed": 0}
    for file_row in files:
        # index_file 幂等且不抛异常，失败只在返回值里标记
        result = await material_rag.index_file(file_row)
        status = result.get("status", "failed")
        stats[status] = stats.get(status, 0) + 1
        detail = result.get("error", f"{result.get('chunks', 0)} 片")
        print(f"  [{status}] {file_row['file_name']} -> {detail}")

    print(f"完成：入库 {stats['indexed']} 个，跳过 {stats['skipped']} 个，失败 {stats['failed']} 个")
    for col in vc.existing_collections():
        print(f"  集合 {col.name}: {col.count()} 片")


if __name__ == "__main__":
    asyncio.run(main())
