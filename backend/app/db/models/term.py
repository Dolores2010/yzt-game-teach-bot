"""学期（学年 + 学期）与学期选课 ORM 模型。

本课程每学年仅在**第二学期**授课，因此学期实体形如 ``2025-2026-2``。
系统内所有业务数据（课程资料、作业、查重任务、关卡进度、教师团队等）
均通过 ``term_id`` 绑定到某个学期；非当前学期的数据只读（历史归档）。

学生账号跨学年持续（学号唯一），学年归属由 :class:`TermEnrollment` 表达，
而不是在 ``users`` 表上加学期列——否则同一学生第二年会撞用户名唯一约束。
"""
from __future__ import annotations

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Term(Base):
    """学期：一条记录代表「某学年的某个学期」。

    ``is_current``：1 表示系统当前学期（全局唯一），0 表示历史学期。
    ``status``：active 进行中 / archived 已归档（只读）。
    """

    __tablename__ = "terms"

    term_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    academic_year: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    semester: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    is_current: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "termId": self.term_id,
            "academicYear": self.academic_year,
            "semester": self.semester,
            "name": self.name,
            "isCurrent": bool(self.is_current),
            "status": self.status,
            "createdAt": self.created_at,
        }


class TermEnrollment(Base):
    """学期选课：某学生在某学期所属的班级。

    同一学生可在多个学年出现（升级换班），故联合唯一 ``(user_id, term_id)``。
    教师/组长不写入本表，其学期归属由 ``team_members.term_id`` 表达。
    """

    __tablename__ = "term_enrollments"
    __table_args__ = (UniqueConstraint("user_id", "term_id", name="uq_enrollment_user_term"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    term_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    class_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    class_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "userId": self.user_id,
            "termId": self.term_id,
            "classId": self.class_id,
            "className": self.class_name,
            "status": self.status,
            "createdAt": self.created_at,
        }
