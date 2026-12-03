"""巡检的「感知」层：在短会话内加载学期学情快照。

检测逻辑在 :mod:`app.services.patrol_detect`，只吃这里产出的普通 dict，
不碰数据库，可离线测试。两层刻意不混在一起：

1. :func:`load_snapshot` 在**一个短会话**里把班级、名册、关卡、尝试事件、
   进度、代码提交一次性读成普通 dict，随后关闭会话；
2. ``patrol_detect.detect`` 在会话关闭后跑纯函数检测。

快照里全部转成普通 dict——ORM 实例一旦离开会话就会过期，而检测发生在
会话关闭之后。所有时间统一为 **naive UTC**（``utcnow()``）：SQLite 的
DateTime 不保存时区，库里存的就是 UTC 字符串，混用本地时间会让 7 天窗口偏移。
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models.course import ClassInfo
from app.db.models.grading import CodeSubmission
from app.db.models.level import Level, LevelAttempt, LevelProgress
from app.db.models.term import TermEnrollment
from app.db.models.user import User


def utcnow() -> datetime:
    """当前 UTC 时间（naive），与 SQLite 中存储的格式一致。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _naive(value: datetime | None) -> datetime | None:
    """把可能带时区的时间归一到 naive UTC。"""
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def load_snapshot(db: Session, term_id: str, class_ids: set[str] | None,
                  now: datetime | None = None) -> dict[str, Any]:
    """加载巡检所需的学期快照（只读，不持有会话）。"""
    now = now or utcnow()
    lookback = settings.PATROL_LOOKBACK_DAYS
    window_start = now - timedelta(days=lookback)
    prev_start = now - timedelta(days=lookback * 2)

    class_stmt = select(ClassInfo).where(ClassInfo.termId == term_id)
    if class_ids is not None:
        if not class_ids:
            return _empty_snapshot(term_id, now, window_start, prev_start)
        class_stmt = class_stmt.where(ClassInfo.classId.in_(class_ids))
    classes = db.execute(class_stmt.order_by(ClassInfo.classId)).scalars().all()
    class_names = {c.classId: c.className for c in classes}

    enroll_rows = db.execute(
        select(TermEnrollment, User).join(User, User.id == TermEnrollment.user_id).where(
            TermEnrollment.term_id == term_id,
            TermEnrollment.status == "active",
            User.role == "student",
        )
    ).all()
    students: dict[str, list[str]] = defaultdict(list)
    class_of: dict[str, str] = {}
    for enrollment, user in enroll_rows:
        cid = enrollment.class_id or ""
        if cid not in class_names:
            continue
        students[cid].append(user.id)
        class_of[user.id] = cid
    student_ids = set(class_of)

    levels = [
        {"id": lv.id, "title": lv.title, "label": lv.label, "order": lv.order,
         "score": lv.score, "question": dict(lv.question or {})}
        for lv in db.execute(select(Level).where(
            Level.termId == term_id, Level.type == "basic", Level.enabled.is_(True),
        ).order_by(Level.order, Level.id)).scalars().all()
    ]

    raw_attempts = db.execute(select(LevelAttempt).where(
        LevelAttempt.termId == term_id,
        LevelAttempt.createdAt >= prev_start,
    )).scalars().all()
    source = "attempts"
    attempts = [
        {"userId": a.userId, "levelId": a.levelId, "questionType": a.questionType,
         "correct": a.correct, "answer": a.answer, "createdAt": _naive(a.createdAt)}
        for a in raw_attempts if a.userId in student_ids
    ]
    if not attempts:
        # 存量库没有事件表数据（或本班尚无事件）：退回「完成时间」作为事件，
        # 如实标注来源，前端据此提示「历史数据按完成时间估算」。
        source = "legacy"
        for p in db.execute(select(LevelProgress).where(
            LevelProgress.termId == term_id,
            LevelProgress.status == "completed",
            LevelProgress.completedAt >= prev_start,
        )).scalars().all():
            if p.userId in student_ids and p.completedAt:
                attempts.append({
                    "userId": p.userId, "levelId": p.levelId, "questionType": "",
                    "correct": True, "answer": None, "createdAt": _naive(p.completedAt),
                })

    progress = {
        (p.userId, p.levelId): {
            "status": p.status, "score": p.score, "maxScore": p.maxScore,
            "completedAt": _naive(p.completedAt),
        }
        for p in db.execute(select(LevelProgress).where(
            LevelProgress.termId == term_id,
        )).scalars().all()
    }
    submissions = [
        {"studentId": s.studentId, "levelId": s.levelId, "maxScore": s.maxScore,
         "score": s.score, "status": s.status, "aiComment": s.aiComment,
         "comment": s.comment, "submittedAt": _naive(s.submittedAt)}
        for s in db.execute(select(CodeSubmission).where(
            CodeSubmission.termId == term_id,
            CodeSubmission.submittedAt >= window_start,
        )).scalars().all() if s.studentId in student_ids
    ]

    return {
        "termId": term_id, "now": now, "windowStart": window_start,
        "prevStart": prev_start, "source": source,
        "classNames": class_names, "classOf": class_of,
        "students": dict(students), "levels": levels,
        "attempts": attempts, "progress": progress, "submissions": submissions,
    }


def _empty_snapshot(term_id: str, now: datetime, window_start: datetime,
                    prev_start: datetime) -> dict[str, Any]:
    return {
        "termId": term_id, "now": now, "windowStart": window_start,
        "prevStart": prev_start, "source": "attempts", "classNames": {},
        "classOf": {}, "students": {}, "levels": [], "attempts": [],
        "progress": {}, "submissions": [],
    }
