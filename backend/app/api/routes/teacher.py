"""学生管理 —— API 路由。

任课老师 / 课程组长 对班级学生的批量创建、查询、删除。
学号即登录用户名；初始密码默认 123456，bcrypt 哈希后写入 users 表。
学生账号跨学年持续存在，「某学期有哪些学生」由 term_enrollments 表达：
批量导入时已存在的学号只补建本学期选课记录，不重复建号；
删除时优先退选本学期，学生在其他学期仍有记录则保留账号。
学情概览（进度 / 风险 / 最近提交）复用 dashboard 的聚合逻辑。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from datetime import datetime
from threading import Lock
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, Path, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.concurrency import KeyedLock
from app.core.deps import get_db, get_term_id, require_user, term_write_guard
from app.core.security import hash_password
from app.db.models.course import ClassInfo, TeamMember
from app.db.models.level import Level
from app.db.models.term import TermEnrollment
from app.db.models.user import User
from app.api.routes.dashboard import _stats_map, _students_in_class
from app.core.class_access import assigned_class_ids, can_access_class
from app.models.schemas import APIResponse

router = APIRouter()

_DEFAULT_PWD = "123456"
#: 导入锁按学期分段：不同学期的导入互不阻塞，同一学期内仍串行，
#: 保证「先查重、再插入」的竞态窗口不会产生重复学号。
_batch_import_locks = KeyedLock()
#: 默认密码的 bcrypt 哈希只算一次。100 名学生逐个 ``gensalt+hashpw`` 约需
#: 20~30 秒，且一直占着 SQLite 写事务；复用同一哈希后导入降为毫秒级。
_default_pwd_hash: str | None = None
_default_hash_lock = Lock()


def _default_password_hash() -> str:
    global _default_pwd_hash
    if _default_pwd_hash is not None:
        return _default_pwd_hash
    with _default_hash_lock:
        if _default_pwd_hash is None:
            _default_pwd_hash = hash_password(_DEFAULT_PWD)
    return _default_pwd_hash


def _require_teacher_or_leader(user: User) -> str | None:
    """校验 teacher / leader 权限，返回错误提示或 None。"""
    if user.role not in ("teacher", "leader"):
        return "无权限：仅教师/课程组长可管理学生"
    return None


def _upsert_enrollment(db: Session, existing: dict[str, TermEnrollment], user_id: str,
                       term_id: str, class_id: str, class_name: str) -> TermEnrollment:
    """在内存映射上建立/更新本学期选课记录（不立即 flush）。"""
    row = existing.get(user_id)
    if row is None:
        row = TermEnrollment(
            user_id=user_id, term_id=term_id, class_id=class_id, class_name=class_name,
            status="active", created_at=datetime.now().isoformat(timespec="seconds"),
        )
        db.add(row)
        existing[user_id] = row
    else:
        row.class_id = class_id
        row.class_name = class_name
        row.status = "active"
    return row


@router.get("/api/teacher/students", summary="获取学生列表（含学情概览）")
def get_students(classId: str = Query(None, description="按班级过滤"),
                 keyword: str = Query(None, description="按姓名/学号模糊搜索"),
                 user: User = Depends(require_user), db: Session = Depends(get_db),
                 term_id: str = Depends(get_term_id)):
    """学生列表，含进度 / 风险等级 / 最近提交时间（限本学期名册）。"""
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)

    allowed = assigned_class_ids(db, user, term_id)
    if classId and allowed is not None and classId not in allowed:
        return APIResponse.fail("无权限查看该班级", code=4001)
    students = _students_in_class(db, classId, term_id, allowed)
    enrollments = {
        row.user_id: row for row in db.execute(select(TermEnrollment).where(
            TermEnrollment.term_id == term_id,
            TermEnrollment.user_id.in_([student.id for student in students]),
        )).scalars()
    }
    if keyword:
        k = keyword.lower()
        students = [s for s in students
                    if k in (s.realName or "").lower() or k in (s.username or "").lower()]

    basic_count = db.execute(
        select(func.count()).select_from(Level).where(Level.type == "basic",
                                                      Level.termId == term_id)
    ).scalar() or 0

    stats = _stats_map(db, [s.id for s in students], basic_count, term_id)
    items = []
    for s in students:
        st = stats.get(s.id) or {
            "progress": 0.0, "risk": "high", "last_submit": None,
        }
        items.append({
            "id": s.id,
            "userId": s.id,
            "username": s.username,
            "realName": s.realName,
            "classId": enrollments[s.id].class_id or "",
            "className": enrollments[s.id].class_name or "",
            "status": s.status,
            "createdAt": s.createdAt.isoformat() if s.createdAt else None,
            "currentProgress": st["progress"],
            "lastSubmitAt": st["last_submit"],
            "riskLevel": st["risk"],
        })
    return APIResponse.ok({"list": items, "total": len(items), "page": 1, "pageSize": 50})


@router.post("/api/teacher/students/batch", summary="批量创建学生账号（Excel 导入）")
def batch_create_students(payload: dict = Body(...),
                          user: User = Depends(require_user), db: Session = Depends(get_db),
                          term_id: str = Depends(get_term_id)):
    """Serialize imports per term so a retry sees accounts committed by the first request."""
    with _batch_import_locks.acquire(term_id):
        # Dependencies read the user and term before this lock is acquired.
        # End that read transaction so a waiting import sees the latest rows.
        db.rollback()
        try:
            result = _batch_create_students_locked(payload, user, db, term_id)
            if result.code == 0:
                # Commit before sending success; dependency teardown is too late.
                db.commit()
            else:
                db.rollback()
            return result
        except IntegrityError:
            db.rollback()
            return APIResponse.fail("导入期间有同名账号或班级被创建，请刷新名单后重试", code=4009)


def _batch_create_students_locked(payload: dict, user: User, db: Session,
                                  term_id: str) -> APIResponse:
    """批量导入本学期学生名单。

    学号即登录用户名。学号已存在（往年学生重修/升级）时不重复建号，
    仅补建本学期的选课记录，计入 ``enrolled``。
    """
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    rows = payload.get("students") or []
    if not isinstance(rows, list) or not rows:
        return APIResponse.fail("学生名单不能为空", code=4000)
    member = db.execute(select(TeamMember).where(
        TeamMember.userId == user.id, TeamMember.termId == term_id,
        TeamMember.status == "active",
    )).scalars().first() if user.role == "teacher" else None
    if user.role == "teacher" and member is None:
        return APIResponse.fail("当前学期尚未加入教师团队", code=4001)

    classes = {
        cls.className: cls for cls in db.execute(select(ClassInfo).where(
            ClassInfo.termId == term_id,
        )).scalars()
    }

    # Validate the entire file before writing any row.
    resolved_rows = []
    seen_usernames = set()
    default_class: ClassInfo | None = None
    for item in rows:
        if not isinstance(item, dict):
            return APIResponse.fail("学生数据格式错误", code=4000)
        username = (item.get("username") or "").strip()
        real_name = (item.get("realName") or "").strip()
        if not username or not real_name or username in seen_usernames:
            return APIResponse.fail("学号、姓名不能为空，且文件内学号不能重复", code=4000)
        seen_usernames.add(username)
        class_name = (item.get("className") or "").strip()
        if not class_name:
            if not member or len(member.classIds or []) != 1:
                return APIResponse.fail("班级留空时，教师必须恰好负责一个班级", code=4000)
            if default_class is None:
                default_class = db.get(ClassInfo, member.classIds[0])
            if not default_class or default_class.termId != term_id:
                return APIResponse.fail("教师所属班级不存在于当前学期", code=4000)
            class_name = default_class.className
        resolved_rows.append((item, username, real_name, class_name))

    # 批量预取：100 名学生原本要发 100 条用户查询 + 100 条选课查询，
    # 现在固定 2 条。导入期间不再逐行往返数据库，写事务也显著缩短。
    usernames = [row[1] for row in resolved_rows]
    existing_by_name: dict[str, User] = {}
    # 分块查询，避开 SQLite 对单条 SQL 绑定参数数量的上限
    for start in range(0, len(usernames), 500):
        for u in db.execute(select(User).where(
            User.username.in_(usernames[start:start + 500])
        )).scalars():
            existing_by_name[u.username] = u
    for _, username, _, _ in resolved_rows:
        existing = existing_by_name.get(username)
        if existing and existing.role != "student":
            return APIResponse.fail(f"账号 {username} 已被非学生用户使用", code=4009)

    existing_ids = [u.id for u in existing_by_name.values() if u.role == "student"]
    enrollments: dict[str, TermEnrollment] = {}
    for start in range(0, len(existing_ids), 500):
        for row in db.execute(select(TermEnrollment).where(
            TermEnrollment.term_id == term_id,
            TermEnrollment.user_id.in_(existing_ids[start:start + 500]),
        )).scalars():
            enrollments[row.user_id] = row

    created_users: list[tuple[User, str]] = []
    enrolled = 0
    for item, username, real_name, class_name in resolved_rows:
        cls = classes.get(class_name)
        if cls is None:
            cls = ClassInfo(classId=f"class-{uuid4().hex[:12]}",
                            className=class_name, termId=term_id)
            db.add(cls)
            classes[class_name] = cls
        class_id = cls.classId
        if member and class_id not in (member.classIds or []):
            member.classIds = [*(member.classIds or []), class_id]
            member.classNames = [*(member.classNames or []), class_name]

        exists = existing_by_name.get(username)
        if exists:
            _upsert_enrollment(db, enrollments, exists.id, term_id, class_id, class_name)
            enrolled += 1
            continue
        sid = f"student-{uuid4().hex[:12]}"
        password = item.get("password") or _DEFAULT_PWD
        # 默认密码占比极高，复用同一 bcrypt 哈希；自定义密码才逐条计算
        password_hash = (_default_password_hash() if password == _DEFAULT_PWD
                         else hash_password(password))
        stu = User(
            id=sid, username=username, realName=real_name, role="student",
            passwordHash=password_hash, classId=class_id, className=class_name,
            status="active",
        )
        db.add(stu)
        _upsert_enrollment(db, enrollments, sid, term_id, class_id, class_name)
        created_users.append((stu, class_id))

    if member:
        member.studentCount = db.scalar(select(func.count()).select_from(TermEnrollment).where(
            TermEnrollment.term_id == term_id,
            TermEnrollment.status == "active",
            TermEnrollment.class_id.in_(member.classIds or [""]),
        )) or 0
    # 一次 flush 写完所有学生与选课记录，避免逐行触发数据库往返
    db.flush()
    created = [{
        "id": stu.id, "userId": stu.id, "username": stu.username,
        "realName": stu.realName, "classId": class_id,
        "className": stu.className, "status": "active",
        "createdAt": stu.createdAt.isoformat() if stu.createdAt else None,
        "currentProgress": 0, "riskLevel": "low",
    } for stu, class_id in created_users]
    return APIResponse.ok({"list": created, "total": len(created),
                           "skipped": 0, "enrolled": enrolled},
                          msg=f"成功创建 {len(created)} 个学生，"
                              f"已有学号补选 {enrolled} 个，跳过 0 个")


def _remove_student(db: Session, student_id: str, user: User,
                    term_id: str) -> tuple[bool, str]:
    """将学生移出本学期名册。

    返回 ``(是否成功, 提示文案)``；成功时若该生在其他学期仍有选课记录，
    只退选不删号，历史学习数据保留。单删与批量删除共用此逻辑。
    """
    stu = db.get(User, student_id)
    if not stu or stu.role != "student":
        return False, "学生不存在"

    current = db.execute(
        select(TermEnrollment).where(TermEnrollment.user_id == student_id,
                                     TermEnrollment.term_id == term_id)
    ).scalars().first()
    if not current:
        return False, "学生不在本学期名册"
    if not current.class_id or not can_access_class(db, user, term_id, current.class_id):
        return False, "无权限管理该班级"
    db.delete(current)
    db.flush()

    remaining = db.execute(
        select(func.count()).select_from(TermEnrollment).where(
            TermEnrollment.user_id == student_id
        )
    ).scalar() or 0
    if remaining:
        return True, "已移出本学期名册，历史学期记录保留"

    db.delete(stu)
    db.flush()
    return True, "删除成功"


@router.delete("/api/teacher/students/{student_id}", summary="删除学生账号")
def delete_student(student_id: str = Path(..., description="学生记录 id"),
                   user: User = Depends(require_user), db: Session = Depends(get_db),
                   term_id: str = Depends(get_term_id)):
    """将学生移出本学期名册；无其他学期记录时一并删除账号。"""
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    ok, msg = _remove_student(db, student_id, user, term_id)
    if not ok:
        # 权限不足与不存在分别映射业务码
        return APIResponse.fail(msg, code=4001 if "权限" in msg else 4004)
    return APIResponse.ok(None, msg=msg)


@router.post("/api/teacher/students/batch-delete", summary="批量删除学生")
def batch_delete_students(payload: dict = Body(...),
                          user: User = Depends(require_user), db: Session = Depends(get_db),
                          term_id: str = Depends(get_term_id)):
    """批量将学生移出本学期名册。

    逐条复用 ``_remove_student``，越权或无权限的条目跳过并计入 ``failed``，
    不影响其余条目；返回成功数、保留账号数与失败明细。
    """
    err = _require_teacher_or_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    ids = payload.get("ids") or []
    if not isinstance(ids, list) or not ids:
        return APIResponse.fail("请选择要删除的学生", code=4000)

    removed = failed = kept = 0
    failures: list[dict] = []
    for student_id in dict.fromkeys(str(i) for i in ids if i):
        ok, msg = _remove_student(db, student_id, user, term_id)
        if ok:
            removed += 1
            if "历史学期" in msg:
                kept += 1
        else:
            failed += 1
            failures.append({"id": student_id, "msg": msg})

    return APIResponse.ok(
        {"removed": removed, "kept": kept, "failed": failed, "failures": failures},
        msg=f"已移除 {removed} 名学生"
            + (f"，保留历史账号 {kept} 名" if kept else "")
            + (f"，{failed} 条失败" if failed else ""),
    )
