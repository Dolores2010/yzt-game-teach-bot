"""用户 ORM 模型。

承载学生 / 教师 / 课程组长三类账号，密码以 bcrypt 哈希存储。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    """用户（学生 / 教师 / 课程组长，权限继承 student ⊂ teacher ⊂ leader）。"""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    realName: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # student / teacher / leader
    passwordHash: Mapped[str] = mapped_column(String(255), nullable=False)
    classId: Mapped[str | None] = mapped_column(String(64), nullable=True)
    className: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")  # active / inactive
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    def to_dict(self) -> dict:
        """对外公开的用户信息（去除密码哈希）。"""
        return {
            "id": self.id,
            "username": self.username,
            "realName": self.realName,
            "role": self.role,
            "classId": self.classId,
            "className": self.className,
        }
