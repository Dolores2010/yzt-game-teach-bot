"""课程资料跨学年继承服务。

新学年开课时，可从旧学年「有选择地」把课程资料复制过来：
- 选中的文件夹按原层级在新学年重建（自动补齐其祖先文件夹，保证树结构完整）；
- 选中的文件复制磁盘副本 + 新建资料行 + 重建知识库索引（新学期独立的向量切片）。

继承是「复制」而非「引用」：新学年的资料可独立增删改，不影响旧学年归档数据。
同名冲突按「文件夹复用、文件跳过」处理，因此可重复执行（幂等补充）。
"""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.db import material_store as mdb
from app.services import material_rag

logger = logging.getLogger("yzt")


def _descendant_folder_ids(src_folders: List[Dict[str, Any]],
                           roots: List[str]) -> List[str]:
    """按 ``parent_id`` 内存 BFS，展开选中文件夹的整棵子树（含自身）。

    前端勾选一个文件夹意味着「连同里面的内容一起继承」，故此处补齐后代，
    再由调用方收集各层文件。
    """
    children: Dict[str, List[str]] = {}
    for f in src_folders:
        children.setdefault(f.get("parent_id") or "", []).append(f["folder_id"])

    seen: set[str] = set()
    queue = list(roots)
    while queue:
        cur = queue.pop(0)
        if cur in seen:
            continue
        seen.add(cur)
        queue.extend(children.get(cur, []))
    return list(seen)


def _collect_source_folders(src_folders: List[Dict[str, Any]],
                            folder_ids: List[str],
                            file_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """算出需要复制的源文件夹，并按「父先于子」排序。

    选中项的祖先会自动补齐——否则子文件夹在新学年无处挂载。
    """
    by_id = {f["folder_id"]: f for f in src_folders}
    needed: set[str] = set()

    def add_with_ancestors(fid: Optional[str]) -> None:
        cur = fid
        while cur and cur in by_id and cur not in needed:
            needed.add(cur)
            cur = by_id[cur].get("parent_id")

    for fid in folder_ids:
        add_with_ancestors(fid)
    for row in file_rows:
        add_with_ancestors(row.get("folder_id"))

    # 按深度升序，确保创建父文件夹时其 parent 已存在
    def depth(fid: str) -> int:
        n, cur = 0, by_id[fid].get("parent_id")
        while cur and cur in by_id:
            n += 1
            cur = by_id[cur].get("parent_id")
        return n

    return sorted((by_id[fid] for fid in needed), key=lambda f: depth(f["folder_id"]))


def _copy_folders(ordered: List[Dict[str, Any]], to_term_id: str) -> Dict[str, str]:
    """在目标学期重建文件夹树，返回「源文件夹 id → 目标文件夹 id」映射。

    目标学期同层级已存在同名文件夹时复用，不重复创建。
    """
    existing = mdb.list_material_folders(to_term_id)
    by_key = {(f.get("parent_id") or "", f["folder_name"]): f["folder_id"] for f in existing}
    id_map: Dict[str, str] = {}

    for src in ordered:
        src_parent = src.get("parent_id") or ""
        new_parent = id_map.get(src_parent, "") if src_parent else ""
        key = (new_parent, src["folder_name"])
        if key in by_key:
            id_map[src["folder_id"]] = by_key[key]
            continue

        new_id = f"mf_{uuid.uuid4().hex[:8]}"
        created = mdb.create_material_folder(
            folder_id=new_id,
            folder_name=src["folder_name"],
            parent_id=new_parent or None,
            term_id=to_term_id,
        )
        # 并发下重名冲突返回 None，退化为复用已有项
        if created is None:
            refreshed = mdb.list_material_folders(to_term_id)
            match = next((f for f in refreshed
                          if (f.get("parent_id") or "") == new_parent
                          and f["folder_name"] == src["folder_name"]), None)
            if match is None:
                continue
            new_id = match["folder_id"]
        id_map[src["folder_id"]] = new_id
        by_key[key] = new_id

    return id_map


async def _copy_file(row: Dict[str, Any], target_folder_id: str, to_term_id: str) -> bool:
    """复制单个资料文件（磁盘副本 + DB 行 + 知识库索引）。返回是否成功。"""
    src_path = row.get("file_path")
    if not src_path or not Path(src_path).exists():
        logger.warning("继承跳过：源文件缺失（%s）", row.get("file_name"))
        return False

    settings.ensure_dirs()
    file_id = f"mfile_{uuid.uuid4().hex[:8]}"
    new_path = settings.UPLOAD_DIR / f"{file_id}_{row['file_name']}"
    try:
        new_path.write_bytes(Path(src_path).read_bytes())
    except Exception as exc:  # 单文件失败不阻断整批继承
        logger.warning("继承失败：复制磁盘文件出错（%s）：%s", row.get("file_name"), exc)
        return False

    created = mdb.create_material_file(
        file_id=file_id,
        file_name=row["file_name"],
        file_path=str(new_path),
        file_size=row.get("file_size") or new_path.stat().st_size,
        folder_id=target_folder_id or None,
        suffix=row.get("suffix") or Path(row["file_name"]).suffix.lower(),
        uploaded_by=row.get("uploaded_by") or "leader",
        term_id=to_term_id,
    )
    # 新学期独立建索引：切片带新 term_id，不与旧学年共享
    await material_rag.index_file(created)
    return True


async def inherit_materials(from_term_id: str, to_term_id: str,
                            folder_ids: List[str],
                            file_ids: List[str]) -> Dict[str, Any]:
    """把旧学期选中的资料继承到目标学期。

    选中文件夹会连同其整棵子树（子文件夹 + 其中全部文件）一并继承；
    ``file_ids`` 用于额外挑选零散文件。

    返回 ``{"folders": 新建文件夹数, "files": 复制文件数, "skipped": 跳过数}``。
    目标文件夹下已存在同名文件时跳过，便于分批多次继承。
    """
    src_folders = mdb.list_material_folders(from_term_id)
    src_folder_ids = {f["folder_id"] for f in src_folders}

    # 展开选中文件夹的子树，其中的文件一并纳入继承范围
    selected_roots = [fid for fid in folder_ids if fid in src_folder_ids]
    subtree_ids = _descendant_folder_ids(src_folders, selected_roots)

    # 只接受确属源学期的文件，避免越权复制其他学期数据
    file_rows: List[Dict[str, Any]] = []
    seen_files: set[str] = set()
    skipped = 0
    for fid in subtree_ids:
        for row in mdb.list_material_files_by_folder(fid, from_term_id):
            if row["file_id"] not in seen_files:
                seen_files.add(row["file_id"])
                file_rows.append(row)
    for fid in file_ids:
        if fid in seen_files:
            continue
        row = mdb.get_material_file(fid)
        if not row or (row.get("term_id") or "") != from_term_id:
            skipped += 1
            continue
        seen_files.add(fid)
        file_rows.append(row)

    ordered = _collect_source_folders(src_folders, subtree_ids, file_rows)
    before = len(mdb.list_material_folders(to_term_id))
    id_map = _copy_folders(ordered, to_term_id)
    created_folders = len(mdb.list_material_folders(to_term_id)) - before

    copied = 0
    for row in file_rows:
        target_folder = id_map.get(row.get("folder_id") or "", "")
        existing_names = {
            f["file_name"] for f in mdb.list_material_files_by_folder(
                target_folder or None, to_term_id
            )
        }
        if row["file_name"] in existing_names:
            skipped += 1
            continue
        if await _copy_file(row, target_folder, to_term_id):
            copied += 1
        else:
            skipped += 1

    return {"folders": created_folders, "files": copied, "skipped": skipped}
