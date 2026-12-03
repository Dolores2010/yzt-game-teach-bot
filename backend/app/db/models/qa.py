"""问答记录与求助广场 ORM 模型。

替换原 session.py 中的裸 SQL 表结构，字段对齐前端契约。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import String, Integer, DateTime, ForeignKey, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class QaRecord(Base):
    """课堂小助手问答记录。"""

    __tablename__ = "qa_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    userId: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    question: Mapped[str] = mapped_column(String(2000), nullable=False)
    answer: Mapped[str] = mapped_column(String(8000), nullable=False, default="")
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    # auto_answered 自动回答 / forwarded 流转教师 / resolved 教师已解答
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="auto_answered")
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "userId": self.userId,
            "question": self.question,
            "answer": self.answer,
            "sources": self.sources or [],
            "status": self.status,
            "forwarded": self.status == "forwarded",
            "termId": self.termId,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
        }


class PlazaQuestion(Base):
    """求助广场问题。"""

    __tablename__ = "plaza_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    userId: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(String(4000), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")  # open / resolved
    acceptedAnswerId: Mapped[int | None] = mapped_column(Integer, nullable=True)
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)

    def to_dict(self, answer_count: int | None = None) -> dict:
        data = {
            "id": self.id,
            "userId": self.userId,
            "title": self.title,
            "content": self.content,
            "status": self.status,
            "acceptedAnswerId": self.acceptedAnswerId,
            "termId": self.termId,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
        }
        if answer_count is not None:
            data["answer_count"] = answer_count
        return data


class PlazaAnswer(Base):
    """求助广场回答。"""

    __tablename__ = "plaza_answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    questionId: Mapped[int] = mapped_column(Integer, ForeignKey("plaza_questions.id"), nullable=False, index=True)
    userId: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False)
    content: Mapped[str] = mapped_column(String(4000), nullable=False)
    isAccepted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0/1
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "questionId": self.questionId,
            "userId": self.userId,
            "content": self.content,
            "isAccepted": self.isAccepted,
            "createdAt": self.createdAt.isoformat() if self.createdAt else None,
        }
