"""SQLAlchemy 声明式基类。

所有 ORM 模型继承 ``Base``，由 ``session.create_all`` 统一建表。
"""
from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """所有 ORM 模型的声明式基类。"""
