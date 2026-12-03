"""课程资料文件夹 / 文件 ORM 模型（本地资料管理系统，与 RAG 知识库联动）。

区别于 :mod:`app.db.models.course_file` 的「云盘」体系：本模型对应
``/api/course/materials/*`` 一套接口，文件上传后由 :mod:`app.services.material_rag`
自动解析入知识库，并支持文件夹树、zip 打包下载、重命名/替换重建索引。

时间戳沿用原始 sqlite 语义存为 ISO 字符串（TEXT），由 store 层显式写入，
使 ``to_dict()`` 输出与前端既有契约（snake_case）保持一致。
"""
from __future__ import annotations

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MaterialFolder(Base):
    """课程资料文件夹（无限嵌套，parent_id 为空表示根目录）。"""

    __tablename__ = "material_folders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    folder_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    folder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    term_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "folder_id": self.folder_id,
            "folder_name": self.folder_name,
            "parent_id": self.parent_id,
            "term_id": self.term_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class MaterialFile(Base):
    """课程资料文件（挂在某文件夹下，folder_id 为空表示根目录）。

    ``status``：pending 待入库 / indexed 已入库 / skipped 不可入库类型 / failed 入库失败。
    """

    __tablename__ = "material_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    folder_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    term_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    suffix: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False, default="leader")
    uploaded_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "file_id": self.file_id,
            "file_name": self.file_name,
            "file_path": self.file_path,
            "file_size": self.file_size,
            "folder_id": self.folder_id,
            "term_id": self.term_id,
            "suffix": self.suffix,
            "status": self.status,
            "chunk_count": self.chunk_count,
            "uploaded_by": self.uploaded_by,
            "uploaded_at": self.uploaded_at,
            "updated_at": self.updated_at,
        }
