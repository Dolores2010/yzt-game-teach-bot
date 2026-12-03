"""成就徽章自动解锁。

徽章条件全部按学期内的学习数据实时判定，判定成立即幂等写入 ``user_badges``。
历史实现只有教师手动「授予」会写这张表，学生完成关卡后徽章永远不亮；本模块
提供 :func:`evaluate_badges`，由四个入口调用：

- 基础关卡 / 隐藏挑战提交成功后（``api/routes/level.py``）
- 代码题批阅回写分数后（``services/grading_agent.py:sync_progress_score``）
- 课堂小助手提问落库后（``services/rag_service.py:_safe_save``）
- 学生打开徽章中心读取列表时（``api/routes/gamification.py:get_badges``，
  仅当前可写学期——既能补发存量学生的成就，又不写归档学期）

设计原则：

- **只读判定**：条件来自现有数据（``level_progress`` / ``level_attempts`` /
  ``qa_records``），不新增状态列，存量学生无需迁移即可补发。
- **幂等**：已解锁的不重复插入；并发插入撞唯一键时静默跳过。
- **附加奖励不拖垮主链路**：判定或写入失败只记日志并返回空列表，绝不让
  一次正常的闯关提交因徽章问题失败。
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.badges import BADGE_DEFINITIONS
from app.db.models.gamification import UserBadge
from app.db.models.level import Level, LevelAttempt, LevelProgress
from app.db.models.qa import QaRecord

logger = logging.getLogger("yzt")

# 徽章 id（与 app/db/badges.py 的定义一一对应）
FIRST_LEVEL = "b-1"
STREAK_7 = "b-2"
FULL_SCORE = "b-3"
RETRY_3 = "b-4"
FIRST_CHALLENGE = "b-5"
EXTREME_CHALLENGE = "b-6"
ASK_5 = "b-7"
STREAK_14 = "b-8"
ALL_BASIC = "b-9"
ALL_CHALLENGES = "b-10"
FAST_LEVEL = "b-11"
PERFECT = "b-12"

#: b-11「10 分钟内完成」的时间窗
_SPEED_WINDOW = timedelta(minutes=10)
#: b-7「课堂小助手提问 5 次」
_ASK_TARGET = 5
_STREAK_TARGET = 7
_STREAK_LONG_TARGET = 14
#: b-12「90 分以上」按得分率折算——关卡满分为 10/20/30 分，
#: 原始分永远到不了 90，只有按 maxScore 的比例理解才成立。
_PERFECT_RATIO = 0.9

_BADGE_NAMES = {badge_id: name for badge_id, name, *_ in BADGE_DEFINITIONS}


def evaluate_badges(db: Session, user_id: str | None, term_id: str | None) -> list[dict]:
    """判定并有选择地写入学生本学期的成就徽章。

    返回**本次新解锁**的徽章 ``[{"id", "name"}]``，供调用方回传前端做提示。
    已解锁的不会重复返回；判定失败的返回空列表（徽章是附加奖励，不能阻断主链路）。
    """
    if not user_id or not term_id:
        return []
    try:
        conditions = _conditions(db, user_id, term_id)
    except Exception:  # 判定异常不能影响闯关提交等主流程
        logger.exception("徽章条件计算失败（user=%s term=%s）", user_id, term_id)
        return []

    existing = set(db.execute(
        select(UserBadge.badgeId).where(
            UserBadge.userId == user_id, UserBadge.termId == term_id,
        )
    ).scalars())

    newly: list[dict] = []
    for badge_id, unlocked in conditions.items():
        if not unlocked or badge_id in existing:
            continue
        try:
            with db.begin_nested():  # 并发撞唯一键只回滚这一条
                db.add(UserBadge(userId=user_id, badgeId=badge_id, termId=term_id))
                db.flush()
        except IntegrityError:
            continue
        except Exception:
            logger.exception("徽章 %s 写入失败（user=%s term=%s）",
                             badge_id, user_id, term_id)
            continue
        newly.append({"id": badge_id, "name": _BADGE_NAMES.get(badge_id, badge_id)})
    return newly


def _conditions(db: Session, user_id: str, term_id: str) -> dict[str, bool]:
    """按当前学习数据计算每个徽章是否应当点亮（纯读）。"""
    levels = list(db.execute(
        select(Level).where(Level.termId == term_id)
    ).scalars())
    level_by_id = {level.id: level for level in levels}
    enabled = [level for level in levels if level.enabled]
    basic_ids = {level.id for level in enabled if level.type == "basic"}
    challenge_ids = {level.id for level in enabled if level.type == "challenge"}

    progresses = list(db.execute(
        select(LevelProgress).where(
            LevelProgress.userId == user_id, LevelProgress.termId == term_id,
        )
    ).scalars())
    completed = [p for p in progresses if p.status == "completed"]
    completed_ids = {p.levelId for p in completed}

    ask_count = db.scalar(
        select(func.count()).select_from(QaRecord).where(
            QaRecord.userId == user_id, QaRecord.termId == term_id,
        )
    ) or 0

    first_attempt_at = dict(db.execute(
        select(LevelAttempt.levelId, func.min(LevelAttempt.createdAt)).where(
            LevelAttempt.userId == user_id, LevelAttempt.termId == term_id,
        ).group_by(LevelAttempt.levelId)
    ).all())

    completed_challenges = [
        level_by_id[p.levelId] for p in completed
        if p.levelId in level_by_id and level_by_id[p.levelId].type == "challenge"
    ]
    # b-12 只看本学期启用的关卡；已完成的其它学期/已禁用关卡不参与判定
    target_ids = basic_ids | challenge_ids
    completed_by_id = {p.levelId: p for p in completed}

    return {
        FIRST_LEVEL: bool(completed),
        STREAK_7: _longest_daily_streak(completed) >= _STREAK_TARGET,
        FULL_SCORE: any(p.maxScore and p.score >= p.maxScore for p in completed),
        RETRY_3: any((p.attempts or 0) >= 3 for p in progresses),
        FIRST_CHALLENGE: bool(completed_challenges),
        EXTREME_CHALLENGE: any(lv.difficulty == "extreme" for lv in completed_challenges),
        ASK_5: ask_count >= _ASK_TARGET,
        STREAK_14: _longest_daily_streak(completed) >= _STREAK_LONG_TARGET,
        ALL_BASIC: bool(basic_ids) and basic_ids <= completed_ids,
        ALL_CHALLENGES: bool(challenge_ids) and challenge_ids <= completed_ids,
        FAST_LEVEL: any(_completed_within_window(p, first_attempt_at) for p in completed),
        PERFECT: bool(target_ids)
        and target_ids <= completed_ids
        and all(_ratio_ok(completed_by_id.get(level_id)) for level_id in target_ids),
    }


def _longest_daily_streak(progresses: Iterable[LevelProgress]) -> int:
    """最长「连续自然日都有完成记录」的天数。

    以 ``completedAt`` 的日期去重；同日多次完成只算一天。时间统一为 UTC，
    按日期比较即可，不做时区换算。
    """
    days: list[date] = sorted({p.completedAt.date() for p in progresses if p.completedAt})
    best = current = 0
    previous: date | None = None
    for day in days:
        current = current + 1 if previous and (day - previous).days == 1 else 1
        best = max(best, current)
        previous = day
    return best


def _completed_within_window(progress: LevelProgress,
                             first_attempt_at: dict[str, datetime]) -> bool:
    """关卡是否在首次尝试后 10 分钟内完成。

    有闯关事件时用「最早尝试 → 完成」的时长；存量数据没有事件表记录时，
    退化为「首次即通过」（``attempts <= 1``）——这是唯一能证明足够快的信号，
    多轮尝试但缺时间戳的一律不授予。
    """
    if not progress.completedAt:
        return False
    started = first_attempt_at.get(progress.levelId)
    if started is None:
        return (progress.attempts or 0) <= 1
    try:
        return progress.completedAt - started <= _SPEED_WINDOW
    except TypeError:  # 时区感知/朴素时间混用时不冒险授予
        return False


def _ratio_ok(progress: LevelProgress | None) -> bool:
    """该关卡得分是否达到满分的 90%（b-12 口径）。"""
    if progress is None or progress.status != "completed" or not progress.maxScore:
        return False
    return progress.score / progress.maxScore >= _PERFECT_RATIO
