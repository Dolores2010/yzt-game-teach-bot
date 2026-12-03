"""关卡与闯关进度 ORM 模型。

基础关卡与隐藏挑战统一存于 ``levels`` 表，以 ``type`` 区分（basic / challenge）。
关卡题目、选项、提示等结构化字段以 JSON 存储（与前端 types/level.d.ts 对齐）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func,
)
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Level(Base):
    """关卡（基础关卡 + 隐藏挑战统一表）。"""

    __tablename__ = "levels"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)  # basic / challenge
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="locked")  # locked/active/completed
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)  # easy/medium/hard/extreme
    score: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    hints: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    question: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    unlocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # 挑战是否解锁
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)  # 组长可禁用
    # 所属学期；关卡配置可从旧学年继承（复制为新 ID）
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self, *, include_answer: bool = False) -> dict:
        question = dict(self.question or {})
        if not include_answer:
            question.pop("correctAnswer", None)
        data = {
            "id": self.id,
            "title": self.title,
            "label": self.label,
            "category": self.category,
            "type": self.type,
            "order": self.order,
            "status": self.status,
            "difficulty": self.difficulty,
            "score": self.score,
            "hints": self.hints or [],
            "question": question,
            "enabled": self.enabled,
            "termId": self.termId,
        }
        # 挑战额外带 unlocked 字段
        if self.type == "challenge":
            data["unlocked"] = self.unlocked
        return data


class LevelAttempt(Base):
    """闯关尝试事件（append-only）。

    ``level_progress`` 只保留累计状态：尝试次数是计数器、``completedAt`` 会被
    每次答对覆盖，选择/判断题的错误选项也没有落库。巡检智能体要回答「近 7 天
    提交率」和「这一关的高频错误是什么」，必须有逐次事件，故单独建表。

    本表只服务统计与巡检，**不参与评分、解锁与进度判定**；写入失败也不应
    影响提交主链路（由路由侧 try/except 兜底）。
    """

    __tablename__ = "level_attempts"
    __table_args__ = (
        Index("ix_attempt_term_created", "termId", "createdAt"),
        Index("ix_attempt_level_created", "levelId", "createdAt"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    userId: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    levelId: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    termId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    #: choice / true-false / code
    questionType: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    #: 选择/判断题的对错；代码题由批阅智能体异步判分，此处为 NULL
    correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    #: 选择/判断题的学生选项；代码题不重复存代码（见 code_submissions）
    answer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)

    def to_dict(self) -> dict:
        return {
            "userId": self.userId,
            "levelId": self.levelId,
            "termId": self.termId,
            "questionType": self.questionType,
            "correct": self.correct,
            "answer": self.answer,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
        }


class LevelProgress(Base):
    """学生在某关卡的闯关进度。联合唯一 (userId, levelId, termId)。

    学期维度保证同一学生跨学年重修时进度互不覆盖。
    """

    __tablename__ = "level_progress"
    __table_args__ = (
        UniqueConstraint("userId", "levelId", "termId", name="uq_user_level_term"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    userId: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    levelId: Mapped[str] = mapped_column(String(64), ForeignKey("levels.id"), nullable=False, index=True)
    termId: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="locked")  # locked/active/completed
    score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    maxScore: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completedAt: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "levelId": self.levelId,
            "termId": self.termId,
            "status": self.status,
            "score": self.score,
            "maxScore": self.maxScore,
            "attempts": self.attempts,
            "completedAt": self.completedAt.isoformat() if self.completedAt else None,
        }
