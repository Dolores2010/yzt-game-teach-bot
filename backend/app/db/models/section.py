"""小节（Section）ORM 模型。

小节把基础关卡按学习单元分组，并绑定一个「隐藏挑战位置」。学生完成小节内
全部启用的普通题后，该位置下的隐藏题才解锁（旧的全量解锁语义仍然并集保留，
见 ``app.api.routes.level._challenge_unlocked``）。

设计要点：

* 小节归属用 ``levelIds`` 显式 id 列表，**不依赖 ``Level.order``**。存量数据里
  基础关卡 ``order`` 全为 0，靠它排序得到的是行扫描顺序，不可依赖。
* 本表是新建表，由 ``Base.metadata.create_all`` 直接创建，**不需要迁移脚本**；
  小节完成 / 位置解锁等派生状态一律运行时计算，不落库。
* 隐藏题属哪个位置记录在 ``Level.question["sectionKey"]``（自由 JSON），
  同一 ``sectionKey`` 下可有多道题，各自用 ``level_progress`` 独立记完成状态。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Section(Base):
    """小节：一组有序基础关卡 + 一个隐藏挑战位置。"""

    __tablename__ = "sections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    #: 学期隔离，与 levels.term_id 同一维度
    termId: Mapped[str] = mapped_column("term_id", String(32), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    #: 小节顺序（同一学期内从 1 开始）
    sortOrder: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: 本节包含的基础关卡 id，有序；只认这里的列表，不按 order 推导
    levelIds: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    #: 隐藏位置标识，如 ``s1``；为空表示本节没有隐藏位置
    challengeKey: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    #: 组长可整节停用
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def to_dict(self, **extra: Any) -> dict:
        """输出小节基本信息；附加字段（解锁态等）由路由侧运行时计算后传入。"""
        data = {
            "id": self.id,
            "termId": self.termId,
            "title": self.title,
            "sortOrder": self.sortOrder,
            "levelIds": list(self.levelIds or []),
            "challengeKey": self.challengeKey or "",
            "enabled": self.enabled,
        }
        data.update(extra)
        return data
