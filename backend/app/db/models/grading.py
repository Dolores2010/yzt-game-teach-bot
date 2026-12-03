"""代码题提交记录 ORM 模型。

学生在代码题（type=code）闯关提交时，额外生成一条待批阅记录，
供教师在批阅模块复查、评分、写评语。

提交后由批阅智能体（:mod:`app.services.grading_agent`）后台评估：高置信度直接
定分（``status=graded``、``gradedBy=ai``），低置信度或命中安全闸则保持 ``pending``
并附上流转理由，交教师裁决。``ai*`` 字段记录智能体的结论与完整决策轨迹，
存量记录这些列为 NULL，表示「未经智能体批阅」。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from sqlalchemy import String, Integer, Float, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

logger = logging.getLogger("yzt")


class CodeSubmission(Base):
    """代码题提交（教师批阅对象）。"""

    __tablename__ = "code_submissions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    studentId: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    studentName: Mapped[str] = mapped_column(String(64), nullable=False)
    levelId: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    levelLabel: Mapped[str] = mapped_column(String(64), nullable=False)
    levelCategory: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    questionTitle: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    maxScore: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending / graded
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    submittedAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    code: Mapped[str] = mapped_column(String(8000), nullable=False, default="")
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    # ------- 批阅智能体 -------
    #: 智能体给分（即使自动定分也保留，便于与教师改后的 score 对照）
    aiScore: Mapped[int | None] = mapped_column("ai_score", Integer, nullable=True)
    #: 智能体自评置信度 0~1
    aiConfidence: Mapped[float | None] = mapped_column("ai_confidence", Float, nullable=True)
    #: auto_graded 自动定分 / needs_review 流转教师 / failed 智能体不可用
    aiAction: Mapped[str | None] = mapped_column("ai_action", String(16), nullable=True)
    #: 智能体给出的评语建议
    aiComment: Mapped[str | None] = mapped_column("ai_comment", Text, nullable=True)
    #: 决策轨迹（JSON 文本）：每一步调了什么工具、观察到什么、最终如何决策
    aiTrace: Mapped[str | None] = mapped_column("ai_trace", Text, nullable=True)
    aiGradedAt: Mapped[datetime | None] = mapped_column("ai_graded_at", DateTime, nullable=True)
    #: 当前分数由谁给出：ai / teacher。教师一经评分即覆盖为 teacher。
    gradedBy: Mapped[str | None] = mapped_column("graded_by", String(16), nullable=True)

    def _trace_obj(self) -> dict | None:
        """反序列化决策轨迹；损坏时降级为 None，绝不因它让接口失败。"""
        if not self.aiTrace:
            return None
        try:
            return json.loads(self.aiTrace)
        except (ValueError, TypeError):
            logger.warning("提交 %s 的决策轨迹无法解析，已忽略", self.id)
            return None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "studentId": self.studentId,
            "studentName": self.studentName,
            "levelId": self.levelId,
            "levelLabel": self.levelLabel,
            "levelCategory": self.levelCategory,
            "questionTitle": self.questionTitle,
            "maxScore": self.maxScore,
            "status": self.status,
            "score": self.score,
            "comment": self.comment,
            "submittedAt": self.submittedAt.isoformat() if self.submittedAt else None,
            "code": self.code,
            "termId": self.termId,
            "aiScore": self.aiScore,
            "aiConfidence": self.aiConfidence,
            "aiAction": self.aiAction,
            "aiComment": self.aiComment,
            "aiTrace": self._trace_obj(),
            "aiGradedAt": self.aiGradedAt.isoformat() if self.aiGradedAt else None,
            "gradedBy": self.gradedBy,
        }
