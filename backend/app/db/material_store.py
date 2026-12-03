"""课程资料文件夹 / 文件的 ORM 数据访问层。

替代原 ``session.py`` 中基于裸 SQL 的 material_* 函数：对外函数签名与返回结构
（snake_case dict）保持不变，供 :mod:`app.services.material_rag` 与
``course.py`` 资料端点直接复用，因此这两处仅需把导入指向本模块。

每个函数各自开启一次 :func:`session_scope` 事务（等价于原 ``get_conn()`` 语义），
在事务内即完成 ``to_dict()`` 物化，避免返回游离 ORM 实例。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from app.db.models.material import MaterialFile, MaterialFolder
from app.db.session import session_scope


def _now() -> str:
    """当前时间的 ISO 字符串（秒级），与原 sqlite 存储语义一致。"""
    return datetime.now().isoformat(timespec="seconds")


# ============================= 课程资料文件夹 =============================
def create_material_folder(folder_id: str, folder_name: str, parent_id: Optional[str],
                           term_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """新建课程资料文件夹。同层级重名返回 ``None``（供上层判定冲突）。

    重名判定限定在同一学期内——不同学年可以有同名的资料目录。
    """
    with session_scope() as s:
        stmt = select(MaterialFolder).where(MaterialFolder.folder_name == folder_name)
        stmt = stmt.where(MaterialFolder.parent_id == parent_id) if parent_id \
            else stmt.where(MaterialFolder.parent_id.is_(None))
        if term_id:
            stmt = stmt.where(MaterialFolder.term_id == term_id)
        if s.execute(stmt).first():
            return None

        now = _now()
        row = MaterialFolder(folder_id=folder_id, folder_name=folder_name,
                             parent_id=parent_id, term_id=term_id,
                             created_at=now, updated_at=now)
        s.add(row)
        s.flush()
        return row.to_dict()


def get_material_folder(folder_id: str) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(MaterialFolder).where(MaterialFolder.folder_id == folder_id)
        ).scalar_one_or_none()
        return row.to_dict() if row else None


def list_material_folders(term_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """某学期的全部文件夹（扁平，前端建树）。"""
    with session_scope() as s:
        stmt = select(MaterialFolder)
        if term_id:
            stmt = stmt.where(MaterialFolder.term_id == term_id)
        rows = s.execute(stmt.order_by(MaterialFolder.folder_name.asc())).scalars().all()
        return [r.to_dict() for r in rows]


def list_material_folders_by_parent(parent_id: Optional[str],
                                    term_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with session_scope() as s:
        stmt = select(MaterialFolder)
        stmt = stmt.where(MaterialFolder.parent_id == parent_id) if parent_id \
            else stmt.where(MaterialFolder.parent_id.is_(None))
        if term_id:
            stmt = stmt.where(MaterialFolder.term_id == term_id)
        rows = s.execute(stmt.order_by(MaterialFolder.folder_name.asc())).scalars().all()
        return [r.to_dict() for r in rows]


def update_material_folder(folder_id: str, **kwargs) -> Optional[Dict[str, Any]]:
    """更新文件夹（改名时做同层重名守卫，冲突返回 ``None``）。"""
    with session_scope() as s:
        row = s.execute(
            select(MaterialFolder).where(MaterialFolder.folder_id == folder_id)
        ).scalar_one_or_none()
        if not row:
            return None

        if "folder_name" in kwargs:
            new_name = kwargs["folder_name"]
            dup = select(MaterialFolder).where(
                MaterialFolder.folder_name == new_name,
                MaterialFolder.folder_id != folder_id,
                MaterialFolder.term_id == row.term_id,
            )
            dup = dup.where(MaterialFolder.parent_id == row.parent_id) if row.parent_id \
                else dup.where(MaterialFolder.parent_id.is_(None))
            if s.execute(dup).first():
                return None

        kwargs.setdefault("updated_at", _now())
        for key, value in kwargs.items():
            if hasattr(row, key):
                setattr(row, key, value)
        s.flush()
        return row.to_dict()


def get_material_folder_descendants(folder_id: str) -> Dict[str, Any]:
    """收集某文件夹整棵子树（含自身）：全部后代文件夹 id 与全部文件行。

    基于 ``parent_id`` 内存 BFS，返回 ``{"folder_ids": [...], "files": [{...}]}``，
    供递归删除前先清理 Chroma 切片与磁盘文件。
    """
    with session_scope() as s:
        all_folders = s.execute(
            select(MaterialFolder.folder_id, MaterialFolder.parent_id)
        ).all()
        children_map: Dict[Optional[str], List[str]] = {}
        for fid, pid in all_folders:
            children_map.setdefault(pid, []).append(fid)

        folder_ids: List[str] = []
        queue: List[str] = [folder_id]
        while queue:
            cur = queue.pop(0)
            folder_ids.append(cur)
            queue.extend(children_map.get(cur, []))

        files = s.execute(
            select(MaterialFile).where(MaterialFile.folder_id.in_(folder_ids))
        ).scalars().all()
        return {"folder_ids": folder_ids, "files": [f.to_dict() for f in files]}


def delete_material_subtree(folder_id: str) -> bool:
    """删除整棵子树的文件夹行与文件行（单事务）。

    调用方须在此之前完成 Chroma 切片与磁盘文件清理
    （用 :func:`get_material_folder_descendants` 拿到清单）。
    """
    tree = get_material_folder_descendants(folder_id)
    folder_ids = tree["folder_ids"]
    if not folder_ids:
        return False
    with session_scope() as s:
        s.query(MaterialFile).filter(MaterialFile.folder_id.in_(folder_ids)).delete(
            synchronize_session=False
        )
        deleted = s.query(MaterialFolder).filter(
            MaterialFolder.folder_id.in_(folder_ids)
        ).delete(synchronize_session=False)
        return deleted > 0


# ============================= 课程资料文件 =============================
def create_material_file(file_id: str, file_name: str, file_path: str, file_size: int,
                         folder_id: Optional[str], suffix: str,
                         status: str = "pending", uploaded_by: str = "leader",
                         term_id: Optional[str] = None) -> Dict[str, Any]:
    with session_scope() as s:
        now = _now()
        row = MaterialFile(
            file_id=file_id, file_name=file_name, file_path=file_path, file_size=file_size,
            folder_id=folder_id, term_id=term_id, suffix=suffix, status=status, chunk_count=0,
            uploaded_by=uploaded_by, uploaded_at=now, updated_at=now,
        )
        s.add(row)
        s.flush()
        return row.to_dict()


def get_material_file(file_id: str) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(MaterialFile).where(MaterialFile.file_id == file_id)
        ).scalar_one_or_none()
        return row.to_dict() if row else None


def find_material_file_by_name(file_name: str, folder_id: Optional[str],
                               term_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """在同一学期、同一文件夹下按文件名查找已有资料文件（用于同名覆盖上传）。

    判定范围与文件夹的同名判定一致：同层级 + 同学期，根目录为 ``folder_id IS NULL``。
    命中多行时取最早的一份，避免历史遗留重复行导致每次覆盖落到不同记录。
    """
    with session_scope() as s:
        stmt = select(MaterialFile).where(MaterialFile.file_name == file_name)
        stmt = stmt.where(MaterialFile.folder_id == folder_id) if folder_id \
            else stmt.where(MaterialFile.folder_id.is_(None))
        if term_id:
            stmt = stmt.where(MaterialFile.term_id == term_id)
        row = s.execute(stmt.order_by(MaterialFile.uploaded_at)).scalars().first()
        return row.to_dict() if row else None


def list_material_files_by_folder(folder_id: Optional[str],
                                  term_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with session_scope() as s:
        stmt = select(MaterialFile)
        stmt = stmt.where(MaterialFile.folder_id == folder_id) if folder_id \
            else stmt.where(MaterialFile.folder_id.is_(None))
        if term_id:
            stmt = stmt.where(MaterialFile.term_id == term_id)
        rows = s.execute(stmt.order_by(MaterialFile.uploaded_at.desc())).scalars().all()
        return [r.to_dict() for r in rows]


def update_material_file(file_id: str, **kwargs) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(MaterialFile).where(MaterialFile.file_id == file_id)
        ).scalar_one_or_none()
        if not row:
            return None
        kwargs.setdefault("updated_at", _now())
        for key, value in kwargs.items():
            if hasattr(row, key):
                setattr(row, key, value)
        s.flush()
        return row.to_dict()


def delete_material_file(file_id: str) -> bool:
    with session_scope() as s:
        deleted = s.query(MaterialFile).filter(MaterialFile.file_id == file_id).delete(
            synchronize_session=False
        )
        return deleted > 0
