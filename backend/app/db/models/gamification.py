"""徽章与解锁记录 ORM 模型。

徽章定义静态 seed；解锁记录关联用户，用于排行榜之外的成就展示。
排行榜不落库，由 level_progress 实时聚合。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Badge(Base):
    """徽章定义。"""

    __tablename__ = "badges"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    icon: Mapped[str] = mapped_column(String(32), nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)  # level/challenge/streak/special

    def to_dict(self, unlocked: bool = False, unlockedAt: str | None = None) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "unlocked": unlocked,
            "unlockedAt": unlockedAt,
            "category": self.category,
        }


class UserBadge(Base):
    """用户已解锁徽章。联合唯一 (userId, badgeId, termId)。

    学期维度使徽章随学年重置——跨学年重修的学生可再次解锁同一徽章。
    """

    __tablename__ = "user_badges"
    __table_args__ = (UniqueConstraint("userId", "badgeId", "term_id", name="uq_user_badge_term"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    userId: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), nullable=False, index=True)
    badgeId: Mapped[str] = mapped_column(String(64), ForeignKey("badges.id"), nullable=False, index=True)
    termId: Mapped[str | None] = mapped_column("term_id", String(32), nullable=True, index=True)
    unlockedAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
