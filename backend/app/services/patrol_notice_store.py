"""巡检通知读写：教师预警与学生资料推送。

按 ``(recipientId, fingerprint, createdAt)`` 查询做冷却去重，而不是加唯一约束——
唯一约束会让同一异常永久静默，冷却窗口过后本应允许再次提醒。
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.db.models.patrol import PatrolNotice
from app.db.session import session_scope
from app.services.patrol_store import new_id, utcnow


def notice_exists(recipient_id: str, fingerprint: str, hours: int) -> bool:
    """冷却期内是否已给同一收件人发过同一异常的通知。"""
    since = utcnow() - timedelta(hours=hours)
    with session_scope() as db:
        return db.execute(select(PatrolNotice.id).where(
            PatrolNotice.recipientId == recipient_id,
            PatrolNotice.fingerprint == fingerprint,
            PatrolNotice.createdAt >= since,
        ).limit(1)).first() is not None


def add_notice(run_id: str, term_id: str, recipient_id: str, recipient_role: str,
               category: str, title: str, content: str, payload: dict,
               fingerprint: str) -> str | None:
    """写入一条站内通知；冷却期内重复则跳过并返回 None。"""
    if notice_exists(recipient_id, fingerprint, settings.PATROL_ACTION_COOLDOWN_HOURS):
        return None
    notice_id = new_id("pn")
    with session_scope() as db:
        db.add(PatrolNotice(
            id=notice_id, runId=run_id, termId=term_id,
            recipientId=recipient_id, recipientRole=recipient_role,
            category=category, title=title, content=content,
            payload=payload or {}, fingerprint=fingerprint,
        ))
        db.flush()
    return notice_id


def list_notices(recipient_id: str, term_id: str, unread_only: bool, page: int,
                 page_size: int) -> dict:
    """当前用户在某学期的通知分页 + 未读数（仅本人）。"""
    with session_scope() as db:
        base = (PatrolNotice.recipientId == recipient_id,
                PatrolNotice.termId == term_id)
        stmt = select(PatrolNotice).where(*base)
        if unread_only:
            stmt = stmt.where(PatrolNotice.readAt.is_(None))
        rows = list(db.execute(stmt.order_by(
            PatrolNotice.createdAt.desc(),
        )).scalars().all())
        unread = db.execute(select(PatrolNotice.id).where(
            *base, PatrolNotice.readAt.is_(None),
        )).all()
        total = len(rows)
        start = max(0, (page - 1) * page_size)
        return {
            "list": [n.to_dict() for n in rows[start:start + page_size]],
            "total": total, "page": page, "pageSize": page_size,
            "unreadCount": len(unread),
        }


def mark_notice_read(recipient_id: str, notice_id: str) -> bool:
    """标记本人通知已读；非本人或不存在返回 False。"""
    with session_scope() as db:
        row = db.get(PatrolNotice, notice_id)
        if row is None or row.recipientId != recipient_id:
            return False
        if row.readAt is None:
            row.readAt = utcnow()
        return True
