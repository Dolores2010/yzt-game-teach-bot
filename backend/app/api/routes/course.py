"""课程配置管理 —— API 路由。

覆盖资料元数据、关卡配置、教师团队、班级与课程信息（ORM，``Depends(get_db)``）。
课程资料的文件夹树 / 文件上传 / 跨学年继承见 :mod:`app.api.routes.material`。

全部数据按学期隔离（请求头 ``X-Term-Id``）：列表只返回本学期数据，
新建记录自动打上本学期标记，归档学期的写操作被拒绝（``code=4003``）。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends, Path as PathParam, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.class_access import assigned_class_ids
from app.core.class_sort import sort_classes
from app.core.deps import get_db, get_term_id, require_user, term_write_guard
from app.core.security import hash_password
from app.db.models.course import ClassInfo, CourseMaterial, TeamMember
from app.db.models.level import Level
from app.db.models.section import Section
from app.db.models.term import TermEnrollment
from app.db.models.user import User
from app.models.schemas import APIResponse

logger = logging.getLogger("yzt")

router = APIRouter()

# 难度 → 分值映射（easy=10 / medium=20 / hard=30），与一关一题规则一致
_DIFFICULTY_SCORE = {"easy": 10, "medium": 20, "hard": 30}


# ============================ 课程资料（元数据） ============================
@router.get("/api/course/materials", summary="获取课程资料列表")
def get_materials(type: str = Query(None, description="类型筛选"),
                  page: int = Query(1, ge=1), page_size: int = Query(10, ge=1),
                  db: Session = Depends(get_db),
                  term_id: str = Depends(get_term_id)):
    stmt = select(CourseMaterial).where(CourseMaterial.termId == term_id)
    stmt = stmt.order_by(CourseMaterial.uploadedAt.desc())
    if type:
        stmt = stmt.where(CourseMaterial.type == type)
    items = db.execute(stmt).scalars().all()
    total = len(items)
    start = (page - 1) * page_size
    paged = items[start:start + page_size]
    return APIResponse.ok({"total": total, "page": page, "page_size": page_size,
                           "items": [m.to_dict() for m in paged]})


def _build_material(payload: dict, new_id: str, term_id: str) -> CourseMaterial:
    """从 payload 构造资料元数据实例，归属指定学期。"""
    return CourseMaterial(
        id=new_id,
        title=payload.get("title") or payload.get("fileName", "未命名"),
        type=payload.get("type", "other"),
        fileName=payload.get("fileName", "unknown"),
        fileSize=payload.get("fileSize", 0),
        uploadedBy=payload.get("uploadedBy", "未知"),
        description=payload.get("description", ""),
        termId=term_id,
    )


@router.post("/api/course/materials", summary="上传课程资料（仅元数据）")
def upload_material(payload: dict = Body(...), db: Session = Depends(get_db),
                    term_id: str = Depends(get_term_id)):
    """记录资料元数据。实际文件上传 + 向量化走 /api/course/materials/files。"""
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    count = db.query(CourseMaterial).count()
    mat = _build_material(payload, f"mat{count + 1:03d}", term_id)
    db.add(mat)
    db.flush()
    return APIResponse.ok(mat.to_dict(), msg="上传成功")


@router.delete("/api/course/materials/{id}", summary="删除课程资料")
def delete_material(id: str = PathParam(..., description="资料ID"),
                    db: Session = Depends(get_db),
                    term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    mat = db.get(CourseMaterial, id)
    if not mat or mat.termId != term_id:
        return APIResponse.fail("资料不存在", code=4004)
    db.delete(mat)
    db.flush()
    return APIResponse.ok(None, msg="删除成功")


@router.post("/api/course/materials/batch", summary="批量上传课程资料（元数据）")
def batch_upload_materials(payload: dict = Body(...), db: Session = Depends(get_db),
                           term_id: str = Depends(get_term_id)):
    """批量记录资料元数据；实际文件上传 + 向量化走 /api/course/materials/files。"""
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    files = payload.get("files") or []
    count = db.query(CourseMaterial).count()
    created = []
    for idx, f in enumerate(files, start=1):
        mat = _build_material(f, f"mat{count + idx:03d}", term_id)
        db.add(mat)
        created.append(mat)
    db.flush()
    return APIResponse.ok({"list": [m.to_dict() for m in created], "total": len(created)},
                          msg=f"成功上传 {len(created)} 个资料")


# ============================ 关卡配置 ============================
@router.get("/api/course/level-configs", summary="获取关卡配置列表")
def get_level_configs(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1),
                      db: Session = Depends(get_db),
                      term_id: str = Depends(get_term_id)):
    items = db.execute(
        select(Level).where(Level.termId == term_id)
        .order_by(Level.type, Level.order, Level.id)
    ).scalars().all()
    total = len(items)
    start = (page - 1) * page_size
    paged = items[start:start + page_size]
    # 关卡 -> 所属小节名，供组长列表直接展示（不必再查一次小节接口）
    sections = db.execute(
        select(Section).where(Section.termId == term_id)).scalars().all()
    by_level = {lid: s.title for s in sections for lid in (s.levelIds or [])}
    by_key = {s.challengeKey: s.title for s in sections if s.challengeKey}
    data = []
    for lv in paged:
        item = lv.to_dict(include_answer=True)
        key = str((lv.question or {}).get("sectionKey") or "")
        item["sectionTitle"] = by_key.get(key, "") if lv.type == "challenge" \
            else by_level.get(lv.id, "")
        data.append(item)
    return APIResponse.ok({
        "list": data,
        "items": data,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "page_size": page_size,
    })


@router.put("/api/course/level-configs/{id}", summary="更新关卡配置")
def update_level_config(id: str = PathParam(..., description="关卡ID"),
                        payload: dict = Body(...), db: Session = Depends(get_db),
                        term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    level = db.get(Level, id)
    if not level or level.termId != term_id:
        return APIResponse.fail("关卡配置不存在", code=4004)
    # 白名单字段更新（type 允许改，组长可把普通题改成隐藏题，反之亦然）
    for field in ("title", "label", "category", "type", "difficulty", "score",
                  "enabled", "order", "status"):
        if field in payload:
            setattr(level, field, payload[field])
    if "hints" in payload:
        level.hints = payload["hints"]
    if "question" in payload:
        level.question = payload["question"]
    db.flush()
    # 仅当显式带了 sectionTitle 才调整小节归属，避免其他调用方误把归属清空
    if "sectionTitle" in payload:
        _assign_section(db, level, payload.get("sectionTitle") or "", term_id)
    return APIResponse.ok(level.to_dict(include_answer=True), msg="更新成功")


def _next_level_id(db: Session, prefix: str) -> str:
    """生成下一个关卡 id：prefix + 三位序号（按现有数量递增）。

    序号按全表计数，跨学期不复用 id（同一关卡在新学年是独立记录）。
    """
    count = db.execute(select(func.count()).select_from(Level)).scalar() or 0
    return f"{prefix}{count + 1:03d}"


def _build_level_from_payload(payload: dict, new_id: str, term_id: str) -> Level:
    """从 payload 构造 Level 实例；score 由 difficulty 推算（若未显式给出）。"""
    difficulty = payload.get("difficulty", "easy")
    score = payload.get("score") or _DIFFICULTY_SCORE.get(difficulty, 10)
    return Level(
        id=new_id,
        title=payload.get("title", "未命名关卡"),
        label=payload.get("label", ""),
        category=payload.get("category", ""),
        type=payload.get("type", "basic"),
        order=payload.get("order", 0),
        status=payload.get("status", "locked"),
        difficulty=difficulty,
        score=score,
        enabled=payload.get("enabled", True),
        unlocked=payload.get("unlocked", False),
        hints=payload.get("hints", []),
        question=payload.get("question", {}),
        termId=term_id,
    )


@router.post("/api/course/level-configs", summary="新建关卡配置")
def create_level_config(payload: dict = Body(...), db: Session = Depends(get_db),
                        term_id: str = Depends(get_term_id)):
    """新建单个关卡配置，id 后端分配，score 由难度推算。

    payload 可带 ``sectionTitle``（所属小节）与 ``type``（basic / challenge）：
    普通题会加入该小节，隐藏题会绑定到该小节的隐藏位置。
    """
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    level = _build_level_from_payload(payload, _next_level_id(db, "level"), term_id)
    db.add(level)
    db.flush()
    _assign_section(db, level, payload.get("sectionTitle") or "", term_id)
    return APIResponse.ok(level.to_dict(include_answer=True), msg="新建成功")


def _assign_section(db: Session, level: Level, section_title: str,
                    term_id: str) -> Section | None:
    """把关卡归入指定小节，保证「普通题进 levelIds、隐藏题绑 sectionKey」。

    ``section_title`` 为空表示不归属任何小节：普通题从所有小节移除，
    隐藏题清空 ``sectionKey``（此时仅全局解锁条件生效）。小节不存在时自动新建。
    """
    title = (section_title or "").strip()
    sections = list(db.execute(
        select(Section).where(Section.termId == term_id)).scalars().all())

    target: Section | None = None
    if title:
        target = next((s for s in sections if s.title == title), None)
        if target is None:
            next_sort = max((s.sortOrder for s in sections), default=0) + 1
            existing_ids = {s.id for s in sections}
            new_id = f"sec-{term_id}-import{next_sort}"
            while new_id in existing_ids:
                new_id = f"{new_id}-x"
            target = Section(id=new_id, termId=term_id, title=title,
                             sortOrder=next_sort, levelIds=[],
                             challengeKey=f"import{next_sort}", enabled=True)
            db.add(target)
            db.flush()
            sections.append(target)

    # 先摘掉所有小节里的旧归属，避免改小节后残留在原小节
    for sec in sections:
        ids = list(sec.levelIds or [])
        if level.id in ids:
            sec.levelIds = [x for x in ids if x != level.id]

    question = dict(level.question or {})
    if level.type == "challenge":
        # 隐藏题：sectionKey 指向所属小节的隐藏位置
        question["sectionKey"] = target.challengeKey if target else ""
        level.question = question
    else:
        # 普通题：靠 levelIds 归组，不应残留 sectionKey
        if "sectionKey" in question:
            question.pop("sectionKey", None)
            level.question = question
        if target is not None:
            target.levelIds = list(target.levelIds or []) + [level.id]

    db.flush()
    return target


@router.post("/api/course/level-configs/batch", summary="Excel 批量导入关卡配置")
def batch_import_level_configs(payload: dict = Body(...), db: Session = Depends(get_db),
                               term_id: str = Depends(get_term_id)):
    """批量导入关卡配置（全部归属当前学期）。

    ``payload.onConflict`` 决定「同名关卡已存在」时的处理方式：

    * ``create``（默认，兼容旧行为）：一律新建，同名也会生成新关卡；
    * ``skip``：已存在则跳过，不新建也不改动；
    * ``overwrite``：用 Excel 内容更新已存在的那条（保留原 id、小节归属与进度）。

    「同名」按 ``(title, type)`` 判定，且只在本学期内比较。

    payload 每项可带 ``sectionTitle``：按该名把普通题归入小节、并让隐藏题绑定到
    同一小节的隐藏位置（``question.sectionKey``）。小节不存在时按首次出现顺序新建。
    """
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    levels_data = payload.get("levels") or []
    on_conflict = str(payload.get("onConflict") or "create").lower()
    if on_conflict not in ("create", "skip", "overwrite"):
        return APIResponse.fail(
            "onConflict 只能是 create / skip / overwrite", code=4000)

    # 本学期已有小节：名字 -> Section（同名复用，避免重复导入产生重复小节）
    existing_sections = {
        s.title: s for s in db.execute(
            select(Section).where(Section.termId == term_id)).scalars().all()
    }
    next_sort = max((s.sortOrder for s in existing_sections.values()), default=0)

    # 同名冲突检测用的索引：(title, type) -> 本学期已有关卡
    same_name: dict[tuple[str, str], Level] = {
        (lv.title, lv.type): lv for lv in db.execute(
            select(Level).where(Level.termId == term_id)).scalars().all()
    }

    created: list[Level] = []
    updated: list[Level] = []
    skipped: list[str] = []

    for lv_payload in levels_data:
        title = str(lv_payload.get("title") or "未命名关卡")
        lv_type = str(lv_payload.get("type") or "basic")
        key = (title, lv_type)
        existing = same_name.get(key)

        if existing is not None and on_conflict == "skip":
            skipped.append(title)
            continue

        if existing is not None and on_conflict == "overwrite":
            # 覆盖内容但保留 id：进度、小节归属、code_submissions 外键都依赖 id
            level = existing
            _apply_payload_to_level(level, lv_payload)
            updated.append(level)
        else:
            level = _build_level_from_payload(
                lv_payload, _next_level_id(db, "level"), term_id)
            db.add(level)
            same_name[key] = level
            created.append(level)
        db.flush()  # 立即落库，使下一个 id 的计数正确

        section_title = str(lv_payload.get("sectionTitle") or "").strip()
        if not section_title:
            continue

        section = existing_sections.get(section_title)
        if section is None:
            next_sort += 1
            section = Section(
                id=f"sec-{term_id}-import{next_sort}", termId=term_id,
                title=section_title, sortOrder=next_sort,
                levelIds=[], challengeKey=f"import{next_sort}", enabled=True,
            )
            db.add(section)
            existing_sections[section_title] = section
            db.flush()

        if level.type == "basic":
            if level.id not in (section.levelIds or []):
                section.levelIds = list(section.levelIds or []) + [level.id]
        else:
            # 隐藏题：把 sectionKey 对齐到本节，保证小节完成后它才解锁
            question = dict(level.question or {})
            question["sectionKey"] = section.challengeKey
            level.question = question
        db.flush()

    result = created + updated
    return APIResponse.ok(
        {
            "count": len(created),
            "created": len(created),
            "updated": len(updated),
            "skipped": len(skipped),
            "skippedTitles": skipped,
            "list": [l.to_dict(include_answer=True) for l in result],
        },
        msg=(f"新建 {len(created)} 条，更新 {len(updated)} 条，跳过 {len(skipped)} 条"),
    )


#: 覆盖导入时可被 Excel 覆盖的字段（id / termId / status 等不改）
_OVERWRITABLE_FIELDS = ("label", "category", "difficulty", "hints", "question",
                        "enabled")


def _apply_payload_to_level(level: Level, payload: dict) -> None:
    """用导入数据覆盖既有关卡的内容字段；未提供的字段保持原值。"""
    difficulty = payload.get("difficulty", level.difficulty)
    level.difficulty = difficulty
    level.score = payload.get("score") or _DIFFICULTY_SCORE.get(difficulty, level.score)
    for field in _OVERWRITABLE_FIELDS:
        if field in payload and payload[field] is not None:
            setattr(level, field, payload[field])


@router.delete("/api/course/level-configs/{id}", summary="删除关卡配置")
def delete_level_config(id: str = PathParam(..., description="关卡ID"),
                        db: Session = Depends(get_db),
                        term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    level = db.get(Level, id)
    if not level or level.termId != term_id:
        return APIResponse.fail("关卡配置不存在", code=4004)
    db.delete(level)
    db.flush()
    return APIResponse.ok(None, msg="删除成功")


# ============================ 小节配置 ============================
@router.get("/api/course/sections", summary="获取小节配置（组长视角）")
def get_section_configs(db: Session = Depends(get_db), term_id: str = Depends(get_term_id)):
    """返回本学期小节（含停用的）及其下属关卡 / 隐藏题，顺序按 sortOrder。

    与学生端 ``/api/levels/sections`` 的区别：这里不计算解锁态，返回全部小节
    （含已停用），供组长编辑。
    """
    sections = db.execute(
        select(Section).where(Section.termId == term_id)
        .order_by(Section.sortOrder, Section.id)
    ).scalars().all()
    levels = db.execute(
        select(Level).where(Level.termId == term_id).order_by(Level.type, Level.order, Level.id)
    ).scalars().all()
    by_id = {lv.id: lv for lv in levels}

    data = []
    for sec in sections:
        items = [by_id[lid].to_dict(include_answer=True)
                 for lid in (sec.levelIds or []) if lid in by_id]
        challenges = [lv.to_dict(include_answer=True) for lv in levels
                      if lv.type == "challenge"
                      and str((lv.question or {}).get("sectionKey") or "") == sec.challengeKey]
        data.append(sec.to_dict(levels=items, challenges=challenges))
    return APIResponse.ok(data)


@router.put("/api/course/sections", summary="批量保存小节配置")
def save_section_configs(payload: dict = Body(...), db: Session = Depends(get_db),
                         term_id: str = Depends(get_term_id),
                         user: User = Depends(require_user)):
    """整体保存小节列表（组长独有）。

    传 ``{"sections": [{id?, title, sortOrder?, levelIds, challengeKey?, enabled?}]}``；
    未出现的既有小节会被删除。``id`` 缺省时自动生成 ``sec-<学期>-<序号>``。
    """
    if user.role != "leader":
        return APIResponse.fail("仅课程组长可配置小节", code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    items = payload.get("sections") or []
    valid_ids = {lv.id for lv in db.execute(
        select(Level).where(Level.termId == term_id, Level.type == "basic")).scalars().all()}
    existing = {s.id: s for s in db.execute(
        select(Section).where(Section.termId == term_id)).scalars().all()}

    kept: set[str] = set()
    for idx, item in enumerate(items):
        sec_id = str(item.get("id") or "").strip()
        if not sec_id:
            sec_id = f"sec-{term_id}-{idx + 1}"
            while sec_id in existing:
                sec_id = f"{sec_id}-x"
        level_ids = [str(x) for x in (item.get("levelIds") or [])]
        unknown = [x for x in level_ids if x not in valid_ids]
        if unknown:
            return APIResponse.fail(f"小节含不存在的关卡：{', '.join(unknown)}", code=4001)

        section = existing.get(sec_id)
        if section is None:
            section = Section(id=sec_id, termId=term_id, title="", sortOrder=idx + 1,
                              levelIds=[], challengeKey="", enabled=True)
            db.add(section)
        section.title = str(item.get("title") or section.title or f"第 {idx + 1} 小节")
        section.sortOrder = int(item.get("sortOrder", idx + 1) or idx + 1)
        section.levelIds = level_ids
        section.challengeKey = str(item.get("challengeKey") or "")
        section.enabled = bool(item.get("enabled", True))
        kept.add(sec_id)
    db.flush()

    for sec_id, section in existing.items():
        if sec_id not in kept:
            db.delete(section)
    db.flush()
    return APIResponse.ok({"count": len(kept)}, msg=f"已保存 {len(kept)} 个小节")


# ============================ 教师团队 ============================
def _get_member(db: Session, user_id: str, term_id: str) -> TeamMember | None:
    """按「用户 + 学期」定位团队成员（同一教师可跨学年任教）。"""
    return db.execute(
        select(TeamMember).where(TeamMember.userId == user_id, TeamMember.termId == term_id)
    ).scalars().first()


def _class_student_counts(db: Session, term_id: str) -> dict[str, int]:
    """按班级实时统计本学期在读学生数（不依赖 team_members 的存量列）。"""
    rows = db.execute(
        select(TermEnrollment.class_id, func.count())
        .where(TermEnrollment.term_id == term_id,
               TermEnrollment.status == "active",
               TermEnrollment.class_id.is_not(None))
        .group_by(TermEnrollment.class_id)
    ).all()
    return {cid: count for cid, count in rows if cid}


def _member_dict(member: TeamMember, counts: dict[str, int],
                 term_total: int) -> dict:
    """输出团队成员，学生数按选课记录实时聚合。

    组长看全学期学生数；教师按所负责班级去重求和。同时把实时值回写存量列，
    使 ``batch_create_students`` 等旧路径之外的数据也保持一致。
    """
    if member.role == "leader":
        live = term_total
    else:
        live = sum(counts.get(cid, 0) for cid in set(member.classIds or []))
    member.studentCount = live
    data = member.to_dict()
    data["studentCount"] = live
    return data


@router.get("/api/course/team", summary="获取教师团队成员")
def get_team_members(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1),
                     db: Session = Depends(get_db),
                     term_id: str = Depends(get_term_id)):
    items = db.execute(
        select(TeamMember).where(TeamMember.termId == term_id)
        .order_by(TeamMember.role.desc(), TeamMember.realName)
    ).scalars().all()
    total = len(items)
    start = (page - 1) * page_size
    paged = items[start:start + page_size]
    counts = _class_student_counts(db, term_id)
    term_total = sum(counts.values())
    data = [_member_dict(m, counts, term_total) for m in paged]
    return APIResponse.ok({
        "list": data,
        "items": data,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "page_size": page_size,
    })


@router.put("/api/course/team/{userId}", summary="更新教师团队成员")
def update_team_member(userId: str = PathParam(..., description="用户ID"),
                       payload: dict = Body(...), db: Session = Depends(get_db),
                       term_id: str = Depends(get_term_id)):
    """编辑教师资料：姓名 / 邮箱 / 负责班级 / 状态 / 重置密码。

    负责班级以 ``ClassInfo`` 为准反查班名，避免前端传入过期或伪造的 ``classNames``；
    学生数不接受前端写入，始终按选课记录实时聚合。
    """
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    member = _get_member(db, userId, term_id)
    if not member:
        return APIResponse.fail("成员不存在", code=4004)

    if "realName" in payload:
        real_name = (payload.get("realName") or "").strip()
        if not real_name:
            return APIResponse.fail("姓名不能为空", code=4000)
        member.realName = real_name
    if "email" in payload:
        member.email = (payload.get("email") or "").strip() or None
    if "status" in payload:
        status = payload.get("status")
        if status not in ("active", "inactive"):
            return APIResponse.fail("无效的启用状态", code=4000)
        if member.role == "leader" and status != "active":
            return APIResponse.fail("课程组长账号不能停用", code=4001)
        member.status = status
    if "classIds" in payload:
        raw_ids = payload.get("classIds")
        if not isinstance(raw_ids, list):
            return APIResponse.fail("负责班级格式错误", code=4000)
        class_map = {
            cls.classId: cls.className
            for cls in db.execute(select(ClassInfo).where(ClassInfo.termId == term_id)).scalars()
        }
        class_ids = list(dict.fromkeys(str(cid) for cid in raw_ids if cid))
        unknown = [cid for cid in class_ids if cid not in class_map]
        if unknown:
            return APIResponse.fail("所选班级不存在于当前学期", code=4004)
        member.classIds = class_ids
        member.classNames = [class_map[cid] for cid in class_ids]

    password = (payload.get("password") or "").strip()
    if password and len(password) < 6:
        return APIResponse.fail("初始密码至少 6 位", code=4000)

    user = db.get(User, userId)
    if user:
        user.realName = member.realName
        user.status = member.status
        user.classId = (member.classIds or [None])[0]
        user.className = (member.classNames or [None])[0]
        if password:
            user.passwordHash = hash_password(password)

    db.flush()
    counts = _class_student_counts(db, term_id)
    return APIResponse.ok(_member_dict(member, counts, sum(counts.values())),
                          msg="更新成功" + ("，密码已重置" if password else ""))


@router.post("/api/course/team/batch-status", summary="批量启用/停用教师")
def batch_update_team_status(payload: dict = Body(...), db: Session = Depends(get_db),
                             term_id: str = Depends(get_term_id)):
    """批量启用或停用教师，同步 ``users.status`` 使登录立即生效。

    组长账号受保护，批量操作跳过；不存在的成员计入 ``missing``。
    """
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    user_ids = payload.get("userIds") or []
    status = payload.get("status")
    if not isinstance(user_ids, list) or not user_ids:
        return APIResponse.fail("请选择要操作的教师", code=4000)
    if status not in ("active", "inactive"):
        return APIResponse.fail("无效的启用状态", code=4000)

    members = db.execute(
        select(TeamMember).where(TeamMember.termId == term_id,
                                 TeamMember.userId.in_(user_ids))
    ).scalars().all()
    found = {m.userId for m in members}
    updated = 0
    for member in members:
        if member.role == "leader":
            continue
        member.status = status
        user = db.get(User, member.userId)
        if user:
            user.status = status
        updated += 1
    db.flush()
    action = "启用" if status == "active" else "停用"
    return APIResponse.ok(
        {"updated": updated, "missing": len(set(user_ids) - found)},
        msg=f"已{action} {updated} 位教师",
    )


@router.post("/api/course/team", summary="新增教师账号（课程组长创建）")
def create_team_member(payload: dict = Body(...), db: Session = Depends(get_db),
                       term_id: str = Depends(get_term_id)):
    """新增教师账号，写入 users 表（可登录）与本学期 team_members 记录。

    账号已存在（往年教师继续任教）时不重复建号，仅补建本学期团队记录。
    """
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    username = (payload.get("username") or "").strip()
    real_name = (payload.get("realName") or "").strip()
    if not username or not real_name:
        return APIResponse.fail("账号和姓名不能为空", code=4001)

    class_ids = payload.get("classIds") or []
    class_names = payload.get("classNames") or []

    exists = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if exists:
        if exists.role != "teacher":
            return APIResponse.fail("账号已被其他角色使用", code=4009)
        if _get_member(db, exists.id, term_id):
            return APIResponse.fail("该教师已在本学期团队中", code=4001)
        user_id = exists.id
    else:
        count = db.execute(
            select(func.count()).select_from(User).where(User.role == "teacher")
        ).scalar() or 0
        user_id = f"teacher{count + 1:03d}"
        db.add(User(
            id=user_id, username=username, realName=real_name, role="teacher",
            passwordHash=hash_password(payload.get("password") or "123456"),
            classId=class_ids[0] if class_ids else None,
            className=class_names[0] if class_names else None,
            status="active",
        ))
        db.flush()

    member = TeamMember(
        userId=user_id, realName=real_name, username=username, role="teacher",
        email=payload.get("email"), classIds=class_ids, classNames=class_names,
        studentCount=0, status="active", termId=term_id,
    )
    db.add(member)
    db.flush()
    counts = _class_student_counts(db, term_id)
    msg = "教师账号创建成功" if not exists else "已有教师账号，已加入本学期团队"
    return APIResponse.ok(_member_dict(member, counts, sum(counts.values())), msg=msg)


# ============================ 班级 / 课程信息 ============================
@router.get("/api/course/classes", summary="获取班级列表")
def get_classes(db: Session = Depends(get_db), term_id: str = Depends(get_term_id),
                user: User = Depends(require_user)):
    if user.role not in ("teacher", "leader"):
        return APIResponse.fail("无权限查看班级", code=4001)
    allowed = assigned_class_ids(db, user, term_id)
    # 只返回本学期真正有在读学生的班级：往届班级、清空后的历史班级、以及
    # 迁移遗留的脏数据都不会出现在任何班级选择器里。
    enrolled_class_ids = (
        select(TermEnrollment.class_id)
        .join(User, User.id == TermEnrollment.user_id)
        .where(
            User.role == "student",
            TermEnrollment.term_id == term_id,
            TermEnrollment.status == "active",
            TermEnrollment.class_id.is_not(None),
        )
        .distinct()
    )
    stmt = select(ClassInfo).where(
        ClassInfo.termId == term_id,
        ClassInfo.classId.in_(enrolled_class_ids),
    )
    if allowed is not None:
        stmt = stmt.where(ClassInfo.classId.in_(allowed))
    items = sort_classes(db.execute(stmt).scalars().all())
    return APIResponse.ok([c.to_dict() for c in items])


@router.get("/api/course/info", summary="获取课程信息")
def get_course_info(db: Session = Depends(get_db), term_id: str = Depends(get_term_id)):
    """课程基本信息：本学期学生数按选课记录、教师数按团队成员实时聚合。"""
    student_total = db.execute(
        select(func.count()).select_from(TermEnrollment)
        .where(TermEnrollment.term_id == term_id, TermEnrollment.status == "active")
    ).scalar() or 0
    teacher_total = db.execute(
        select(func.count()).select_from(TeamMember)
        .where(TeamMember.role == "teacher", TeamMember.termId == term_id)
    ).scalar() or 0
    return APIResponse.ok({
        "id": "course-1",
        "name": "智能体应用开发",
        "termId": term_id,
        "studentCount": student_total,
        "teacherCount": teacher_total,
    })


@router.get("/api/course/cross-class-stats", summary="获取跨班级对比统计（已废弃，保留兼容）")
def get_cross_class_stats(db: Session = Depends(get_db)):
    """跨班级统计模块前端已移除，保留接口返回空数组以兼容旧调用。"""
    return APIResponse.ok([])
