"""作业文件 / 作业文件夹 ORM 模型（查重任务的作业来源管理）。

教师把学生作业压缩包上传到「作业文件」中，可按文件夹组织，再从选定范围创建
查重任务。区别于课程资料（:mod:`app.db.models.material`）与云盘
（:mod:`app.db.models.course_file`）。时间戳沿用 ISO 字符串（TEXT）。
"""
from __future__ import annotations

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AssignmentFile(Base):
    """学生作业文件（一个 zip = 一名学生一份作业）。"""

    __tablename__ = "assignment_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assignment_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    assignment_name: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False, default="teacher")
    uploaded_at: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending/processed/failed
    folder_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    term_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "file_id": self.file_id,
            "file_name": self.file_name,
            "file_path": self.file_path,
            "file_size": self.file_size,
            "assignment_id": self.assignment_id,
            "assignment_name": self.assignment_name,
            "uploaded_by": self.uploaded_by,
            "uploaded_at": self.uploaded_at,
            "status": self.status,
            "folder_id": self.folder_id,
            "term_id": self.term_id,
        }


class AssignmentFolder(Base):
    """作业文件夹（按作业组织，无限嵌套，parent_id 为空表示根目录）。"""

    __tablename__ = "assignment_folders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    folder_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    folder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    assignment_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    term_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "folder_id": self.folder_id,
            "folder_name": self.folder_name,
            "parent_id": self.parent_id,
            "assignment_id": self.assignment_id,
            "term_id": self.term_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
