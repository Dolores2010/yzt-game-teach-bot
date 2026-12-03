"""每日巡检智能体 ORM 模型。

一次巡检（``PatrolRun``）包含：

- ``PatrolFinding``：扫描出的学情异常；
- ``PatrolAction``：智能体规划并执行的动作（含被拒绝/冷却跳过的记录）；
- ``PatrolNotice``：动作产生的站内通知（教师预警 / 学生资料推送）。

四张表共同构成「决策日志」——评委看到的不是一句结论，而是
「它扫了什么 → 发现了什么 → 为什么这么规划 → 执行结果如何」的完整链路。
所有表按学期隔离；``patrol_runs.slot`` 与 ``termId`` 联合唯一，
保证同一学期每天最多一次定时运行（手动运行 slot 为 NULL，不受限制）。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime, Index, Integer, String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

logger = logging.getLogger("yzt")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _json_obj(value: Any) -> Any:
    """把 JSON 文本解析为对象；损坏时降级为 None，绝不因日志字段让接口失败。"""
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return None


class PatrolRun(Base):
    """一次巡检运行。"""

    __tablename__ = "patrol_runs"
    __table_args__ = (
        UniqueConstraint("termId", "slot", name="uq_patrol_run_slot"),
        Index("ix_patrol_run_term_created", "termId", "createdAt"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    termId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    #: scheduled（定时自主触发）/ manual（教师手动触发）
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    #: 本次扫描的班级范围；NULL 表示全学期（组长 / 定时任务）
    scopeClassIds: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    triggeredBy: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 定时运行占位（本地日期 YYYY-MM-DD）；手动运行为 NULL
    slot: Mapped[str | None] = mapped_column(String(16), nullable=True)
    #: running / completed / failed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    #: llm / rule / none
    planner: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: 决策轨迹（JSON 文本）：每一步的观察、明细与耗时
    trace: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    startedAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    finishedAt: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    def trace_steps(self) -> list[dict[str, Any]]:
        """反序列化决策轨迹；兼容 ``{"steps": [...]}`` 与裸数组两种历史格式。"""
        data = _json_obj(self.trace)
        if isinstance(data, dict):
            steps = data.get("steps")
            return steps if isinstance(steps, list) else []
        return data if isinstance(data, list) else []

    def to_dict(self, *, include_trace: bool = False) -> dict:
        data = {
            "id": self.id,
            "termId": self.termId,
            "trigger": self.trigger,
            "scopeClassIds": self.scopeClassIds,
            "triggeredBy": self.triggeredBy,
            "slot": self.slot,
            "status": self.status,
            "planner": self.planner,
            "summary": self.summary,
            "stats": self.stats or {},
            "error": self.error,
            "startedAt": _iso(self.startedAt),
            "finishedAt": _iso(self.finishedAt),
            "createdAt": _iso(self.createdAt),
        }
        if include_trace:
            data["trace"] = self.trace_steps()
        return data


class PatrolFinding(Base):
    """一处学情异常。"""

    __tablename__ = "patrol_findings"
    __table_args__ = (
        UniqueConstraint("runId", "fingerprint", name="uq_patrol_finding_run"),
        Index("ix_patrol_finding_run_class", "runId", "classId"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    runId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    termId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    classId: Mapped[str | None] = mapped_column(String(64), nullable=True)
    className: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    levelId: Mapped[str | None] = mapped_column(String(64), nullable=True)
    levelTitle: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    #: submit_rate_drop / low_submit_rate / attempt_spike / low_score_rate / risk_students
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    #: danger / warning
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="warning")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: 聚合指标（含供本地推送用的 studentIds）；规划视图会剥离隐私字段
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: 跨运行稳定的异常指纹：sha1(term|class|level|kind)
    fingerprint: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "runId": self.runId,
            "termId": self.termId,
            "classId": self.classId,
            "className": self.className,
            "levelId": self.levelId,
            "levelTitle": self.levelTitle,
            "kind": self.kind,
            "severity": self.severity,
            "title": self.title,
            "detail": self.detail,
            "metrics": self.metrics or {},
            "fingerprint": self.fingerprint,
            "createdAt": _iso(self.createdAt),
        }


class PatrolAction(Base):
    """巡检规划出的一项动作及其执行结果。"""

    __tablename__ = "patrol_actions"
    __table_args__ = (
        UniqueConstraint("runId", "findingId", "actionType", name="uq_patrol_action_once"),
        Index("ix_patrol_action_run_status", "runId", "status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    runId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    findingId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    termId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    #: alert_teacher / ingest_knowledge / push_material / observe
    actionType: Mapped[str] = mapped_column(String(32), nullable=False)
    #: executed / skipped / rejected / failed
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="executed")
    #: 规划理由（LLM 或规则给出）；跳过时追加冷却说明
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    params: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    #: 对应异常指纹，用于跨运行冷却查询
    fingerprint: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    executedAt: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "runId": self.runId,
            "findingId": self.findingId,
            "termId": self.termId,
            "actionType": self.actionType,
            "status": self.status,
            "rationale": self.rationale,
            "params": self.params or {},
            "result": self.result or {},
            "fingerprint": self.fingerprint,
            "createdAt": _iso(self.createdAt),
            "executedAt": _iso(self.executedAt),
        }


class PatrolNotice(Base):
    """巡检动作产生的站内通知（教师预警 / 学生资料推送）。

    **不设唯一约束**：同一异常在冷却期后再次发生，应当能再次提醒；
    去重由写入前的「近 N 小时是否已发过」查询完成。
    """

    __tablename__ = "patrol_notices"
    __table_args__ = (
        Index("ix_patrol_notice_recipient", "recipientId", "createdAt"),
        Index("ix_patrol_notice_dedupe", "recipientId", "fingerprint", "createdAt"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    runId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    termId: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    recipientId: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recipientRole: Mapped[str] = mapped_column(String(16), nullable=False, default="teacher")
    #: alert（教师预警）/ material（学生资料推送）
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: 前端跳转与展示用：runId / levelId / actionType / sources
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(40), nullable=False)
    readAt: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    createdAt: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "runId": self.runId,
            "termId": self.termId,
            "recipientRole": self.recipientRole,
            "category": self.category,
            "title": self.title,
            "content": self.content,
            "payload": self.payload or {},
            "read": self.readAt is not None,
            "readAt": _iso(self.readAt),
            "createdAt": _iso(self.createdAt),
        }
