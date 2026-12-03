"""关卡系统 —— API 路由。

基础关卡与隐藏挑战统一存于 levels 表（type 区分）。
闯关进度持久化到 level_progress。选择/判断题按关卡配置的正确答案自动评分；
代码题提交时先记 0 分占位并生成待批阅记录，交由批阅智能体
（:mod:`app.services.grading_agent`）后台评估，评完回写进度分数。
关卡与进度均按学期隔离：列表只返回当前学期的关卡，提交写入当前学期的进度，
归档学期只读（返回 code=4003）。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Path
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user, get_db, get_term_id, term_write_guard
from app.db.models.grading import CodeSubmission
from app.db.models.level import Level, LevelAttempt, LevelProgress
from app.db.models.user import User
from app.models.schemas import APIResponse
from app.services.badge_service import evaluate_badges
from app.services.grading_agent import review_sync
from app.services.section_unlock import (
    build_unlock_context,
    challenge_unlocked,
    position_challenges,
    section_summaries,
)

router = APIRouter()


def _judge(level: Level, answer: str | None, code: str | None) -> tuple[bool, int, str]:
    """Judge an answer using the question configuration stored on the server."""
    max_score = level.score
    question = level.question or {}
    qtype = question.get("type")
    if qtype == "choice":
        expected = str(question.get("correctAnswer", "")).upper()
        if not expected:
            return False, 0, "该题尚未配置正确答案，请联系教师。"
        correct = bool(answer) and answer.upper() == expected
        return (correct, max_score if correct else 0,
                "回答正确！" if correct else "回答错误，请重试。")
    if qtype == "true-false":
        expected = str(question.get("correctAnswer", "")).lower()
        if expected not in {"true", "false"}:
            return False, 0, "该题尚未配置正确答案，请联系教师。"
        correct = bool(answer) and answer.lower() == expected
        return (correct, max_score if correct else 0,
                "回答正确！" if correct else "回答错误，请重试。")
    if qtype == "code":
        # 代码题不在此处评分：交由批阅智能体后台评估（高置信自动定分，
        # 否则流转教师）。此处一律先记 0 分占位，评完由智能体回写进度分数。
        #
        # 关卡仍判为通过（correct=True）——闯关是线性解锁的，若卡在这里等批阅，
        # 零基础学生会被一道代码题堵死整条学习路径。分数随后到位，解锁不受影响。
        if not (code or "").strip():
            return False, 0, "请先编写代码再提交。"
        return True, 0, "代码已提交，批阅智能体正在评估，稍后可在关卡详情查看得分。"
    return False, 0, "题目配置有误，请联系教师。"


def _record_attempt(db: Session, user: User, level: Level, term_id: str,
                    answer: str | None, code: str | None) -> None:
    """记录一次闯关尝试（仅供巡检统计，不影响评分/解锁）。

    选择 / 判断题保存选项与对错，代码题只记事件（代码本体在 code_submissions）。
    空答案、空代码、未配置正确答案一律不记，避免把无效提交算进提交率。
    用 SAVEPOINT 包裹：事件表若因任何原因写失败，只回滚这一条，
    绝不拖垮学生的正常提交。
    """
    question = level.question or {}
    qtype = str(question.get("type") or "")
    correct: bool | None = None
    stored_answer: str | None = None

    if qtype == "code":
        if not (code or "").strip():
            return
    else:
        if not (answer or "").strip():
            return
        expected = str(question.get("correctAnswer", "")).strip()
        if not expected:
            return
        stored_answer = answer.strip()[:200]
        correct = _judge(level, answer, None)[0]

    try:
        with db.begin_nested():
            db.add(LevelAttempt(
                userId=user.id,
                levelId=level.id,
                termId=term_id,
                questionType=qtype,
                correct=correct,
                answer=stored_answer,
                createdAt=datetime.now(timezone.utc),
            ))
            db.flush()
    except Exception:  # 统计事件失败不能影响提交主链路
        pass


def _next_submission_id() -> str:
    """生成提交 ID（随机、无并发碰撞）。

    原实现用「总行数 + 1」再逐个探测，两名学生同时提交代码题时会算出同一个
    ID，后提交者直接主键冲突、整条提交链路失败。改用 UUID 前缀后无需探测，
    也没有「删除记录后 ID 撞车」的问题。
    """
    return f"sub_{uuid4().hex[:12]}"


def _get_or_create_progress(db: Session, user: User, level: Level, term_id: str,
                            max_score: int) -> LevelProgress:
    """读取或创建闯关进度，容忍同一学生并发提交时的唯一键竞态。

    「先查后插」在双击提交 / 多标签页同时提交时必然出现两个请求都查不到、
    都去插入的情况；其中一个会撞 ``(userId, levelId, termId)`` 唯一约束。
    这里用 SAVEPOINT 包住插入：失败只回滚这一条，再读回先到者的记录继续累加。
    """
    def _query() -> LevelProgress | None:
        return db.execute(
            select(LevelProgress).where(
                LevelProgress.levelId == level.id,
                LevelProgress.userId == user.id,
                LevelProgress.termId == term_id,
            )
        ).scalar_one_or_none()

    progress = _query()
    if progress is not None:
        return progress

    progress = LevelProgress(
        userId=user.id, levelId=level.id, termId=term_id, status="active",
        score=0, maxScore=max_score, attempts=0,
    )
    try:
        with db.begin_nested():
            db.add(progress)
            db.flush()
        return progress
    except IntegrityError:
        # 并发请求已先插入，回读并沿用其进度
        existing = _query()
        if existing is None:  # 理论上不会发生；兜底避免把异常抛给前端
            raise
        return existing


def _create_code_submission(db: Session, user: User, level: Level, code: str | None,
                            term_id: str | None = None) -> str | None:
    """代码题提交时，额外生成一条待批阅记录，返回提交 ID（无代码则返回 None）。"""
    if not code:
        return None
    sub = CodeSubmission(
        id=_next_submission_id(),
        studentId=user.id,
        studentName=user.realName,
        levelId=level.id,
        levelLabel=level.label,
        levelCategory=level.category,
        questionTitle=level.question.get("title", "") if level.question else "",
        maxScore=level.score,
        status="pending",
        code=code,
        termId=term_id,
    )
    db.add(sub)
    db.flush()
    return sub.id


def _schedule_review(background: BackgroundTasks, submission_id: str | None) -> None:
    """把批阅挂到后台，不阻塞提交响应。

    ``review_sync`` 是同步函数，FastAPI 会在线程池中执行；批阅内部自开会话，
    与本请求的会话互不干扰（``get_db`` 的提交先于后台任务执行）。
    关闭开关时直接跳过，代码题退回纯人工批阅。
    """
    if not submission_id or not settings.GRADING_AI_ENABLED:
        return
    background.add_task(review_sync, submission_id)


@router.get("/api/levels", summary="获取关卡列表")
def get_level_list(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                   term_id: str = Depends(get_term_id)):
    # 次级排序 Level.id 必须保留：存量 order 全为 0，只按 order 排序时顺序取决于行扫描
    levels = db.execute(
        select(Level).where(Level.type == "basic", Level.enabled.is_(True),
                            Level.termId == term_id).order_by(Level.order, Level.id)
    ).scalars().all()

    # Level.status is the authoring default. The status shown to students must
    # instead be derived from their own progress: completed levels stay
    # completed, the first unfinished level is active, and later levels remain
    # locked until their predecessor is completed.
    if not user:
        return APIResponse.ok([l.to_dict() for l in levels])

    ctx = build_unlock_context(db, user.id, term_id)
    completed_ids = ctx["completed_ids"]
    next_level_id = next((level.id for level in levels if level.id not in completed_ids), None)
    # 关卡 id -> 所属小节摘要（小节只影响隐藏题，不影响 here 的直线解锁）
    section_of: dict[str, dict] = {}
    for sec in section_summaries(ctx):
        for lid in sec.get("levelIds") or []:
            section_of[lid] = {"id": sec["id"], "title": sec["title"],
                               "challengeKey": sec.get("challengeKey") or ""}

    data = []
    for level in levels:
        item = level.to_dict()
        if level.id in completed_ids:
            item["status"] = "completed"
        elif level.id == next_level_id:
            item["status"] = "active"
        else:
            item["status"] = "locked"
        item["section"] = section_of.get(level.id)
        data.append(item)
    return APIResponse.ok(data)


@router.get("/api/levels/sections", summary="获取小节及其隐藏位置解锁状态")
def get_sections(user: User = Depends(get_current_user), db: Session = Depends(get_db),
                 term_id: str = Depends(get_term_id)):
    """学生视角的小节列表：每节完成情况 + 隐藏位置是否解锁 / 是否还有新解锁的题未做。"""
    ctx = build_unlock_context(db, user.id if user else None, term_id)
    return APIResponse.ok(section_summaries(ctx))


@router.get("/api/levels/{id}", summary="获取关卡详情")
def get_level_detail(id: str = Path(..., description="关卡ID"), db: Session = Depends(get_db),
                     term_id: str = Depends(get_term_id)):
    level = db.get(Level, id)
    if not level or level.termId != term_id or level.type != "basic":
        return APIResponse.fail("关卡不存在", code=4004)
    return APIResponse.ok(level.to_dict())


@router.get("/api/levels/{id}/progress", summary="获取关卡进度")
def get_level_progress(id: str = Path(..., description="关卡ID"),
                       user: User = Depends(get_current_user), db: Session = Depends(get_db),
                       term_id: str = Depends(get_term_id)):
    level = db.get(Level, id)
    if not level or level.termId != term_id or level.type != "basic":
        return APIResponse.fail("关卡不存在", code=4004)
    max_score = level.score if level else 0
    if not user:
        return APIResponse.ok({"levelId": id, "status": "locked", "score": 0, "maxScore": max_score, "attempts": 0})
    progress = db.execute(
        select(LevelProgress).where(LevelProgress.levelId == id, LevelProgress.userId == user.id,
                                    LevelProgress.termId == term_id)
    ).scalar_one_or_none()
    if not progress:
        return APIResponse.ok({"levelId": id, "status": "locked", "score": 0, "maxScore": max_score, "attempts": 0})
    return APIResponse.ok(progress.to_dict())


@router.post("/api/levels/submit", summary="提交通关")
def submit_level(background: BackgroundTasks,
                 levelId: str = Body(..., embed=True), type: str = Body(..., embed=True),
                 answer: str = Body(None, embed=True), code: str = Body(None, embed=True),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db),
                 term_id: str = Depends(get_term_id)):
    level = db.get(Level, levelId)
    if not level or level.termId != term_id or level.type != "basic":
        return APIResponse.fail("关卡不存在", code=4004)
    if not user:
        return APIResponse.fail("未登录", code=4010)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    correct, score, feedback = _judge(level, answer, code)
    max_score = level.score

    # 更新或创建进度（并发安全）
    progress = _get_or_create_progress(db, user, level, term_id, max_score)
    # 尝试次数用 SQL 自增，而不是「读出来 +1 再写回」：学生双击提交 / 多标签页
    # 同时提交时，后者会基于旧值覆盖，丢掉一次真实尝试。
    db.execute(
        update(LevelProgress)
        .where(LevelProgress.id == progress.id)
        .values(attempts=LevelProgress.attempts + 1, maxScore=max_score)
    )
    final_score = progress.score
    if correct:
        # 打分同样在数据库里取最大值；状态置为 completed 只会前进不会回退
        db.execute(
            update(LevelProgress)
            .where(LevelProgress.id == progress.id)
            .values(status="completed", score=func.max(LevelProgress.score, score),
                    completedAt=datetime.now(timezone.utc))
        )
        final_score = max(progress.score, score)
    else:
        # 并发下「答错」的请求可能晚于「答对」提交，不能把已完成的关卡改回 active
        db.execute(
            update(LevelProgress)
            .where(LevelProgress.id == progress.id,
                   LevelProgress.status != "completed")
            .values(status="active")
        )
    db.flush()

    # 巡检统计事件：append-only，只服务学情分析（失败不影响提交）
    _record_attempt(db, user, level, term_id, answer, code)

    # 代码题：生成待批阅记录并挂起后台批阅（不阻塞闯关）
    if (level.question or {}).get("type") == "code":
        _schedule_review(background, _create_code_submission(db, user, level, code, term_id))

    # 成就徽章实时判定：命中条件立即点亮（失败不影响本次提交）
    unlocked_badges = evaluate_badges(db, user.id, term_id)

    return APIResponse.ok(
        {"score": final_score, "maxScore": max_score, "correct": correct,
         "feedback": feedback, "unlockedBadges": unlocked_badges}
    )


def _challenges_unlocked(db: Session, user: User, term_id: str) -> bool:
    """全局解锁（原语义，保留不动）：全部启用的基础关卡都完成。"""
    basic_ids = db.execute(select(Level.id).where(
        Level.type == "basic", Level.enabled.is_(True), Level.termId == term_id,
    )).scalars().all()
    if not basic_ids:
        return False
    completed = set(db.execute(select(LevelProgress.levelId).where(
        LevelProgress.userId == user.id, LevelProgress.termId == term_id,
        LevelProgress.status == "completed", LevelProgress.levelId.in_(basic_ids),
    )).scalars())
    return len(completed) == len(basic_ids)


@router.get("/api/challenges", summary="获取挑战列表")
def get_challenge_list(db: Session = Depends(get_db), term_id: str = Depends(get_term_id),
                       user: User = Depends(get_current_user)):
    challenges = db.execute(
        select(Level).where(Level.type == "challenge", Level.enabled.is_(True),
                            Level.termId == term_id).order_by(Level.order, Level.id)
    ).scalars().all()
    ctx = build_unlock_context(db, user.id if user else None, term_id)
    completed_ids = ctx["completed_ids"]
    section_by_key = {s.challengeKey: s for s in ctx["sections"] if s.challengeKey}

    items = []
    for level in challenges:
        key = str((level.question or {}).get("sectionKey") or "")
        section = section_by_key.get(key) if key else None
        unlocked = challenge_unlocked(ctx, level)
        # 同一隐藏位置下的多道题共用解锁条件，各自独立记完成状态
        siblings = position_challenges(ctx["sections"], challenges, key) if key else [level]
        done_count = sum(1 for c in siblings if c.id in completed_ids)
        done = level.id in completed_ids
        items.append({
            **level.to_dict(),
            "unlocked": unlocked,
            "status": "completed" if done else ("active" if unlocked else "locked"),
            "sectionKey": key,
            "sectionTitle": section.title if section else "",
            "positionTotal": len(siblings),
            "positionCompletedCount": done_count,
            # 整个隐藏位置（一位置多题）是否已全部完成
            "positionCompleted": bool(siblings) and done_count == len(siblings),
        })
    return APIResponse.ok(items)


@router.get("/api/challenges/{id}", summary="获取挑战详情")
def get_challenge_detail(id: str = Path(..., description="挑战ID"),
                         db: Session = Depends(get_db),
                         user: User = Depends(get_current_user),
                         term_id: str = Depends(get_term_id)):
    challenge = db.get(Level, id)
    if not challenge or challenge.termId != term_id or challenge.type != "challenge":
        return APIResponse.fail("挑战不存在", code=4004)
    if not user:
        return APIResponse.fail("该小节尚未完成", code=4003)
    ctx = build_unlock_context(db, user.id, term_id)
    if not challenge_unlocked(ctx, challenge):
        # 无小节归属的老挑战题沿用原提示文案；有归属的提示到具体小节
        key = str((challenge.question or {}).get("sectionKey") or "")
        if not key:
            return APIResponse.fail("基础关卡尚未全部完成", code=4003)
        return APIResponse.fail("该小节尚未完成", code=4003)
    # 与学生列表保持一致：status 按该学生的实时进度给出，
    # 不能直接用 levels.status（那是建关时的默认值，恒为 locked）
    done = challenge.id in ctx["completed_ids"]
    data = challenge.to_dict()
    data["status"] = "completed" if done else "active"
    data["unlocked"] = True
    return APIResponse.ok(data)


@router.post("/api/challenges/submit", summary="提交挑战")
def submit_challenge(background: BackgroundTasks,
                     levelId: str = Body(..., embed=True), type: str = Body(..., embed=True),
                     answer: str = Body(None, embed=True), code: str = Body(None, embed=True),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db),
                     term_id: str = Depends(get_term_id)):
    challenge = db.get(Level, levelId)
    if not challenge or challenge.termId != term_id or challenge.type != "challenge":
        return APIResponse.fail("挑战不存在", code=4004)
    if not user:
        return APIResponse.fail("未登录", code=4010)
    ctx = build_unlock_context(db, user.id, term_id)
    if not challenge_unlocked(ctx, challenge):
        key = str((challenge.question or {}).get("sectionKey") or "")
        return APIResponse.fail("该小节尚未完成" if key else "基础关卡尚未全部完成", code=4003)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    max_score = challenge.score
    question_type = (challenge.question or {}).get("type")
    # 与基础关卡走同一套判定：选择/判断按配置的正确答案自动评分，
    # 代码题交批阅智能体。原先只认「代码长度 > 50 即满分」，
    # 顺带导致挑战里的选择/判断题永远判错。
    correct, score, feedback = _judge(challenge, answer, code)

    progress = _get_or_create_progress(db, user, challenge, term_id, max_score)
    # 与基础关卡一致：尝试次数与得分都在 SQL 层原子更新，避免并发覆盖
    db.execute(
        update(LevelProgress)
        .where(LevelProgress.id == progress.id)
        .values(attempts=LevelProgress.attempts + 1, maxScore=max_score)
    )
    final_score = progress.score
    if correct:
        db.execute(
            update(LevelProgress)
            .where(LevelProgress.id == progress.id)
            .values(status="completed", score=func.max(LevelProgress.score, score),
                    completedAt=datetime.now(timezone.utc))
        )
        final_score = max(progress.score, score)
    else:
        db.execute(
            update(LevelProgress)
            .where(LevelProgress.id == progress.id,
                   LevelProgress.status != "completed")
            .values(status="active")
        )
    db.flush()

    # 巡检统计事件：挑战的尝试同样纳入学情分析
    _record_attempt(db, user, challenge, term_id, answer, code)

    # 代码题挑战：同样生成待批阅记录并挂起后台批阅
    if question_type == "code":
        _schedule_review(background, _create_code_submission(db, user, challenge, code, term_id))

    # 成就徽章实时判定：命中条件立即点亮（失败不影响本次提交）
    unlocked_badges = evaluate_badges(db, user.id, term_id)

    return APIResponse.ok(
        {"score": final_score, "maxScore": max_score, "correct": correct,
         "feedback": feedback, "unlockedBadges": unlocked_badges}
    )
