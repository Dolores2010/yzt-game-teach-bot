"""成就徽章自动解锁的单元测试。

内存 SQLite + 直接调用路由/服务函数，沿用仓库既有测试范式
（``test_level_answering`` / ``test_section_unlock``）。重点锁住三件事：
条件判定正确、同一条成就幂等、闯关提交后徽章立刻点亮。
"""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from fastapi import BackgroundTasks
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.level import submit_level
from app.core.security import hash_password
from app.db.badges import BADGE_DEFINITIONS
from app.db.base import Base
from app.db.models.gamification import Badge, UserBadge
from app.db.models.level import Level, LevelAttempt, LevelProgress
from app.db.models.qa import QaRecord
from app.db.models.term import Term
from app.db.models.user import User
from app.services.badge_service import evaluate_badges

TERM_ID = "2025-2026-2"
BASE_TIME = datetime(2026, 3, 1, 9, 0, 0)


def make_session() -> Session:
    """内存库 + 固定徽章定义 + 进行中的当前学期（写操作需通过学期守卫）。"""
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([
        Badge(id=badge_id, name=name, description=description, icon=icon, category=category)
        for badge_id, name, description, icon, category in BADGE_DEFINITIONS
    ])
    session.add(Term(
        term_id=TERM_ID, academic_year="2025-2026", semester=2,
        name="2025-2026学年第二学期", is_current=1, status="active",
        created_at="2025-09-01 00:00:00",
    ))
    session.flush()
    return session


def make_user(user_id: str = "student-badge") -> User:
    return User(id=user_id, username=user_id, realName="徽章测试学生", role="student",
                passwordHash=hash_password("123456"), status="active")


def make_level(level_id: str, *, level_type: str = "basic", difficulty: str = "easy",
               score: int = 10, order: int = 1) -> Level:
    return Level(
        id=level_id, title=f"题{level_id}", label=level_id, category="测试",
        type=level_type, order=order, status="active", difficulty=difficulty,
        score=score, hints=[],
        question={"type": "choice", "title": "请选择", "correctAnswer": "A"},
        unlocked=True, enabled=True, termId=TERM_ID,
    )


def make_progress(user_id: str, level_id: str, *, score: int = 10, max_score: int = 10,
                  attempts: int = 1, completed_at: datetime | None = BASE_TIME) -> LevelProgress:
    return LevelProgress(
        userId=user_id, levelId=level_id, termId=TERM_ID,
        status="completed" if completed_at else "active",
        score=score, maxScore=max_score, attempts=attempts, completedAt=completed_at,
    )


class BadgeServiceTests(unittest.TestCase):
    def test_submit_level_awards_badges_and_is_idempotent(self) -> None:
        session = make_session()
        user = make_user()
        level = make_level("level-1")
        session.add_all([user, level])
        session.flush()

        response = submit_level(
            BackgroundTasks(), levelId=level.id, type="choice", answer="A",
            code=None, user=user, db=session, term_id=TERM_ID,
        )

        unlocked = {badge["id"] for badge in response.data["unlockedBadges"]}
        # 首关通过 + 满分 + 全部基础关（本学期只有这一关）+ 10 分钟内完成 + 全关卡 90%
        self.assertTrue({"b-1", "b-3", "b-9", "b-11", "b-12"} <= unlocked)
        stored = set(session.execute(select(UserBadge.badgeId)).scalars())
        self.assertEqual(stored, unlocked)

        # 重复判定不应重复发奖，也不应返回已解锁的徽章
        self.assertEqual(evaluate_badges(session, user.id, TERM_ID), [])

    def test_challenge_retry_and_all_challenges_badges(self) -> None:
        session = make_session()
        user = make_user()
        challenge = make_level("challenge-1", level_type="challenge",
                               difficulty="extreme", score=30)
        session.add_all([
            user, challenge,
            make_progress(user.id, challenge.id, score=20, max_score=30, attempts=3),
        ])
        session.flush()

        unlocked = {badge["id"] for badge in evaluate_badges(session, user.id, TERM_ID)}

        self.assertTrue({"b-1", "b-4", "b-5", "b-6", "b-10"} <= unlocked)
        self.assertNotIn("b-3", unlocked)  # 20/30 不是满分

    def test_streak_and_qa_badges(self) -> None:
        session = make_session()
        user = make_user()
        rows: list = [user]
        for day in range(7):
            level = make_level(f"level-{day}", order=day)
            rows.append(level)
            rows.append(make_progress(user.id, level.id,
                                      completed_at=BASE_TIME + timedelta(days=day)))
        # 第 8 关未完成：让「连续 7 天」独立成立，但仍不满足 b-9
        rows.append(make_level("level-extra", order=99))
        for index in range(5):
            rows.append(QaRecord(userId=user.id, question=f"问题{index}", answer="回答",
                                 status="auto_answered", termId=TERM_ID,
                                 createdAt=BASE_TIME))
        session.add_all(rows)
        session.flush()

        unlocked = {badge["id"] for badge in evaluate_badges(session, user.id, TERM_ID)}

        self.assertIn("b-2", unlocked)     # 连续 7 天
        self.assertIn("b-7", unlocked)     # 提问 5 次
        self.assertNotIn("b-8", unlocked)  # 未满 14 天
        self.assertNotIn("b-9", unlocked)  # 还有基础关未完成

    def test_fast_badge_requires_completion_within_ten_minutes(self) -> None:
        session = make_session()
        user = make_user()
        level = make_level("level-slow")
        session.add_all([
            user, level,
            make_progress(user.id, level.id, completed_at=BASE_TIME + timedelta(minutes=20)),
            LevelAttempt(userId=user.id, levelId=level.id, termId=TERM_ID,
                         questionType="choice", correct=True, answer="A",
                         createdAt=BASE_TIME),
        ])
        session.flush()

        unlocked = {badge["id"] for badge in evaluate_badges(session, user.id, TERM_ID)}

        self.assertNotIn("b-11", unlocked)

    def test_perfect_badge_requires_all_levels_above_ninety_percent(self) -> None:
        session = make_session()
        user = make_user()
        good = make_level("level-good", score=10)
        weak_progress = make_progress(user.id, "level-weak", score=8)
        session.add_all([
            user, good, make_level("level-weak", order=2),
            make_progress(user.id, good.id), weak_progress,
        ])
        session.flush()

        unlocked = {badge["id"] for badge in evaluate_badges(session, user.id, TERM_ID)}
        self.assertIn("b-9", unlocked)       # 所有基础关已完成
        self.assertNotIn("b-12", unlocked)   # 8/10 未达 90%

        weak_progress.score = 9             # 补到 90% 后应点亮
        session.flush()
        newly = {badge["id"] for badge in evaluate_badges(session, user.id, TERM_ID)}
        self.assertIn("b-12", newly)


if __name__ == "__main__":
    unittest.main()
