"""查重任务 / 记录 / 配置 / 报告模板 ORM 模型。

对应本地完整查重实现（Dolos 代码查重 + 嵌入报告查重 + 模板去重 + 双维度阈值），
取代早期的占位 ``PlagiarismTask/PlagiarismPair``。以「学生对 + 任务」为记录维度，
仅重复率达阈值才入库。时间戳沿用 ISO 字符串（TEXT），由 store 层显式写入。
"""
from __future__ import annotations

from sqlalchemy import Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlagiarismTask(Base):
    """一次查重任务（针对某作业/关卡的一批作业彼此比对）。"""

    __tablename__ = "plagiarism_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    assignment_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="processing")  # processing/completed/failed
    total_pairs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    high_risk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    medium_risk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    low_risk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.7)
    code_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.4)
    report_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.6)
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_msg: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    completed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 从「已上传文件范围创建任务」相关来源信息
    assignment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # upload/files/folder
    source_file_ids: Mapped[str | None] = mapped_column(String(4000), nullable=True)  # JSON 字符串
    template_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 双维度独立判定阈值
    code_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    report_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    # 所属学期
    term_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "assignment_id": self.assignment_id,
            "assignment_name": self.assignment_name,
            "status": self.status,
            "total_pairs": self.total_pairs,
            "high_risk_count": self.high_risk_count,
            "medium_risk_count": self.medium_risk_count,
            "low_risk_count": self.low_risk_count,
            "threshold": self.threshold,
            "code_threshold": self.code_threshold,
            "report_threshold": self.report_threshold,
            "code_weight": self.code_weight,
            "report_weight": self.report_weight,
            "file_path": self.file_path,
            "error_msg": self.error_msg,
            "source_type": self.source_type,
            "source_file_ids": self.source_file_ids,
            "template_id": self.template_id,
            "term_id": self.term_id,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }


class PlagiarismRecord(Base):
    """查重记录（一对学生在某任务下的重复情况，达阈值才入库）。"""

    __tablename__ = "plagiarism_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    student1_id: Mapped[str] = mapped_column(String(64), nullable=False)
    student1_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    student2_id: Mapped[str] = mapped_column(String(64), nullable=False)
    student2_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    code_similarity: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    report_similarity: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    combined_similarity: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="low")  # high/medium/low
    flagged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reviewed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_result: Mapped[str | None] = mapped_column(String(16), nullable=True)  # confirmed/rejected
    review_note: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "student1_id": self.student1_id,
            "student1_name": self.student1_name,
            "student2_id": self.student2_id,
            "student2_name": self.student2_name,
            "code_similarity": self.code_similarity,
            "report_similarity": self.report_similarity,
            "combined_similarity": self.combined_similarity,
            "risk_level": self.risk_level,
            "flagged": self.flagged,
            "reviewed": self.reviewed,
            "review_result": self.review_result,
            "review_note": self.review_note,
            "created_at": self.created_at,
        }


class PlagiarismConfig(Base):
    """查重配置项（键值对，如各类阈值/权重的持久化覆盖）。"""

    __tablename__ = "plagiarism_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "key": self.key,
            "value": self.value,
            "description": self.description,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class PlagiarismTemplate(Base):
    """报告查重模板（去除模板公共文字，降低相似度虚高）。"""

    __tablename__ = "plagiarism_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    template_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    template_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "template_id": self.template_id,
            "template_name": self.template_name,
            "file_path": self.file_path,
            "created_at": self.created_at,
        }
