"""学期管理 —— API 路由。

本课程每学年仅在第二学期授课，学期实体形如 ``2025-2026-2``。
系统维护一个全局「当前学期」，只有当前学期可写，历史学期只读（归档）。

前端在每个请求头携带 ``X-Term-Id`` 指明数据学期；缺省时后端回落到当前学期
（见 :func:`app.core.deps.get_term_id`）。

所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_user
from app.db import term_store
from app.db.models.assignment import AssignmentFile
from app.db.models.course import TeamMember
from app.db.models.course_file import CourseFile
from app.db.models.level import Level
from app.db.models.material import MaterialFile
from app.db.models.plagiarism import PlagiarismTask
from app.db.models.term import TermEnrollment
from app.db.models.user import User
from app.models.schemas import APIResponse

router = APIRouter()


class SwitchTermPayload(BaseModel):
    """切换当前学期的请求体。"""

    termId: str


class CreateTermPayload(BaseModel):
    """新建学期的请求体（学期默认为第二学期）。"""

    academicYear: str
    semester: int = 2
    name: str = ""


@router.get("/api/terms", summary="获取学期列表")
def list_terms(user: User = Depends(require_user), db: Session = Depends(get_db)):
    """返回可见学期列表。

    教师 / 组长可见全部学期；学生仅可见自己有选课记录的学期，
    避免其翻阅未参与学年的数据。
    """
    terms = term_store.list_terms()
    if user.role == "student":
        allowed = set(term_store.list_user_terms(db, user.id))
        terms = [t for t in terms if t["termId"] in allowed]
    return APIResponse.ok(terms)


@router.get("/api/terms/current", summary="获取当前学期")
def get_current_term(user: User = Depends(require_user)):
    term = term_store.get_current_term()
    if term is None:
        return APIResponse.fail("学期尚未初始化", code=4004)
    return APIResponse.ok(term)


@router.post("/api/terms/current", summary="切换当前学期（教师 / 组长）")
def switch_current_term(
    payload: SwitchTermPayload,
    user: User = Depends(require_user),
):
    """切换全局当前学期：原学期自动归档为只读，新学期置为进行中。"""
    if user.role not in ("teacher", "leader"):
        return APIResponse.fail("无权限切换学期", code=4001)
    term = term_store.set_current_term(payload.termId.strip())
    if term is None:
        return APIResponse.fail("学期不存在", code=4004)
    return APIResponse.ok(term, msg="学期已切换")


@router.post("/api/terms", summary="新建学期（组长）")
def create_term(payload: CreateTermPayload, user: User = Depends(require_user)):
    """新建学期，默认归档态，需显式切换后才可写入数据。"""
    if user.role != "leader":
        return APIResponse.fail("仅课程组长可新建学期", code=4001)
    academic_year = payload.academicYear.strip()
    if not academic_year:
        return APIResponse.fail("学年不能为空", code=4000)
    term = term_store.create_term(academic_year, payload.semester, payload.name.strip())
    if term is None:
        return APIResponse.fail("该学期已存在", code=4009)
    return APIResponse.ok(term, msg="学期已创建")


@router.get("/api/terms/{term_id}/summary", summary="获取某学期的数据概况")
def get_term_summary(
    term_id: str,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """统计某学期各业务域的数据量。

    用于「从旧学年继承」对话框的来源学期预览，以及归档学期的只读提示。
    """
    term = term_store.get_term(term_id)
    if term is None:
        return APIResponse.fail("学期不存在", code=4004)

    def _count(model, column) -> int:
        return int(db.execute(
            select(func.count()).select_from(model).where(column == term_id)
        ).scalar_one() or 0)

    summary = {
        "term": term,
        "studentCount": _count(TermEnrollment, TermEnrollment.term_id),
        "teacherCount": _count(TeamMember, TeamMember.termId),
        "levelCount": _count(Level, Level.termId),
        "materialFileCount": _count(MaterialFile, MaterialFile.term_id),
        "courseFileCount": _count(CourseFile, CourseFile.termId),
        "assignmentFileCount": _count(AssignmentFile, AssignmentFile.term_id),
        "plagiarismTaskCount": _count(PlagiarismTask, PlagiarismTask.term_id),
    }
    return APIResponse.ok(summary)
