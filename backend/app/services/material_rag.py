"""课程资料 ↔ 知识库（RAG 向量库）桥接服务。

将「资料文件变更」翻译为「向量库同步」，使路由层保持轻薄：
- 上传 / 替换文件 -> :func:`index_file`（可入库类型才解析入库，否则标记 skipped）
- 删除文件           -> :func:`purge_file`
- 递归删除文件夹     -> :func:`purge_subtree`

按 ``file_id`` 精确索引/清除（见 :func:`app.db.vector_store.delete_by_file_id`），
避免同名文件跨文件夹互相串号。仅 ``settings.SUPPORTED_EXTENSIONS``
（pdf/docx/pptx/xlsx/xls/html/txt 等）会被解析入库，其余类型仅存储 + 可下载；
真实格式由 :func:`app.services.document_processor.sniff_format` 按内容判定，
故扩展名写着 ``.doc`` 而实为 HTML 的文件同样能入库。
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Dict

from app.core.config import settings
from app.core.embeddings import OllamaError
from app.db import material_store as db
from app.db import vector_store
from app.services.document_processor import DocumentParseError, process_document

logger = logging.getLogger("yzt")

# 可被解析并入知识库的类型（其余类型仅存储、可下载，不入库）
INDEXABLE = settings.SUPPORTED_EXTENSIONS


async def index_file(file_row: Dict[str, Any]) -> Dict[str, Any]:
    """解析并（重新）索引单个课程资料文件，同步更新其 DB 状态。

    幂等：内部先按 ``file_id`` 清除旧切片再入库，因此可用于「替换 / 重命名后重建」。
    解析或嵌入失败时标记 ``failed`` 但不抛出——上传流程仍成功、文件仍可下载。
    """
    file_id = file_row["file_id"]
    suffix = (file_row.get("suffix") or Path(file_row["file_name"]).suffix).lower()
    folder_id = file_row.get("folder_id") or ""
    term_id = file_row.get("term_id") or ""

    # 不可入库类型：仅标记 skipped
    if suffix not in INDEXABLE:
        db.update_material_file(file_id, status="skipped", chunk_count=0)
        return {"status": "skipped", "chunks": 0}

    try:
        chunks = await asyncio.to_thread(process_document, Path(file_row["file_path"]))
        # 幂等重建：先清旧切片
        vector_store.delete_by_file_id(file_id)
        n = await vector_store.add_chunks(
            chunks,
            extra_meta={"file_id": file_id, "folder_id": folder_id, "term_id": term_id},
        )
    except DocumentParseError as exc:
        logger.warning("资料解析失败（%s）：%s", file_row.get("file_name"), exc)
        db.update_material_file(file_id, status="failed", chunk_count=0)
        return {"status": "failed", "chunks": 0, "error": str(exc)}
    except OllamaError as exc:
        logger.warning("资料嵌入失败（%s）：%s", file_row.get("file_name"), exc)
        db.update_material_file(file_id, status="failed", chunk_count=0)
        return {"status": "failed", "chunks": 0, "error": str(exc)}
    except Exception as exc:  # 兜底，避免单文件异常影响整体
        logger.exception("资料入库异常（%s）", file_row.get("file_name"))
        db.update_material_file(file_id, status="failed", chunk_count=0)
        return {"status": "failed", "chunks": 0, "error": str(exc)}

    db.update_material_file(file_id, status="indexed", chunk_count=n)
    return {"status": "indexed", "chunks": n}


async def purge_file(file_id: str) -> Dict[str, Any]:
    """删除单个文件：清 Chroma 切片 + 删磁盘 + 删 DB 行。"""
    row = db.get_material_file(file_id)
    if not row:
        return {"removed_chunks": 0, "deleted": False}

    removed = vector_store.delete_by_file_id(file_id)
    _unlink_quiet(row.get("file_path"))
    db.delete_material_file(file_id)
    return {"removed_chunks": removed, "deleted": True}


async def purge_subtree(folder_id: str) -> Dict[str, Any]:
    """递归删除文件夹子树：逐个文件清 Chroma + 删磁盘，再删 DB 子树。"""
    tree = db.get_material_folder_descendants(folder_id)
    files = tree.get("files", [])

    removed_chunks = 0
    for f in files:
        removed_chunks += vector_store.delete_by_file_id(f["file_id"])
        _unlink_quiet(f.get("file_path"))

    db.delete_material_subtree(folder_id)
    return {
        "removed_files": len(files),
        "removed_folders": len(tree.get("folder_ids", [])),
        "removed_chunks": removed_chunks,
    }


def _unlink_quiet(file_path: Any) -> None:
    """删除磁盘文件，忽略不存在/权限等异常（仅记日志）。"""
    if not file_path:
        return
    try:
        Path(file_path).unlink(missing_ok=True)
    except Exception as exc:  # pragma: no cover - 磁盘异常不阻断主流程
        logger.warning("删除磁盘文件失败（%s）：%s", file_path, exc)
