"""课程资料、教师团队、班级 ORM 模型。

注意：实际上传的文件本体存于 data/uploads，向量化数据在 ChromaDB，
此处仅持久化元数据。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Integer, DateTime, UniqueConstraint, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CourseMaterial(Base):
    """课程资料元数据。"""

    __tablename__ = "course_materials"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)  # textbook/slides/assignment/other
    fileName: Mapped[str] = mapped_column(String(255), nullable=False)
    fileSize: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploadedBy: Mapped[str] = mapped_column(String(64), nullable=False)
    uploadedAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "type": self.type,
            "fileName": self.fileName,
            "fileSize": self.fileSize,
            "uploadedBy": self.uploadedBy,
            "uploadedAt": self.uploadedAt.isoformat() if self.uploadedAt else None,
            "description": self.description or "",
            "termId": self.termId,
        }


class TeamMember(Base):
    """教师团队成员（课程组长 + 任课老师）。

    同一教师可在多个学年任教，故主键改为自增 ``id``，
    并以 ``(userId, term_id)`` 联合唯一表达「某学期的团队成员」。
    """

    __tablename__ = "team_members"
    __table_args__ = (UniqueConstraint("userId", "term_id", name="uq_team_member_term"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    userId: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    realName: Mapped[str] = mapped_column(String(64), nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # leader / teacher
    email: Mapped[str | None] = mapped_column(String(128), nullable=True)
    classIds: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    classNames: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    studentCount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "userId": self.userId,
            "realName": self.realName,
            "username": self.username,
            "role": self.role,
            "email": self.email,
            "classIds": self.classIds or [],
            "classNames": self.classNames or [],
            "studentCount": self.studentCount,
            "status": self.status,
            "termId": self.termId,
        }


class ClassInfo(Base):
    """班级。每学期一套班级（新学年沿用或新建，classId 全局唯一）。"""

    __tablename__ = "classes"

    classId: Mapped[str] = mapped_column(String(64), primary_key=True)
    className: Mapped[str] = mapped_column(String(64), nullable=False)
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {"classId": self.classId, "className": self.className, "termId": self.termId}
