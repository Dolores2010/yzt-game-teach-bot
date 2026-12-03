"""Term-scoped teacher class permissions."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.course import TeamMember
from app.db.models.user import User


def assigned_class_ids(db: Session, user: User, term_id: str) -> set[str] | None:
    """Return None for a leader (all classes), or assigned IDs for a teacher."""
    if user.role == "leader":
        return None
    if user.role != "teacher":
        return set()
    member = db.execute(select(TeamMember).where(
        TeamMember.userId == user.id, TeamMember.termId == term_id,
        TeamMember.status == "active",
    )).scalars().first()
    return set(member.classIds or []) if member else set()


def can_access_class(db: Session, user: User, term_id: str, class_id: str) -> bool:
    allowed = assigned_class_ids(db, user, term_id)
    return allowed is None or class_id in allowed
