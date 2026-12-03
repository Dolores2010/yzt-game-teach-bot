"""云盘式课程资料文件/文件夹 ORM 模型。

文件与文件夹统一存于 course_files 表，以 type 区分（folder / file）；
通过 parentId 形成无限嵌套目录树（根目录 parentId 为 None）。
文件实体平铺存于 data/uploads/{uuid}.{ext}，避免目录路径穿越。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, Integer, Boolean, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CourseFile(Base):
    """课程资料文件 / 文件夹。"""

    __tablename__ = "course_files"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # folder / file
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    # 父文件夹 id，根目录为 None → 无限嵌套
    parentId: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # 扩展名类别（folder 时空），如 pdf / docx / mp4 / xlsx
    fileType: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    fileSize: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # 实体相对路径 uploads/{uuid}.{ext}（文件夹为 None）
    filePath: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 视频标题（其他文件可选）
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 视频介绍（其他文件可选）
    description: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    uploadedBy: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    uploadedAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    # 是否已加入知识库（仅文档型 pdf/docx/pptx 用）
    ingested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 所属学期
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "parentId": self.parentId,
            "fileType": self.fileType,
            "fileSize": self.fileSize,
            "filePath": self.filePath,
            "title": self.title,
            "description": self.description,
            "uploadedBy": self.uploadedBy,
            "uploadedAt": self.uploadedAt.isoformat() if self.uploadedAt else None,
            "ingested": self.ingested,
            "termId": self.termId,
        }
