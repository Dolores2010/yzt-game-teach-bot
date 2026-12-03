"""Fixed badge catalog.

Definitions are global; awards live in ``user_badges`` per term. Achievement
badges are granted automatically by :mod:`app.services.badge_service` when the
student's learning data satisfies the condition; teachers may still grant or
revoke manually.
"""
from __future__ import annotations

from sqlalchemy import select

from app.db.models.gamification import Badge
from app.db.session import session_scope


BADGE_DEFINITIONS = (
    ("b-1", "初出茅庐", "完成第一个关卡", "star", "level"),
    ("b-2", "连续学习", "连续7天完成关卡", "lightning", "streak"),
    ("b-3", "代码高手", "在一个关卡中获得满分", "trophy", "level"),
    ("b-4", "百折不挠", "同一关卡尝试3次以上", "flag", "level"),
    ("b-5", "挑战者", "完成第一个隐藏挑战", "trophy", "challenge"),
    ("b-6", "极限突破", "完成极限难度挑战", "trophy", "challenge"),
    ("b-7", "勤学好问", "在课堂小助手中提问5次", "star", "special"),
    ("b-8", "坚持不懈", "连续14天完成关卡", "lightning", "streak"),
    ("b-9", "全能学者", "完成所有基础关卡", "star", "level"),
    ("b-10", "挑战大师", "完成所有隐藏挑战", "trophy", "challenge"),
    ("b-11", "速度之星", "在10分钟内完成一个关卡", "lightning", "special"),
    ("b-12", "完美通关", "所有关卡获得90分以上", "star", "special"),
)


def ensure_badges() -> None:
    """Insert missing definitions without changing existing awards or metadata."""
    with session_scope() as session:
        existing = set(session.execute(select(Badge.id)).scalars())
        for badge_id, name, description, icon, category in BADGE_DEFINITIONS:
            if badge_id not in existing:
                session.add(Badge(id=badge_id, name=name, description=description,
                                  icon=icon, category=category))
