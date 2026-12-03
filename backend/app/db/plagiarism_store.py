"""查重任务 / 记录 / 配置 / 报告模板的 ORM 数据访问层。

替代原 ``session.py`` 中裸 SQL 的 plagiarism_* 操作，对外函数签名与返回结构
（snake_case dict）保持不变，供 :mod:`app.services.plagiarism_service` 与查重路由
复用——两处仅需把导入指向本模块。作业文件/文件夹函数从
:mod:`app.db.assignment_store` 汇总再导出，使路由只依赖单一 ``db`` 模块。
每函数独立开启一次事务（等价原 ``get_conn()`` 语义），事务内完成 ``to_dict()`` 物化。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select

# 作业文件 / 文件夹操作再导出（供查重路由以单一 db 模块访问）
from app.db.assignment_store import (  # noqa: F401
    create_assignment_file,
    create_folder,
    delete_assignment_file,
    delete_folder,
    find_assignment_file_by_name,
    get_assignment_file,
    get_assignment_files_by_ids,
    get_folder,
    list_all_folders,
    list_assignment_files,
    list_assignment_files_by_folder,
    list_folders,
    overwrite_assignment_file,
    update_assignment_file,
    update_folder,
)
from app.db.models.plagiarism import (
    PlagiarismConfig,
    PlagiarismRecord,
    PlagiarismTask,
    PlagiarismTemplate,
)
from app.db.session import session_scope


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ============================= 查重任务 =============================
def create_plagiarism_task(task_id: str, assignment_id: str, file_path: Optional[str],
                           threshold: float = 0.7, code_weight: float = 0.4,
                           report_weight: float = 0.6, assignment_name: str = "",
                           source_type: str = "upload", source_file_ids: str = "",
                           template_id: str = "", code_threshold: float = 0.75,
                           report_threshold: float = 0.75,
                           term_id: Optional[str] = None) -> Dict[str, Any]:
    with session_scope() as s:
        row = PlagiarismTask(
            task_id=task_id, assignment_id=assignment_id, status="processing",
            threshold=threshold, code_threshold=code_threshold, report_threshold=report_threshold,
            code_weight=code_weight, report_weight=report_weight, file_path=file_path,
            assignment_name=assignment_name, source_type=source_type,
            source_file_ids=source_file_ids, template_id=template_id, term_id=term_id,
            created_at=_now(),
        )
        s.add(row)
        s.flush()
        return row.to_dict()


def get_plagiarism_task(task_id: str) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(PlagiarismTask).where(PlagiarismTask.task_id == task_id)
        ).scalar_one_or_none()
        return row.to_dict() if row else None


def update_plagiarism_task(task_id: str, **kwargs) -> None:
    with session_scope() as s:
        row = s.execute(
            select(PlagiarismTask).where(PlagiarismTask.task_id == task_id)
        ).scalar_one_or_none()
        if not row:
            return
        for key, value in kwargs.items():
            if hasattr(row, key):
                setattr(row, key, value)


def list_plagiarism_tasks(status: Optional[str], page: int, page_size: int,
                          term_id: Optional[str] = None) -> Dict[str, Any]:
    with session_scope() as s:
        stmt = select(PlagiarismTask)
        if status:
            stmt = stmt.where(PlagiarismTask.status == status)
        if term_id:
            stmt = stmt.where(PlagiarismTask.term_id == term_id)
        rows = s.execute(stmt.order_by(PlagiarismTask.created_at.desc())).scalars().all()
        total = len(rows)
        start = (page - 1) * page_size
        paged = rows[start:start + page_size]
        return {"total": total, "page": page, "page_size": page_size,
                "items": [r.to_dict() for r in paged]}


def fail_stale_processing_tasks(reason: str) -> List[str]:
    """把所有仍停留在 ``processing`` 的任务判为失败，返回被回收的任务 ID。

    查重在进程内的 ``BackgroundTasks`` 线程里跑，进程一旦退出（重启、崩溃、
    被 OOM killer 杀掉）就没有任何东西会继续推进它——任务行会永远停在
    ``processing``，界面上表现为「查重任务一直没有结束」。应用启动时此刻
    必然没有任务在跑，因此把残留行一次性回收是安全的。
    """
    with session_scope() as s:
        rows = s.execute(
            select(PlagiarismTask).where(PlagiarismTask.status == "processing")
        ).scalars().all()
        for row in rows:
            row.status = "failed"
            row.error_msg = reason
            row.completed_at = _now()
        return [r.task_id for r in rows]


def delete_plagiarism_task(task_id: str) -> bool:
    with session_scope() as s:
        s.query(PlagiarismRecord).filter(PlagiarismRecord.task_id == task_id).delete(
            synchronize_session=False
        )
        deleted = s.query(PlagiarismTask).filter(PlagiarismTask.task_id == task_id).delete(
            synchronize_session=False
        )
        return deleted > 0


# ============================= 查重记录 =============================
def create_plagiarism_record(task_id: str, student1_id: str, student1_name: str,
                             student2_id: str, student2_name: str,
                             code_similarity: float, report_similarity: float,
                             combined_similarity: float, risk_level: str) -> int:
    with session_scope() as s:
        row = PlagiarismRecord(
            task_id=task_id, student1_id=student1_id, student1_name=student1_name,
            student2_id=student2_id, student2_name=student2_name,
            code_similarity=code_similarity, report_similarity=report_similarity,
            combined_similarity=combined_similarity, risk_level=risk_level, created_at=_now(),
        )
        s.add(row)
        s.flush()
        return int(row.id)


def create_plagiarism_records(records: List[Dict[str, Any]]) -> int:
    """批量落库查重记录：单事务写入，返回写入条数。

    逐条调用 :func:`create_plagiarism_record` 会为每一对学生开启一次独立事务，
    几百对即几百次 SQLite 写锁抢占，任务运行期间会把其他请求的读操作拖到超时。
    比对结果一次性攒齐后走本函数，把写锁占用压缩成一次。
    """
    if not records:
        return 0
    now = _now()
    with session_scope() as s:
        s.add_all([PlagiarismRecord(created_at=now, **item) for item in records])
        return len(records)


def get_plagiarism_records(task_id: str) -> List[Dict[str, Any]]:
    with session_scope() as s:
        rows = s.execute(
            select(PlagiarismRecord).where(PlagiarismRecord.task_id == task_id)
            .order_by(PlagiarismRecord.combined_similarity.desc())
        ).scalars().all()
        return [r.to_dict() for r in rows]


def get_plagiarism_record(record_id: int) -> Optional[Dict[str, Any]]:
    """按记录 ID 获取单条查重记录（详情页用）。"""
    with session_scope() as s:
        row = s.get(PlagiarismRecord, record_id)
        return row.to_dict() if row else None


def update_plagiarism_record(record_id: int, **kwargs) -> None:
    with session_scope() as s:
        row = s.get(PlagiarismRecord, record_id)
        if not row:
            return
        for key, value in kwargs.items():
            if hasattr(row, key):
                setattr(row, key, value)


def list_all_records(page: int, page_size: int,
                     term_id: Optional[str] = None) -> Dict[str, Any]:
    """全部查重记录分页（按综合相似度降序），用于不带 task_id 的记录列表。

    记录本身不带学期，按所属任务的 ``term_id`` 过滤。
    """
    with session_scope() as s:
        stmt = select(PlagiarismRecord)
        if term_id:
            stmt = stmt.where(
                PlagiarismRecord.task_id.in_(
                    select(PlagiarismTask.task_id).where(PlagiarismTask.term_id == term_id)
                )
            )
        rows = s.execute(
            stmt.order_by(PlagiarismRecord.combined_similarity.desc())
        ).scalars().all()
        total = len(rows)
        start = (page - 1) * page_size
        paged = rows[start:start + page_size]
        return {"total": total, "items": [r.to_dict() for r in paged]}


def get_plagiarism_report(task_id: str) -> Optional[Dict[str, Any]]:
    """查重报告 = 任务信息 + 其全部记录（``pairs``，按综合相似度降序）。"""
    with session_scope() as s:
        task = s.execute(
            select(PlagiarismTask).where(PlagiarismTask.task_id == task_id)
        ).scalar_one_or_none()
        if not task:
            return None
        records = s.execute(
            select(PlagiarismRecord).where(PlagiarismRecord.task_id == task_id)
            .order_by(PlagiarismRecord.combined_similarity.desc())
        ).scalars().all()
        report = task.to_dict()
        report["pairs"] = [r.to_dict() for r in records]
        return report


# ============================= 查重配置 =============================
def get_plagiarism_config(key: str) -> Optional[str]:
    with session_scope() as s:
        row = s.execute(
            select(PlagiarismConfig).where(PlagiarismConfig.key == key)
        ).scalar_one_or_none()
        return row.value if row else None


def set_plagiarism_config(key: str, value: str, description: str = "") -> None:
    with session_scope() as s:
        now = _now()
        row = s.execute(
            select(PlagiarismConfig).where(PlagiarismConfig.key == key)
        ).scalar_one_or_none()
        if row:
            row.value = value
            row.description = description
            row.updated_at = now
        else:
            s.add(PlagiarismConfig(key=key, value=value, description=description,
                                   created_at=now, updated_at=now))


def get_all_plagiarism_config() -> List[Dict[str, Any]]:
    with session_scope() as s:
        rows = s.execute(select(PlagiarismConfig)).scalars().all()
        return [r.to_dict() for r in rows]


# ============================= 报告查重模板 =============================
def create_template(template_id: str, template_name: str, file_path: str) -> Dict[str, Any]:
    with session_scope() as s:
        row = PlagiarismTemplate(template_id=template_id, template_name=template_name,
                                 file_path=file_path, created_at=_now())
        s.add(row)
        s.flush()
        return row.to_dict()


def list_templates() -> List[Dict[str, Any]]:
    with session_scope() as s:
        rows = s.execute(
            select(PlagiarismTemplate).order_by(PlagiarismTemplate.created_at.desc())
        ).scalars().all()
        return [r.to_dict() for r in rows]


def get_template(template_id: str) -> Optional[Dict[str, Any]]:
    with session_scope() as s:
        row = s.execute(
            select(PlagiarismTemplate).where(PlagiarismTemplate.template_id == template_id)
        ).scalar_one_or_none()
        return row.to_dict() if row else None


def delete_template(template_id: str) -> bool:
    with session_scope() as s:
        deleted = s.query(PlagiarismTemplate).filter(
            PlagiarismTemplate.template_id == template_id
        ).delete(synchronize_session=False)
        return deleted > 0
