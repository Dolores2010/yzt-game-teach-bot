from __future__ import annotations

import unittest

from fastapi import BackgroundTasks
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.level import _judge, get_level_list, submit_level
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.level import Level, LevelProgress
from app.db.models.term import Term
from app.db.models.user import User

# Test data is created explicitly and scoped to a single term.
TERM_ID = "2025-2026-2"


def make_current_term() -> Term:
    """写操作需通过 term_write_guard，测试库里必须有一个进行中的当前学期。"""
    return Term(
        term_id=TERM_ID,
        academic_year="2025-2026",
        semester=2,
        name="2025-2026学年第二学期",
        is_current=1,
        status="active",
        created_at="2025-09-01 00:00:00",
    )


def make_level(question: dict, score: int = 10) -> Level:
    return Level(
        id="test-level",
        title="测试关卡",
        label="测试题",
        category="测试",
        type="basic",
        order=1,
        status="active",
        difficulty="easy",
        score=score,
        hints=[],
        question=question,
        unlocked=True,
        enabled=True,
        termId=TERM_ID,
    )


class LevelAnsweringTests(unittest.TestCase):
    def test_empty_curriculum_stays_empty(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            user = User(id="student-test", username="student-test",
                        realName="测试学生", role="student",
                        passwordHash=hash_password("123456"), status="active")
            session.add_all([user, make_current_term()])
            session.flush()
            self.assertEqual(get_level_list(user=user, db=session, term_id=TERM_ID).data, [])

    def test_completing_first_level_unlocks_second_level(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            user = User(
                id="student-test",
                username="student-test",
                realName="测试学生",
                role="student",
                passwordHash=hash_password("123456"),
                status="active",
            )
            first = make_level({"type": "choice", "title": "第一题", "correctAnswer": "A"})
            first.id = "level-1"
            first.order = 1
            second = make_level({"type": "choice", "title": "第二题", "correctAnswer": "B"})
            second.id = "level-2"
            second.order = 2
            second.status = "locked"
            progress = LevelProgress(
                userId=user.id,
                levelId=first.id,
                status="completed",
                score=10,
                maxScore=10,
                attempts=1,
                termId=TERM_ID,
            )
            session.add_all([user, first, second, progress])
            session.flush()

            response = get_level_list(user=user, db=session, term_id=TERM_ID)

            self.assertEqual(
                [(level["id"], level["status"]) for level in response.data],
                [("level-1", "completed"), ("level-2", "active")],
            )

    def test_choice_answer_is_scored_from_question_config(self) -> None:
        level = make_level(
            {
                "type": "choice",
                "title": "请选择",
                "correctAnswer": "B",
                "options": [
                    {"label": "错误项", "value": "A"},
                    {"label": "正确项", "value": "B"},
                ],
            },
            score=20,
        )

        self.assertEqual(_judge(level, "B", None)[:2], (True, 20))
        self.assertEqual(_judge(level, "A", None)[:2], (False, 0))

    def test_true_false_answer_is_scored_from_question_config(self) -> None:
        level = make_level(
            {"type": "true-false", "title": "判断", "correctAnswer": "false"}
        )

        self.assertEqual(_judge(level, "false", None)[:2], (True, 10))
        self.assertEqual(_judge(level, "true", None)[:2], (False, 0))

    def test_missing_answer_key_returns_configuration_feedback(self) -> None:
        level = make_level({"type": "choice", "title": "未配置"})

        correct, score, feedback = _judge(level, "A", None)

        self.assertFalse(correct)
        self.assertEqual(score, 0)
        self.assertIn("未配置正确答案", feedback)

    def test_student_serialization_does_not_expose_answer_key(self) -> None:
        level = make_level(
            {"type": "choice", "title": "请选择", "correctAnswer": "A"}
        )

        self.assertNotIn("correctAnswer", level.to_dict()["question"])
        self.assertEqual(
            level.to_dict(include_answer=True)["question"]["correctAnswer"], "A"
        )

    def test_submit_level_persists_a_correct_answer(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            user = User(
                id="student-test",
                username="student-test",
                realName="测试学生",
                role="student",
                passwordHash=hash_password("123456"),
                status="active",
            )
            level = make_level(
                {
                    "type": "choice",
                    "title": "请选择",
                    "correctAnswer": "B",
                    "options": [
                        {"label": "错误项", "value": "A"},
                        {"label": "正确项", "value": "B"},
                    ],
                },
                score=20,
            )
            session.add_all([user, level, make_current_term()])
            session.flush()

            response = submit_level(
                BackgroundTasks(),
                levelId=level.id,
                type="choice",
                answer="B",
                code=None,
                user=user,
                db=session,
                term_id=TERM_ID,
            )

            progress = session.execute(select(LevelProgress)).scalar_one()
            self.assertTrue(response.data["correct"])
            self.assertEqual(response.data["score"], 20)
            self.assertEqual(progress.status, "completed")
            self.assertEqual(progress.attempts, 1)

    def test_wrong_retry_does_not_revoke_completed_progress(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            user = User(
                id="student-test",
                username="student-test",
                realName="测试学生",
                role="student",
                passwordHash=hash_password("123456"),
                status="active",
            )
            level = make_level(
                {"type": "choice", "title": "请选择", "correctAnswer": "B"},
                score=20,
            )
            progress = LevelProgress(
                userId=user.id,
                levelId=level.id,
                status="completed",
                score=20,
                maxScore=20,
                attempts=1,
                termId=TERM_ID,
            )
            session.add_all([user, level, progress, make_current_term()])
            session.flush()

            response = submit_level(
                BackgroundTasks(),
                levelId=level.id,
                type="choice",
                answer="A",
                code=None,
                user=user,
                db=session,
                term_id=TERM_ID,
            )

            self.assertFalse(response.data["correct"])
            self.assertEqual(progress.status, "completed")
            self.assertEqual(progress.score, 20)
            self.assertEqual(progress.attempts, 2)


if __name__ == "__main__":
    unittest.main()
