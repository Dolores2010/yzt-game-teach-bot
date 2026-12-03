"""学情看板 —— API 路由。

4 个接口均由 level_progress / users / levels 实时聚合，对齐前端契约。
名册取自 term_enrollments（学生跨学年重修时各学期名册互不干扰），
进度与关卡也按学期过滤，看板始终只反映当前所选学期。
风险口径：完成进度 < 20% 高风险、< 40% 中风险、其余低风险。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.course import ClassInfo
from app.db.models.term import TermEnrollment
from app.db.models.level import Level, LevelProgress
from app.db.models.user import User
from app.core.class_access import assigned_class_ids
from app.core.class_sort import sort_classes
from app.core.deps import get_db, get_term_id, require_user
from app.models.schemas import APIResponse

router = APIRouter()

# 风险阈值：完成率（已完成基础关卡数 / 基础关卡总数）
RISK_HIGH = 0.20
RISK_MEDIUM = 0.40


def _risk_of(progress: float) -> str:
    if progress < RISK_HIGH:
        return "high"
    if progress < RISK_MEDIUM:
        return "medium"
    return "low"


def _stats_map(db: Session, user_ids: list[str], basic_count: int,
               term_id: str) -> dict[str, dict]:
    """批量聚合一组学生的进度数据（固定 2 条 SQL，与学生人数无关）。

    原实现每个学生跑 3 条查询，一个 100 人的班级看板要发 300+ 条 SQL；
    多名教师同时刷新时会把 SQLite 读连接占满。这里改为按用户 ``GROUP BY``
    一次取完成数/总分，再一次取最近完成时间，复杂度从 O(N) 降到 O(1)。
    """
    if not user_ids:
        return {}

    completed_rows = db.execute(
        select(
            LevelProgress.userId,
            func.count(),
            func.coalesce(func.sum(LevelProgress.score), 0),
        ).where(
            LevelProgress.termId == term_id,
            LevelProgress.userId.in_(user_ids),
            LevelProgress.status == "completed",
        ).group_by(LevelProgress.userId)
    ).all()
    last_rows = db.execute(
        select(LevelProgress.userId, func.max(LevelProgress.completedAt)).where(
            LevelProgress.termId == term_id,
            LevelProgress.userId.in_(user_ids),
        ).group_by(LevelProgress.userId)
    ).all()

    result = {
        uid: {"completed": 0, "total_score": 0, "progress": 0.0,
              "risk": _risk_of(0.0), "last_submit": None}
        for uid in user_ids
    }
    for uid, completed, total_score in completed_rows:
        progress = completed / basic_count if basic_count else 0.0
        result[uid].update({
            "completed": int(completed),
            "total_score": int(total_score or 0),
            "progress": progress,
            "risk": _risk_of(progress),
        })
    for uid, last in last_rows:
        if last is not None and uid in result:
            result[uid]["last_submit"] = last.isoformat()
    return result


def _student_stats(db: Session, user: User, basic_count: int, term_id: str) -> dict:
    """聚合单个学生在指定学期的进度数据（保留给单查场景）。"""
    stats = _stats_map(db, [user.id], basic_count, term_id).get(user.id)
    if stats is not None:
        return stats
    return {"completed": 0, "total_score": 0, "progress": 0.0,
            "risk": _risk_of(0.0), "last_submit": None}


def _students_in_class(db: Session, classId: str | None, term_id: str,
                       allowed_class_ids: set[str] | None = None):
    """Read only active enrollments in the requested term and allowed classes."""
    stmt = select(User).join(TermEnrollment, TermEnrollment.user_id == User.id).where(
        User.role == "student", TermEnrollment.term_id == term_id,
        TermEnrollment.status == "active",
    )
    if classId:
        stmt = stmt.where(TermEnrollment.class_id == classId)
    if allowed_class_ids is not None:
        if not allowed_class_ids:
            return []
        stmt = stmt.where(TermEnrollment.class_id.in_(allowed_class_ids))
    return db.execute(stmt.order_by(User.id)).scalars().all()


def _class_scope(db: Session, user: User, term_id: str,
                 class_id: str | None) -> set[str] | None | APIResponse:
    if user.role not in ("teacher", "leader"):
        return APIResponse.fail("无权限查看学情", code=4001)
    allowed = assigned_class_ids(db, user, term_id)
    if class_id and allowed is not None and class_id not in allowed:
        return APIResponse.fail("无权限查看该班级", code=4001)
    return allowed


@router.get("/api/dashboard/class-progress", summary="获取班级进度")
def get_class_progress(classId: str = Query(None, description="班级ID"),
                       db: Session = Depends(get_db),
                       term_id: str = Depends(get_term_id),
                       user: User = Depends(require_user)):
    """各班级进度概览。classId 为空时返回全部班级。"""
    allowed = _class_scope(db, user, term_id, classId)
    if isinstance(allowed, APIResponse):
        return allowed
    basic_count = db.execute(
        select(func.count()).where(Level.type == "basic", Level.enabled.is_(True),
                                   Level.termId == term_id)
    ).scalar() or 0
    classes = sort_classes(db.execute(
        select(ClassInfo).where(ClassInfo.termId == term_id)
    ).scalars().all())
    if not classes:
        return APIResponse.ok([])

    # 一次取出所有可见班级的 (班级, 学生) 对，再批量算进度，避免逐班逐人查询。
    # join User 过滤 role=student：选课表本身不带角色，若混入教师/组长记录，
    # 班级人数与完成率会被算大。
    roster_stmt = (
        select(TermEnrollment.class_id, TermEnrollment.user_id)
        .join(User, User.id == TermEnrollment.user_id)
        .where(
            User.role == "student",
            TermEnrollment.term_id == term_id,
            TermEnrollment.status == "active",
            TermEnrollment.class_id.is_not(None),
        )
    )
    if allowed is not None:
        if not allowed:
            roster_stmt = roster_stmt.where(TermEnrollment.class_id.in_([]))
        else:
            roster_stmt = roster_stmt.where(TermEnrollment.class_id.in_(allowed))
    roster: dict[str, list[str]] = {}
    for cid, uid in db.execute(roster_stmt).all():
        if cid:
            roster.setdefault(cid, []).append(uid)

    stats = _stats_map(db, [uid for ids in roster.values() for uid in ids],
                       basic_count, term_id)

    result = []
    for c in classes:
        if classId and c.classId != classId:
            continue
        if allowed is not None and c.classId not in allowed:
            continue
        student_ids = roster.get(c.classId, [])
        # 本学期没有在读学生的班级（往届班级 / 已清空）不进看板，避免 0 人班级干扰
        if not student_ids:
            continue
        total = len(student_ids)
        completed = 0
        score_sum = 0
        progress_sum = 0.0
        for uid in student_ids:
            st = stats.get(uid)
            if st is None:
                continue
            if st["progress"] >= 1.0:
                completed += 1
            score_sum += st["total_score"]
            progress_sum += st["progress"]
        result.append({
            "classId": c.classId,
            "className": c.className,
            "totalStudents": total,
            "completedStudents": completed,
            "averageProgress": round(progress_sum / total, 2) if total else 0,
            "averageScore": round(score_sum / total, 1) if total else 0,
        })
    return APIResponse.ok(result)


@router.get("/api/dashboard/risk-students", summary="获取风险学生列表")
def get_risk_students(classId: str = Query(None, description="班级ID"),
                      db: Session = Depends(get_db),
                      term_id: str = Depends(get_term_id),
                      user: User = Depends(require_user)):
    """风险学生预警（高/中风险）。"""
    allowed = _class_scope(db, user, term_id, classId)
    if isinstance(allowed, APIResponse):
        return allowed
    basic_count = db.execute(
        select(func.count()).where(Level.type == "basic", Level.enabled.is_(True),
                                   Level.termId == term_id)
    ).scalar() or 0
    students = _students_in_class(db, classId, term_id, allowed)
    stats = _stats_map(db, [s.id for s in students], basic_count, term_id)
    items = []
    for s in students:
        st = stats.get(s.id)
        if st is None or st["risk"] == "low":
            continue
        reason = "闯关进度明显偏低" if st["risk"] == "high" else "进度落后于班级平均"
        items.append({
            "studentId": s.id,
            "realName": s.realName,
            "riskLevel": st["risk"],
            "reason": reason,
            "lastSubmitAt": st["last_submit"],
            "currentLevel": st["completed"] + 1,
        })
    # 高风险优先
    items.sort(key=lambda x: (0 if x["riskLevel"] == "high" else 1, x["realName"]))
    return APIResponse.ok(items)


@router.get("/api/dashboard/submit-stats", summary="获取提交统计")
def get_submit_stats(classId: str = Query(None, description="班级ID"),
                     db: Session = Depends(get_db),
                     term_id: str = Depends(get_term_id),
                     user: User = Depends(require_user)):
    """各基础关卡提交率统计。"""
    allowed = _class_scope(db, user, term_id, classId)
    if isinstance(allowed, APIResponse):
        return allowed
    students = _students_in_class(db, classId, term_id, allowed)
    total = len(students)
    levels = db.execute(
        select(Level).where(Level.type == "basic", Level.enabled.is_(True),
                            Level.termId == term_id).order_by(Level.order, Level.id)
    ).scalars().all()
    # 一条 GROUP BY 取全部关卡的提交人数，避免「关卡数 × 1 条 SQL」
    submitted_map: dict[str, int] = {}
    if students and levels:
        rows = db.execute(
            select(LevelProgress.levelId, func.count(func.distinct(LevelProgress.userId))).where(
                LevelProgress.termId == term_id,
                LevelProgress.status == "completed",
                LevelProgress.levelId.in_([lv.id for lv in levels]),
                LevelProgress.userId.in_([s.id for s in students]),
            ).group_by(LevelProgress.levelId)
        ).all()
        submitted_map = {lid: int(count) for lid, count in rows}

    items = []
    for lv in levels:
        submitted = submitted_map.get(lv.id, 0)
        items.append({
            "assignmentId": lv.id,
            "assignmentTitle": lv.title,
            "totalStudents": total,
            "submittedCount": submitted,
            "submitRate": round(submitted / total, 2) if total else 0,
            "deadline": "",  # 课程未设截止时间，留空
        })
    return APIResponse.ok(items)


@router.get("/api/dashboard/overview", summary="获取学情总览")
def get_dashboard_overview(classId: str = Query(None, description="班级ID"),
                           db: Session = Depends(get_db),
                           term_id: str = Depends(get_term_id),
                           user: User = Depends(require_user)):
    """学情总览：聚合班级进度 + 风险学生 + 提交统计。"""
    # 复用上述三个接口的逻辑（直接调用函数）
    allowed = _class_scope(db, user, term_id, classId)
    if isinstance(allowed, APIResponse):
        return allowed
    class_progress = get_class_progress(classId, db, term_id, user).data
    risk_students = get_risk_students(classId, db, term_id, user).data
    submit_stats = get_submit_stats(classId, db, term_id, user).data
    return APIResponse.ok({
        "classProgress": class_progress,
        "riskStudents": risk_students,
        "submitStats": submit_stats,
    })
