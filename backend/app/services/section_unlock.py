"""小节与隐藏题解锁的运行时计算（纯函数 + 只读查询，无副作用）。

解锁语义（两套条件**取并集、只放宽不收窄**）：

1. **按小节**：学生完成某小节内全部「启用的普通题」后，该小节的隐藏位置解锁。
2. **全局**：全部启用的基础关卡都完成时，所有隐藏位置解锁——即原有的
   ``_challenges_unlocked`` 语义，必须原样保留，避免「已做完全部基础题的学生
   反而看到锁定」。

这些状态全部**不落库**：小节归库存 ``sections`` 表，隐藏题归属存
``Level.question["sectionKey"]``，完成状态一律实时读 ``level_progress``。
好处是存量数据无需迁移、无需回填，打开即算对。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.level import Level, LevelProgress
from app.db.models.section import Section

#: Excel / 前端展示用的小节摘要里，状态取值
SECTION_STATUS_LOCKED = "locked"
SECTION_STATUS_ACTIVE = "active"
SECTION_STATUS_COMPLETED = "completed"


def completed_level_ids(db: Session, user_id: str, term_id: str) -> set[str]:
    """学生在某学期已完成（status=completed）的关卡 id 集合。"""
    return set(db.execute(
        select(LevelProgress.levelId).where(
            LevelProgress.userId == user_id,
            LevelProgress.termId == term_id,
            LevelProgress.status == "completed",
        )
    ).scalars().all())


def load_sections(db: Session, term_id: str) -> list[Section]:
    """读取某学期启用的小节，按小节顺序返回。"""
    return list(db.execute(
        select(Section)
        .where(Section.termId == term_id, Section.enabled.is_(True))
        .order_by(Section.sortOrder, Section.id)
    ).scalars().all())


def efficient_basic_levels(db: Session, term_id: str) -> list[Level]:
    """某学期全部「启用的」基础关卡，按 (order, id) 稳定排序。

    次级排序 ``Level.id`` 是必须的：存量数据 ``order`` 全为 0，只按 ``order``
    排序时返回顺序取决于行扫描，题目一增删就可能变。
    """
    return list(db.execute(
        select(Level)
        .where(Level.type == "basic", Level.enabled.is_(True), Level.termId == term_id)
        .order_by(Level.order, Level.id)
    ).scalars().all())


def global_unlock(db: Session, user_id: str | None, term_id: str) -> bool:
    """全局解锁：全部启用的基础关卡都已完成（原有 ``_challenges_unlocked`` 语义）。"""
    if not user_id:
        return False
    basic_levels = efficient_basic_levels(db, term_id)
    if not basic_levels:
        return False
    completed = completed_level_ids(db, user_id, term_id)
    return all(lv.id in completed for lv in basic_levels)


def section_required_level_ids(section: Section, enabled_basic_ids: set[str]) -> list[str]:
    """小节内计入完成要求的普通题：只保留本学期**启用**的基础关卡。

    被组长禁用 / 已删除 / 属于别的学期的关卡一律剔除，否则学生永远解不开。
    """
    return [lid for lid in (section.levelIds or []) if lid in enabled_basic_ids]


def section_completed(section: Section, enabled_basic_ids: set[str],
                      completed_ids: set[str]) -> bool:
    """小节是否已完成：节内全部启用普通题均已完成。

    节内一道启用题都没有时返回 False（视为未完成），避免「空小节白送解锁」。
    """
    required = section_required_level_ids(section, enabled_basic_ids)
    if not required:
        return False
    return all(lid in completed_ids for lid in required)


def build_unlock_context(db: Session, user_id: str | None, term_id: str) -> dict:
    """一次性算好解锁所需的全部中间量，供路由复用（避免 N 次查询）。

    返回 ``{"sections", "enabled_basic_ids", "completed_ids", "global_unlocked",
    "section_done"}``；``section_done`` 为 ``sectionId -> bool``。
    """
    basic_levels = efficient_basic_levels(db, term_id)
    enabled_basic_ids = {lv.id for lv in basic_levels}
    completed_ids = completed_level_ids(db, user_id, term_id) if user_id else set()
    sections = load_sections(db, term_id)
    challenges = load_challenges(db, term_id)

    section_done = {
        s.id: section_completed(s, enabled_basic_ids, completed_ids) for s in sections
    }
    return {
        "sections": sections,
        "challenges": challenges,
        "enabled_basic_ids": enabled_basic_ids,
        "completed_ids": completed_ids,
        "global_unlocked": bool(user_id and basic_levels
                                and all(lv.id in completed_ids for lv in basic_levels)),
        "section_done": section_done,
    }


def section_summaries(ctx: dict) -> list[dict]:
    """把解锁上下文转成前端可直接渲染的小节摘要列表。

    ``newUnlocked`` = 本节普通题已全部完成（隐藏位置已解锁）但位置内的题还没做完，
    前端据此在关卡列表的小节条目上打「新解锁」标识。
    """
    sections: list[Section] = ctx["sections"]
    done_map: dict[str, bool] = ctx["section_done"]
    summaries = []
    for sec in sections:
        done = done_map.get(sec.id, False)
        summaries.append(sec.to_dict(
            completed=done,
            status=SECTION_STATUS_COMPLETED if done else SECTION_STATUS_ACTIVE,
            unlocked=done,
            newUnlocked=done and not _position_finished(ctx, sec),
        ))
    return summaries


def challenge_unlocked(ctx: dict, challenge: Level) -> bool:
    """单道隐藏题是否解锁：所属小节完成 **或** 全局解锁（并集）。"""
    if ctx["global_unlocked"]:
        return True
    key = str((challenge.question or {}).get("sectionKey") or "")
    if not key:
        # 没有更小节归属的老挑战题：只认全局解锁（与改造前行为一致）
        return False
    return any(sec.challengeKey == key and done
               for sec, done in ((s, ctx["section_done"].get(s.id, False))
                                 for s in ctx["sections"]))


def position_challenges(sections: list[Section], challenges: list[Level],
                        challenge_key: str) -> list[Level]:
    """某隐藏位置下的全部启用隐藏题。"""
    return [c for c in challenges
            if str((c.question or {}).get("sectionKey") or "") == challenge_key]


def _position_finished(ctx: dict, section: Section) -> bool:
    """隐藏位置是否已全部完成（用于决定是否还打「新解锁」标识）。

    未完成 = 解锁了但还有题没做，正是需要提醒学生的状态。
    """
    key = section.challengeKey or ""
    if not key:
        return True
    completed_ids: set[str] = ctx["completed_ids"]
    items = position_challenges(ctx["sections"], ctx.get("challenges") or [], key)
    if not items:
        return True
    return all(c.id in completed_ids for c in items)


def load_challenges(db: Session, term_id: str) -> list[Level]:
    """某学期全部启用的隐藏题（按 order, id 稳定排序）。"""
    return list(db.execute(
        select(Level)
        .where(Level.type == "challenge", Level.enabled.is_(True), Level.termId == term_id)
        .order_by(Level.order, Level.id)
    ).scalars().all())
