"""游戏化激励（徽章 / 排行榜）—— API 路由。

徽章定义存于 badges 表（全局共用，不分学期），解锁记录存于 user_badges 并绑定学期；
排行榜不落库，由 level_progress 按学期实时聚合（基础/挑战双榜）。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.class_access import can_access_class
from app.core.deps import get_current_user, get_db, get_term_id, require_user, term_write_guard
from app.db.models.gamification import Badge, UserBadge
from app.db.models.level import Level, LevelProgress
from app.db.models.user import User
from app.db.models.term import TermEnrollment
from app.db.term_store import is_term_writable
from app.models.schemas import APIResponse
from app.services.badge_service import evaluate_badges

router = APIRouter()


def _managed_student(db: Session, user: User, term_id: str,
                     student_id: str) -> tuple[User | None, APIResponse | None]:
    if user.role not in ("teacher", "leader"):
        return None, APIResponse.fail("仅教师可管理学生徽章", code=4001)
    student = db.get(User, student_id)
    enrollment = db.execute(select(TermEnrollment).where(
        TermEnrollment.user_id == student_id,
        TermEnrollment.term_id == term_id,
        TermEnrollment.status == "active",
    )).scalars().first()
    if not student or student.role != "student" or not enrollment:
        return None, APIResponse.fail("本学期学生不存在", code=4004)
    if not enrollment.class_id or not can_access_class(db, user, term_id,
                                                        enrollment.class_id):
        return None, APIResponse.fail("无权限管理该班级", code=4001)
    return student, None


@router.get("/api/gamification/students/{student_id}/badges", summary="获取学生徽章")
def get_student_badges(student_id: str, user: User = Depends(require_user),
                       db: Session = Depends(get_db), term_id: str = Depends(get_term_id)):
    _, error = _managed_student(db, user, term_id, student_id)
    if error:
        return error
    unlocked = {row.badgeId: row.unlockedAt.isoformat() for row in db.execute(
        select(UserBadge).where(UserBadge.userId == student_id, UserBadge.termId == term_id)
    ).scalars()}
    badges = db.execute(select(Badge).order_by(Badge.id)).scalars().all()
    return APIResponse.ok([badge.to_dict(badge.id in unlocked, unlocked.get(badge.id))
                           for badge in badges])


@router.post("/api/gamification/students/{student_id}/badges/{badge_id}", summary="授予学生徽章")
def grant_student_badge(student_id: str, badge_id: str,
                        user: User = Depends(require_user), db: Session = Depends(get_db),
                        term_id: str = Depends(get_term_id)):
    _, error = _managed_student(db, user, term_id, student_id)
    if error:
        return error
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    if db.get(Badge, badge_id) is None:
        return APIResponse.fail("徽章不存在", code=4004)
    existing = db.execute(select(UserBadge).where(
        UserBadge.userId == student_id, UserBadge.badgeId == badge_id,
        UserBadge.termId == term_id,
    )).scalars().first()
    if existing is None:
        db.add(UserBadge(userId=student_id, badgeId=badge_id, termId=term_id))
    return APIResponse.ok(None, msg="授予成功")


@router.delete("/api/gamification/students/{student_id}/badges/{badge_id}", summary="撤销学生徽章")
def revoke_student_badge(student_id: str, badge_id: str,
                         user: User = Depends(require_user), db: Session = Depends(get_db),
                         term_id: str = Depends(get_term_id)):
    _, error = _managed_student(db, user, term_id, student_id)
    if error:
        return error
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    existing = db.execute(select(UserBadge).where(
        UserBadge.userId == student_id, UserBadge.badgeId == badge_id,
        UserBadge.termId == term_id,
    )).scalars().first()
    if existing:
        db.delete(existing)
    return APIResponse.ok(None, msg="撤销成功")


@router.get("/api/gamification/badges", summary="获取徽章列表")
def get_badges(user: User = Depends(get_current_user), db: Session = Depends(get_db),
               term_id: str = Depends(get_term_id)):
    # 读取时补判一次成就：既覆盖历史数据（改版前完成关卡的学生不必重新提交），
    # 也兜住批阅等异步链路的时序。归档学期只读，不做写入。
    if user and is_term_writable(db, term_id):
        evaluate_badges(db, user.id, term_id)
    badges = db.execute(select(Badge).order_by(Badge.id)).scalars().all()
    # 查当前用户在本学期已解锁的徽章
    unlocked_map: dict[str, str] = {}
    if user:
        rows = db.execute(
            select(UserBadge.badgeId, UserBadge.unlockedAt).where(
                UserBadge.userId == user.id, UserBadge.termId == term_id
            )
        ).all()
        unlocked_map = {r[0]: r[1].isoformat() if r[1] else None for r in rows}
    return APIResponse.ok([b.to_dict(unlocked=b.id in unlocked_map, unlockedAt=unlocked_map.get(b.id))
                           for b in badges])


@router.get("/api/gamification/rankings", summary="获取排行榜（基础/挑战双榜，实时聚合）")
def get_rankings(
    type: str = Query(default="basic", description="榜单类型: basic | challenge"),  # noqa: A002
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    """按用户聚合 level_progress，返回本学期的基础/挑战双榜（按累计得分降序）。"""
    ranking_type = type if type in ("basic", "challenge") else "basic"
    level_type = "basic" if ranking_type == "basic" else "challenge"

    # 按用户聚合该类型关卡的累计得分与完成数
    stmt = (
        select(
            LevelProgress.userId,
            User.realName,
            func.sum(LevelProgress.score).label("score"),
            func.count(LevelProgress.id).label("levelCompleted"),
        )
        .join(User, User.id == LevelProgress.userId)
        .join(Level, Level.id == LevelProgress.levelId)
        .where(Level.type == level_type, LevelProgress.status == "completed",
               LevelProgress.termId == term_id)
        .group_by(LevelProgress.userId, User.realName)
        .order_by(func.sum(LevelProgress.score).desc())
    )
    rows = db.execute(stmt).all()
    items = [
        {
            "rank": i + 1,
            "userId": r.userId,
            "realName": r.realName,
            "avatar": "",
            "score": int(r.score or 0),
            "levelCompleted": int(r.levelCompleted or 0),
        }
        for i, r in enumerate(rows)
    ]
    return APIResponse.ok({"type": ranking_type, "items": items})
