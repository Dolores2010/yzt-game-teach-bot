"""学期数据访问层：学期 CRUD、当前学期切换、学期选课名册。

与 :mod:`app.db.material_store` 等保持一致的写法——每个函数自行开启
``session_scope()`` 事务，并在事务内完成 ``to_dict()``，不向外返回游离 ORM 实例。
仅 :func:`resolve_term_id` 等供依赖注入复用的查询接受外部 Session。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models.term import Term, TermEnrollment
from app.db.session import session_scope

# Legacy migration target for databases created before term support.
# New databases receive their first term only through scripts.bootstrap.
DEFAULT_TERM_ID: str = "2025-2026-2"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ============================ 学期 ============================
def list_terms() -> list[dict]:
    """全部学期，按学年倒序（新学年在前）。"""
    with session_scope() as session:
        rows = session.execute(
            select(Term).order_by(Term.academic_year.desc(), Term.semester.desc())
        ).scalars().all()
        return [t.to_dict() for t in rows]


def get_term(term_id: str) -> dict | None:
    """按 ID 获取学期，不存在返回 None。"""
    with session_scope() as session:
        term = session.get(Term, term_id)
        return term.to_dict() if term else None


def get_current_term() -> dict | None:
    """获取系统当前学期；无标记时回落到最早的学期。"""
    with session_scope() as session:
        term = session.execute(
            select(Term).where(Term.is_current == 1)
        ).scalars().first()
        if term is None:
            term = session.execute(
                select(Term).order_by(Term.academic_year, Term.semester)
            ).scalars().first()
        return term.to_dict() if term else None


def set_current_term(term_id: str) -> dict | None:
    """切换系统当前学期：旧学期置 archived，新学期置 active。"""
    with session_scope() as session:
        term = session.get(Term, term_id)
        if term is None:
            return None
        session.execute(update(Term).values(is_current=0, status="archived"))
        term.is_current = 1
        term.status = "active"
        session.flush()
        return term.to_dict()


def create_term(academic_year: str, semester: int = 2, name: str = "") -> dict | None:
    """新建学期；ID 已存在时返回 None（由路由转 4009 重名）。"""
    term_id = f"{academic_year}-{semester}"
    with session_scope() as session:
        if session.get(Term, term_id):
            return None
        term = Term(
            term_id=term_id,
            academic_year=academic_year,
            semester=semester,
            name=name or f"{academic_year}学年 第{'一' if semester == 1 else '二'}学期",
            is_current=0,
            status="archived",
            created_at=_now(),
        )
        session.add(term)
        session.flush()
        return term.to_dict()


# ============================ 依赖注入辅助（复用外部 Session）============================
def resolve_term_id(session: Session, term_id: str | None) -> str | None:
    """校验并归一化学期 ID：为空时返回当前学期 ID，无效时返回 None。"""
    if term_id:
        return term_id if session.get(Term, term_id) else None
    term = session.execute(select(Term).where(Term.is_current == 1)).scalars().first()
    if term is None:
        term = session.execute(
            select(Term).order_by(Term.academic_year, Term.semester)
        ).scalars().first()
    return term.term_id if term else None


def is_term_writable(session: Session, term_id: str) -> bool:
    """学期是否可写：仅当前学期允许写操作，历史学期只读。"""
    term = session.get(Term, term_id)
    return bool(term and term.is_current)


# ============================ 学期选课 ============================
def enroll_user(user_id: str, term_id: str, class_id: str | None,
                class_name: str | None) -> dict:
    """写入/更新某学生在某学期的班级归属（幂等）。"""
    with session_scope() as session:
        row = session.execute(
            select(TermEnrollment).where(
                TermEnrollment.user_id == user_id, TermEnrollment.term_id == term_id
            )
        ).scalars().first()
        if row is None:
            row = TermEnrollment(
                user_id=user_id,
                term_id=term_id,
                class_id=class_id,
                class_name=class_name,
                status="active",
                created_at=_now(),
            )
            session.add(row)
        else:
            row.class_id = class_id
            row.class_name = class_name
            row.status = "active"
        session.flush()
        return row.to_dict()


def remove_enrollment(user_id: str, term_id: str) -> bool:
    """移除某学生在某学期的选课记录，返回是否删除成功。"""
    with session_scope() as session:
        row = session.execute(
            select(TermEnrollment).where(
                TermEnrollment.user_id == user_id, TermEnrollment.term_id == term_id
            )
        ).scalars().first()
        if row is None:
            return False
        session.delete(row)
        return True


def list_enrolled_user_ids(session: Session, term_id: str,
                           class_id: str | None = None) -> list[str]:
    """某学期（可按班级过滤）的学生 ID 列表。复用外部 Session 便于与其他查询联查。"""
    stmt = select(TermEnrollment.user_id).where(
        TermEnrollment.term_id == term_id, TermEnrollment.status == "active"
    )
    if class_id:
        stmt = stmt.where(TermEnrollment.class_id == class_id)
    return list(session.execute(stmt).scalars().all())


def list_user_terms(session: Session, user_id: str) -> list[str]:
    """某学生有选课记录的全部学期 ID（学生端学期切换的可选范围）。"""
    return list(
        session.execute(
            select(TermEnrollment.term_id).where(TermEnrollment.user_id == user_id)
        ).scalars().all()
    )


def get_enrollment(session: Session, user_id: str, term_id: str) -> TermEnrollment | None:
    """某学生在某学期的选课记录（供路由内取班级信息）。"""
    return session.execute(
        select(TermEnrollment).where(
            TermEnrollment.user_id == user_id, TermEnrollment.term_id == term_id
        )
    ).scalars().first()
