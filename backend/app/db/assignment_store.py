"""作业文件 / 作业文件夹的 ORM 数据访问层。

替代原 ``session.py`` 中裸 SQL 的 assignment_files / assignment_folders 操作，
对外函数签名与返回结构（snake_case dict）不变。由查重路由复用（经
:mod:`app.db.plagiarism_store` 汇总再导出）。每函数独立开启事务。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from app.db.models.assignment import AssignmentFile, AssignmentFolder
from app.db.session import session_scope


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ============================= 作业文件 =============================
def create_assignment_file(file_id: str, file_name: str, file_path: str,
                           file_size: int, assignment_id: str, assignment_name: str,
                           uploaded_by: str = "teacher",
                           folder_id: Optional[str] = None,
                           term_id: Optional[str] = None) -> Dict[str, Any]:
    with session_scope() as s:
        row = AssignmentFile(
            file_id=file_id, file_name=file_name, file_path=file_path, file_size=file_size,
            assignment_id=assignment_id, assignment_name=assignment_name,
            uploaded_by=uploaded_by, uploaded_at=_now(), status="pending", folder_id=folder_id,
            term_id=term_id,
        )
        s.add(row)
        s.flush()
        return row.to_dict()


def get_assignment_file(file_id: str) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(AssignmentFile).where(AssignmentFile.file_id == file_id)
        ).scalar_one_or_none()
        return row.to_dict() if row else None


def find_assignment_file_by_name(file_name: str, folder_id: Optional[str],
                                 term_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """在同一学期、同一文件夹下按文件名查找已有作业文件（用于同名覆盖上传）。

    「同名」的判定范围与文件夹的同名判定保持一致：同层级 + 同学期。
    根目录以 ``folder_id IS NULL`` 表示。命中多行时取最早的一份作为覆盖目标，
    避免历史遗留的重复行导致每次覆盖落到不同记录上。
    """
    with session_scope() as s:
        stmt = select(AssignmentFile).where(AssignmentFile.file_name == file_name)
        stmt = stmt.where(AssignmentFile.folder_id == folder_id) if folder_id \
            else stmt.where(AssignmentFile.folder_id.is_(None))
        if term_id:
            stmt = stmt.where(AssignmentFile.term_id == term_id)
        row = s.execute(stmt.order_by(AssignmentFile.uploaded_at)).scalars().first()
        return row.to_dict() if row else None


def get_assignment_files_by_ids(file_ids: List[str]) -> List[Dict[str, Any]]:
    """按一组 file_id 批量获取作业文件（用于从选定文件范围创建查重任务）。"""
    if not file_ids:
        return []
    with session_scope() as s:
        rows = s.execute(
            select(AssignmentFile).where(AssignmentFile.file_id.in_(list(file_ids)))
        ).scalars().all()
        return [r.to_dict() for r in rows]


def list_assignment_files(assignment_id: Optional[str], page: int, page_size: int,
                          term_id: Optional[str] = None) -> Dict[str, Any]:
    with session_scope() as s:
        stmt = select(AssignmentFile)
        if assignment_id:
            stmt = stmt.where(AssignmentFile.assignment_id == assignment_id)
        if term_id:
            stmt = stmt.where(AssignmentFile.term_id == term_id)
        rows = s.execute(stmt.order_by(AssignmentFile.uploaded_at.desc())).scalars().all()
        total = len(rows)
        start = (page - 1) * page_size
        paged = rows[start:start + page_size]
        return {"total": total, "page": page, "page_size": page_size,
                "items": [r.to_dict() for r in paged]}


def list_descendant_folder_ids(folder_id: str,
                               term_id: Optional[str] = None) -> List[str]:
    """返回 ``folder_id`` 及其全部子孙文件夹的 ID（含自身）。

    一次取出本学期文件夹表后在内存里做广度优先展开，避免递归 SQL；``seen``
    兼作环路保护，脏数据形成父子环时不会死循环。
    """
    with session_scope() as s:
        stmt = select(AssignmentFolder.folder_id, AssignmentFolder.parent_id)
        if term_id:
            stmt = stmt.where(AssignmentFolder.term_id == term_id)
        rows = s.execute(stmt).all()

    children: Dict[Optional[str], List[str]] = {}
    for child_id, parent_id in rows:
        children.setdefault(parent_id, []).append(child_id)

    collected: List[str] = []
    seen = {folder_id}
    queue = [folder_id]
    while queue:
        current = queue.pop(0)
        collected.append(current)
        for child_id in children.get(current, []):
            if child_id not in seen:
                seen.add(child_id)
                queue.append(child_id)
    return collected


def list_assignment_files_by_folder(folder_id: Optional[str],
                                    term_id: Optional[str] = None,
                                    recursive: bool = False) -> List[Dict[str, Any]]:
    """列出文件夹下的作业文件。

    ``recursive=True`` 时连同所有子孙文件夹内的文件一并返回，供「按文件夹整体
    查重」取整棵子树；文件管理器逐层浏览须保持 ``False``，否则子文件夹的文件
    会被摊平到当前层。``folder_id`` 为空表示根目录（仅未归档到任何文件夹的文件），
    此时 ``recursive`` 不生效。
    """
    # 先在独立会话里解析子树，避免与下方查询嵌套两个 session
    folder_ids = list_descendant_folder_ids(folder_id, term_id) \
        if (folder_id and recursive) else None

    with session_scope() as s:
        stmt = select(AssignmentFile)
        if folder_ids is not None:
            stmt = stmt.where(AssignmentFile.folder_id.in_(folder_ids))
        elif folder_id:
            stmt = stmt.where(AssignmentFile.folder_id == folder_id)
        else:
            stmt = stmt.where(AssignmentFile.folder_id.is_(None))
        if term_id:
            stmt = stmt.where(AssignmentFile.term_id == term_id)
        rows = s.execute(stmt.order_by(AssignmentFile.uploaded_at.desc())).scalars().all()
        return [r.to_dict() for r in rows]


def update_assignment_file(file_id: str, **kwargs) -> None:
    with session_scope() as s:
        row = s.execute(
            select(AssignmentFile).where(AssignmentFile.file_id == file_id)
        ).scalar_one_or_none()
        if not row:
            return
        for key, value in kwargs.items():
            if hasattr(row, key):
                setattr(row, key, value)


def overwrite_assignment_file(file_id: str, file_path: str, file_size: int,
                              assignment_name: str) -> Optional[Dict[str, Any]]:
    """同名重复上传时覆盖已有作业文件记录：换新路径/大小、刷新上传时间。

    ``status`` 复位为 ``pending``——内容已换，上一轮查重的结论对新内容不再成立。
    """
    with session_scope() as s:
        row = s.execute(
            select(AssignmentFile).where(AssignmentFile.file_id == file_id)
        ).scalar_one_or_none()
        if not row:
            return None
        row.file_path = file_path
        row.file_size = file_size
        row.assignment_name = assignment_name
        row.uploaded_at = _now()
        row.status = "pending"
        s.flush()
        return row.to_dict()


def delete_assignment_file(file_id: str) -> bool:
    with session_scope() as s:
        deleted = s.query(AssignmentFile).filter(AssignmentFile.file_id == file_id).delete(
            synchronize_session=False
        )
        return deleted > 0


# ============================= 作业文件夹 =============================
def create_folder(folder_id: str, folder_name: str, parent_id: Optional[str],
                  assignment_id: str, term_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """新建作业文件夹。同学期同层级（同 assignment）重名返回 ``None``。"""
    with session_scope() as s:
        dup = select(AssignmentFolder).where(
            AssignmentFolder.folder_name == folder_name,
            AssignmentFolder.assignment_id == assignment_id,
        )
        dup = dup.where(AssignmentFolder.parent_id == parent_id) if parent_id \
            else dup.where(AssignmentFolder.parent_id.is_(None))
        if term_id:
            dup = dup.where(AssignmentFolder.term_id == term_id)
        if s.execute(dup).first():
            return None

        now = _now()
        row = AssignmentFolder(folder_id=folder_id, folder_name=folder_name,
                               parent_id=parent_id, assignment_id=assignment_id,
                               term_id=term_id, created_at=now, updated_at=now)
        s.add(row)
        s.flush()
        return row.to_dict()


def get_folder(folder_id: str) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(AssignmentFolder).where(AssignmentFolder.folder_id == folder_id)
        ).scalar_one_or_none()
        return row.to_dict() if row else None


def list_all_folders(assignment_id: str, term_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with session_scope() as s:
        stmt = select(AssignmentFolder).where(AssignmentFolder.assignment_id == assignment_id)
        if term_id:
            stmt = stmt.where(AssignmentFolder.term_id == term_id)
        rows = s.execute(stmt.order_by(AssignmentFolder.folder_name.asc())).scalars().all()
        return [r.to_dict() for r in rows]


def list_folders(parent_id: Optional[str], assignment_id: str,
                 term_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with session_scope() as s:
        stmt = select(AssignmentFolder).where(AssignmentFolder.assignment_id == assignment_id)
        stmt = stmt.where(AssignmentFolder.parent_id == parent_id) if parent_id \
            else stmt.where(AssignmentFolder.parent_id.is_(None))
        if term_id:
            stmt = stmt.where(AssignmentFolder.term_id == term_id)
        rows = s.execute(stmt.order_by(AssignmentFolder.folder_name.asc())).scalars().all()
        return [r.to_dict() for r in rows]


def update_folder(folder_id: str, **kwargs) -> Optional[Dict[str, Any]]:
    """更新作业文件夹（改名时同层重名守卫，冲突返回 ``None``）。"""
    with session_scope() as s:
        row = s.execute(
            select(AssignmentFolder).where(AssignmentFolder.folder_id == folder_id)
        ).scalar_one_or_none()
        if not row:
            return None

        if "folder_name" in kwargs:
            new_name = kwargs["folder_name"]
            dup = select(AssignmentFolder).where(
                AssignmentFolder.folder_name == new_name,
                AssignmentFolder.assignment_id == row.assignment_id,
                AssignmentFolder.folder_id != folder_id,
            )
            dup = dup.where(AssignmentFolder.parent_id == row.parent_id) if row.parent_id \
                else dup.where(AssignmentFolder.parent_id.is_(None))
            if s.execute(dup).first():
                return None

        kwargs.setdefault("updated_at", _now())
        for key, value in kwargs.items():
            if hasattr(row, key):
                setattr(row, key, value)
        s.flush()
        return row.to_dict()


def delete_folder(folder_id: str) -> bool:
    """删除文件夹并清空其直接所属的作业文件（与原 SQL 语义一致，不递归子夹）。"""
    with session_scope() as s:
        s.query(AssignmentFile).filter(AssignmentFile.folder_id == folder_id).delete(
            synchronize_session=False
        )
        deleted = s.query(AssignmentFolder).filter(
            AssignmentFolder.folder_id == folder_id
        ).delete(synchronize_session=False)
        return deleted > 0
