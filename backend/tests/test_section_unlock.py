"""按小节解锁隐藏题 与 一位置多题 的单元测试。

覆盖需求 1~6 与三条约束（存储 / 学期隔离 / 旧数据兼容），并锁住回归红线
a（基础关卡直线推进）、c（双榜口径）、d（提交率分母）。

沿用仓库既有范式：内存 SQLite + ``Base.metadata.create_all`` + 直接调用路由函数。
"""
from __future__ import annotations

import unittest

from fastapi import BackgroundTasks
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.level import (
    get_challenge_detail,
    get_challenge_list,
    get_level_list,
    submit_challenge,
    submit_level,
)
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.level import Level, LevelProgress
from app.db.models.section import Section
from app.db.models.term import Term
from app.db.models.user import User

TERM_ID = "2025-2026-2"
OTHER_TERM_ID = "2026-2027-2"

# 10 道基础题 + 5 个小节（与 scripts/seed_sections.py 的计划一致）
SECTION_PLAN = [
    ("sec-s1", "第一小节", ["level001", "level002"], "s1"),
    ("sec-s2", "第二小节", ["level003", "level004"], "s2"),
    ("sec-s3", "第三小节", ["level005", "level006"], "s3"),
    ("sec-s4", "第四小节", ["level007", "level008", "level009"], "s4"),
    ("sec-s5", "第五小节", ["level010"], "s5"),
]


def make_term(term_id: str = TERM_ID, current: int = 1) -> Term:
    return Term(term_id=term_id, academic_year=term_id[:9].replace("-", ""),
                semester=2, name=f"{term_id} 学期", is_current=current,
                status="active", created_at="2025-09-01 00:00:00")


def make_user(user_id: str = "student-test", role: str = "student") -> User:
    return User(id=user_id, username=user_id, realName="测试学生", role=role,
                passwordHash=hash_password("123456"), status="active")


def make_basic(level_id: str, order: int = 1, enabled: bool = True) -> Level:
    return Level(id=level_id, title=f"题{level_id}", label=level_id, category="基础",
                 type="basic", order=order, status="locked", difficulty="easy", score=10,
                 hints=[], question={"type": "choice", "title": "请选择",
                                     "correctAnswer": "A",
                                     "options": [{"label": "对", "value": "A"},
                                                 {"label": "错", "value": "B"}]},
                 unlocked=True, enabled=enabled, termId=TERM_ID)


def make_challenge(level_id: str, section_key: str, order: int = 1) -> Level:
    return Level(id=level_id, title=f"隐藏{level_id}", label=level_id, category="隐藏",
                 type="challenge", order=order, status="locked", difficulty="hard", score=30,
                 hints=[], question={"type": "choice", "title": "隐藏题",
                                     "correctAnswer": "A", "sectionKey": section_key,
                                     "options": [{"label": "对", "value": "A"},
                                                 {"label": "错", "value": "B"}]},
                 unlocked=False, enabled=True, termId=TERM_ID)


def make_section(sec_id: str, title: str, level_ids: list[str], key: str) -> Section:
    return Section(id=sec_id, termId=TERM_ID, title=title,
                   sortOrder=int(sec_id.replace("sec-s", "")), levelIds=level_ids,
                   challengeKey=key, enabled=True)


def build_world(session: Session) -> tuple[User, list[Level]]:
    """建 10 道基础题、5 个小节、6 道隐藏题（s1 位置放 2 道，验证一位置多题）。"""
    user = make_user()
    basics = [make_basic(f"level{i:03d}", order=i) for i in range(1, 11)]
    challenges = [
        make_challenge("c-s1-a", "s1", order=1),
        make_challenge("c-s1-b", "s1", order=2),
        make_challenge("c-s2", "s2", order=3),
        make_challenge("c-s3", "s3", order=4),
        make_challenge("c-s4", "s4", order=5),
        make_challenge("c-s5", "s5", order=6),
    ]
    sections = [make_section(*plan) for plan in SECTION_PLAN]
    session.add_all([user, make_term(), *basics, *challenges, *sections])
    session.flush()
    return user, basics


def complete(session: Session, user: User, level_ids: list[str], term_id: str = TERM_ID) -> None:
    """直接写 level_progress 标记通关（等价于学生答对）。"""
    for lid in level_ids:
        session.add(LevelProgress(userId=user.id, levelId=lid, termId=term_id,
                                  status="completed", score=10, maxScore=10, attempts=1))
    session.flush()


class SectionUnlockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def _session(self) -> Session:
        return Session(self.engine)

    def _challenges(self, user: User, db: Session) -> dict[str, dict]:
        return {c["id"]: c for c in get_challenge_list(db=db, term_id=TERM_ID,
                                                       user=user).data}

    # ---------------- 需求 1：小节划分 ----------------
    def test_requirement1_ten_levels_grouped_into_five_sections(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            levels = get_level_list(user=user, db=db, term_id=TERM_ID).data
            self.assertEqual(len(levels), 10)
            # 每道基础题都带上所属小节
            self.assertTrue(all(lv["section"] for lv in levels))
            grouped: dict[str, list[str]] = {}
            for lv in levels:
                grouped.setdefault(lv["section"]["id"], []).append(lv["id"])
            self.assertEqual(grouped["sec-s1"], ["level001", "level002"])
            self.assertEqual(grouped["sec-s4"], ["level007", "level008", "level009"])
            self.assertEqual(len(grouped), 5)

    # ---------------- 需求 2：按小节解锁 ----------------
    def test_requirement2_section_completion_unlocks_its_hidden_position(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            # 初始：全部锁定
            items = self._challenges(user, db)
            self.assertFalse(any(c["unlocked"] for c in items.values()))

            complete(db, user, ["level001", "level002"])  # 完成第一小节
            items = self._challenges(user, db)
            self.assertTrue(items["c-s1-a"]["unlocked"])
            self.assertTrue(items["c-s1-b"]["unlocked"])
            # 其它小节仍锁定
            self.assertFalse(items["c-s2"]["unlocked"])
            self.assertFalse(items["c-s5"]["unlocked"])

    def test_requirement2_partial_section_does_not_unlock(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001"])  # 只完成一题
            items = self._challenges(user, db)
            self.assertFalse(items["c-s1-a"]["unlocked"])

    def test_requirement2_disabled_level_not_counted(self) -> None:
        """被组长禁用的关卡不计入小节完成要求，否则学生永远解不开。"""
        with self._session() as db:
            user, basics = build_world(db)
            db.get(Level, "level002").enabled = False
            db.flush()
            complete(db, user, ["level001"])
            items = self._challenges(user, db)
            self.assertTrue(items["c-s1-a"]["unlocked"])

    def test_requirement2_section_without_any_enabled_level_stays_locked(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            for lid in ("level001", "level002"):
                db.get(Level, lid).enabled = False
            db.flush()
            items = self._challenges(user, db)
            self.assertFalse(items["c-s1-a"]["unlocked"])

    # ---------------- 需求 3：兼容全局解锁 ----------------
    def test_requirement3_global_unlock_still_unlocks_everything(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, [f"level{i:03d}" for i in range(1, 11)])
            items = self._challenges(user, db)
            # 全部基础关卡完成 → 所有隐藏位置解锁（含从未开始的小节）
            self.assertTrue(all(c["unlocked"] for c in items.values()))

    def test_requirement3_global_unlock_does_not_require_sections(self) -> None:
        """没有小节配置的老学期：退回纯全局语义，行为与改造前一致。"""
        with self._session() as db:
            user, _ = build_world(db)
            for sec in db.execute(select(Section)).scalars().all():
                db.delete(sec)
            db.flush()
            items = self._challenges(user, db)
            self.assertFalse(any(c["unlocked"] for c in items.values()))
            complete(db, user, [f"level{i:03d}" for i in range(1, 11)])
            items = self._challenges(user, db)
            self.assertTrue(all(c["unlocked"] for c in items.values()))

    # ---------------- 需求 4：可见性通知 ----------------
    def test_requirement4_new_unlock_flag_on_section(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            sections = get_level_list(user=user, db=db, term_id=TERM_ID).data
            self.assertTrue(sections)

            from app.api.routes.level import get_sections
            before = {s["id"]: s for s in get_sections(user=user, db=db, term_id=TERM_ID).data}
            self.assertFalse(before["sec-s1"]["newUnlocked"])

            complete(db, user, ["level001", "level002"])
            after = {s["id"]: s for s in get_sections(user=user, db=db, term_id=TERM_ID).data}
            # 已解锁但未完成隐藏题 → 打「新解锁」
            self.assertTrue(after["sec-s1"]["newUnlocked"])
            self.assertTrue(after["sec-s1"]["completed"])

    def test_requirement4_new_unlock_clears_after_position_finished(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001", "level002", "c-s1-a", "c-s1-b"])
            from app.api.routes.level import get_sections
            data = {s["id"]: s for s in get_sections(user=user, db=db, term_id=TERM_ID).data}
            self.assertFalse(data["sec-s1"]["newUnlocked"])

    # ---------------- 需求 5：不阻断主线 ----------------
    def test_requirement5_skipping_hidden_does_not_block_next_section(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001", "level002"])  # 完成小节 1，但不做隐藏
            levels = {lv["id"]: lv for lv in get_level_list(user=user, db=db, term_id=TERM_ID).data}
            self.assertEqual(levels["level003"]["status"], "active")
            complete(db, user, ["level003", "level004"])
            items = self._challenges(user, db)
            self.assertTrue(items["c-s2"]["unlocked"])
            self.assertFalse(items["c-s1-a"]["status"] == "completed")

    # ---------------- 需求 6：一位置多题 ----------------
    def test_requirement6_multi_question_position_tracks_independently(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001", "level002"])
            items = self._challenges(user, db)
            self.assertEqual(items["c-s1-a"]["positionTotal"], 2)
            self.assertEqual(items["c-s1-a"]["positionCompletedCount"], 0)
            self.assertFalse(items["c-s1-a"]["positionCompleted"])

            complete(db, user, ["c-s1-a"])
            items = self._challenges(user, db)
            self.assertEqual(items["c-s1-a"]["status"], "completed")
            self.assertEqual(items["c-s1-b"]["status"], "active")   # 同位置另一题独立
            self.assertEqual(items["c-s1-b"]["positionCompletedCount"], 1)
            self.assertFalse(items["c-s1-b"]["positionCompleted"])

            complete(db, user, ["c-s1-b"])
            items = self._challenges(user, db)
            self.assertEqual(items["c-s1-a"]["positionCompletedCount"], 2)
            self.assertTrue(items["c-s1-a"]["positionCompleted"])

    # ---------------- 约束：学期隔离 ----------------
    def test_constraint_term_isolation(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            # 另一学期的完成记录不应影响本学期解锁
            complete(db, user, ["level001", "level002"], term_id=OTHER_TERM_ID)
            items = self._challenges(user, db)
            self.assertFalse(items["c-s1-a"]["unlocked"])

    def test_constraint_archived_term_write_rejected(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001", "level002"])
            db.get(Term, TERM_ID).is_current = 0  # 归档
            db.flush()
            resp = submit_challenge(BackgroundTasks(), levelId="c-s1-a", type="choice",
                                    answer="A", code=None, user=user, db=db,
                                    term_id=TERM_ID)
            self.assertEqual(resp.code, 4003)

    def test_constraint_challenge_blocked_before_section_completed(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            resp = submit_challenge(BackgroundTasks(), levelId="c-s1-a", type="choice",
                                    answer="A", code=None, user=user, db=db,
                                    term_id=TERM_ID)
            self.assertEqual(resp.code, 4003)
            self.assertIn("小节", resp.msg)

    def test_constraint_challenge_detail_after_section_completed(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001", "level002"])
            resp = get_challenge_detail(id="c-s1-a", db=db, user=user, term_id=TERM_ID)
            self.assertEqual(resp.code, 0)

    # ---------------- 回归红线 a：直线推进不受小节影响 ----------------
    def test_redline_a_linear_progression_unchanged(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            levels = {lv["id"]: lv["status"]
                      for lv in get_level_list(user=user, db=db, term_id=TERM_ID).data}
            self.assertEqual(levels["level001"], "active")
            self.assertEqual(levels["level002"], "locked")
            complete(db, user, ["level001"])
            levels = {lv["id"]: lv["status"]
                      for lv in get_level_list(user=user, db=db, term_id=TERM_ID).data}
            self.assertEqual(levels["level001"], "completed")
            self.assertEqual(levels["level002"], "active")
            self.assertEqual(levels["level003"], "locked")

    # ---------------- 回归红线 c：双榜口径不变 ----------------
    def test_redline_c_hidden_questions_never_enter_basic_ranking(self) -> None:
        """隐藏题不得混入基础榜；两榜各自只统计对应 type。"""
        from app.api.routes.gamification import get_rankings
        with self._session() as db:
            user, _ = build_world(db)
            complete(db, user, ["level001", "c-s1-a"])
            basic = get_rankings(type="basic", db=db, term_id=TERM_ID).data
            challenge = get_rankings(type="challenge", db=db, term_id=TERM_ID).data
            self.assertEqual(basic["items"][0]["levelCompleted"], 1)      # 仅 level001
            self.assertEqual(challenge["items"][0]["levelCompleted"], 1)  # 仅 c-s1-a
            self.assertEqual(basic["items"][0]["score"], 10)
            self.assertEqual(challenge["items"][0]["score"], 10)

    # ---------------- 回归红线 d：提交率分母仍是普通基础关卡 ----------------
    def test_redline_d_submit_stats_denominator_excludes_challenges(self) -> None:
        """提交率统计只应列出基础关卡；隐藏题不得进入分母。"""
        from app.api.routes.dashboard import get_submit_stats
        with self._session() as db:
            user, basics = build_world(db)
            leader = make_user("leader-test", role="leader")
            db.add(leader)
            db.flush()
            resp = get_submit_stats(classId=None, db=db, term_id=TERM_ID, user=leader)
            self.assertEqual(resp.code, 0)
            listed = [item["assignmentId"] for item in resp.data]
            self.assertEqual(listed, [b.id for b in basics])
            self.assertFalse(any(lid.startswith("c-") for lid in listed))

    # ---------------- 端到端：学生答对触发解锁 ----------------
    def test_submit_level_through_api_unlocks_position(self) -> None:
        with self._session() as db:
            user, _ = build_world(db)
            for lid in ("level001", "level002"):
                resp = submit_level(BackgroundTasks(), levelId=lid, type="choice",
                                    answer="A", code=None, user=user, db=db,
                                    term_id=TERM_ID)
                self.assertTrue(resp.data["correct"])
            items = self._challenges(user, db)
            self.assertTrue(items["c-s1-a"]["unlocked"])
            self.assertFalse(items["c-s2"]["unlocked"])


if __name__ == "__main__":
    unittest.main()
