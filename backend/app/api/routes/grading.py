"""代码题批阅 —— API 路由。

仅代码题（type=code）需批阅，闯关提交时已自动生成 CodeSubmission 记录，并由
批阅智能体（:mod:`app.services.grading_agent`）后台评估：高置信度自动定分，
低置信度或命中安全闸则流转教师。教师在此模块复查代码、改分、写评语，
也可对智能体失败的提交手动重跑。提交按学期隔离，归档学期不可再评分。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Path
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_term_id, require_user, term_write_guard
from app.db.models.grading import CodeSubmission
from app.db.models.term import TermEnrollment
from app.core.class_access import assigned_class_ids
from app.db.models.user import User
from app.models.schemas import APIResponse
from app.services.grading_agent import review_sync, sync_progress_score

router = APIRouter()


def _require_teacher_or_leader(user: User) -> str | None:
    """校验 teacher / leader 权限，返回错误提示或 None。"""
    if user.role not in ("teacher", "leader"):
        return "无权限：仅教师/课程组长可批阅代码题"
    return None


def _load_submission(db: Session, user: User, submission_id: str, term_id: str,
                     action: str) -> tuple[CodeSubmission | None, object]:
    """取提交记录并校验学期归属与班级权限。

    返回 ``(提交, 失败响应)``：失败时提交为 None，直接把第二项返回给前端。
    三个批阅端点的校验完全一致，集中一处避免各处漏校验。
    """
    sub = db.get(CodeSubmission, submission_id)
    if not sub or sub.termId != term_id:
        return None, APIResponse.fail("提交记录不存在", code=4004)
    allowed = assigned_class_ids(db, user, term_id)
    if allowed is not None:
        enrolled = db.execute(select(TermEnrollment).where(
            TermEnrollment.user_id == sub.studentId,
            TermEnrollment.term_id == term_id,
            TermEnrollment.class_id.in_(allowed),
        )).scalars().first()
        if enrolled is None:
            return None, APIResponse.fail(f"无权限{action}该学生提交", code=4001)
    return sub, None


@router.get("/api/grading/submissions", summary="获取代码题提交列表")
def get_submissions(user: User = Depends(require_user), db: Session = Depends(get_db),
                    term_id: str = Depends(get_term_id)):
    """待批阅/已批阅的代码题提交列表（pending 优先，按提交时间倒序）。"""
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    # pending 优先（0），graded 靠后（1）；同状态内按提交时间倒序
    pending_first = case((CodeSubmission.status == "pending", 0), else_=1)
    allowed = assigned_class_ids(db, user, term_id)
    stmt = select(CodeSubmission).where(CodeSubmission.termId == term_id)
    if allowed is not None:
        stmt = stmt.join(TermEnrollment, TermEnrollment.user_id == CodeSubmission.studentId).where(
            TermEnrollment.term_id == term_id,
            TermEnrollment.class_id.in_(allowed),
        )
    items = db.execute(
        stmt.order_by(
            pending_first,
            CodeSubmission.submittedAt.desc(),
        )
    ).scalars().all()
    return APIResponse.ok([s.to_dict() for s in items])


@router.get("/api/grading/submissions/{submission_id}", summary="获取提交详情")
def get_submission_detail(submission_id: str = Path(..., description="提交 id"),
                          user: User = Depends(require_user), db: Session = Depends(get_db),
                          term_id: str = Depends(get_term_id)):
    """提交详情（含学生代码）。"""
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    sub, failure = _load_submission(db, user, submission_id, term_id, "查看")
    if sub is None:
        return failure
    return APIResponse.ok(sub.to_dict())


@router.post("/api/grading/submissions/{submission_id}/grade", summary="提交评分")
def grade_submission(submission_id: str = Path(..., description="提交 id"),
                     score: int = Body(..., embed=True, ge=0),
                     comment: str = Body("", embed=True),
                     user: User = Depends(require_user), db: Session = Depends(get_db),
                     term_id: str = Depends(get_term_id)):
    """教师评分 + 评语，置 status=graded。

    教师一经评分即覆盖 ``gradedBy=teacher``：无论此前是否由智能体自动定分，
    最终分数的责任人都是教师。``ai*`` 字段保留不动，便于事后比对 AI 与人工的差异。
    """
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    sub, failure = _load_submission(db, user, submission_id, term_id, "批阅")
    if sub is None:
        return failure
    if score > sub.maxScore:
        return APIResponse.fail("评分不能超过满分", code=4000)
    sub.score = score
    sub.comment = comment
    sub.status = "graded"
    sub.gradedBy = "teacher"
    db.flush()
    # 分数必须回写闯关进度，否则学生端看到的仍是提交时的占位 0 分
    sync_progress_score(db, sub)
    return APIResponse.ok(sub.to_dict(), msg="评分成功")


@router.post("/api/grading/submissions/{submission_id}/ai-review", summary="重跑批阅智能体")
def rerun_ai_review(submission_id: str = Path(..., description="提交 id"),
                    user: User = Depends(require_user), db: Session = Depends(get_db),
                    term_id: str = Depends(get_term_id)):
    """教师手动触发批阅智能体重跑（提交时已自动跑过一次）。

    用于智能体当时不可用（``aiAction=failed``）、或组长补填评分要点后重评的场景。
    同步路由由 FastAPI 放在线程池执行，批阅内部自持事务，不占用本请求的会话。
    """
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    sub, failure = _load_submission(db, user, submission_id, term_id, "批阅")
    if sub is None:
        return failure
    if sub.status == "graded" and sub.gradedBy == "teacher":
        return APIResponse.fail("该提交已由教师评分，如需重评请先修改分数", code=4001)

    # 批阅在独立会话中提交，先结束本请求的读事务，避免读到重跑前的快照
    db.commit()
    decision = review_sync(submission_id)
    fresh = db.get(CodeSubmission, submission_id)
    action = decision.get("action")
    if action == "skipped":
        return APIResponse.fail(decision.get("reason", "批阅智能体已关闭"), code=4001)
    if action == "failed":
        return APIResponse.ok(
            fresh.to_dict() if fresh else None,
            msg=f"批阅未完成，已保持待人工批阅：{decision.get('reason', '')}",
        )
    return APIResponse.ok(fresh.to_dict() if fresh else None, msg="批阅完成")
