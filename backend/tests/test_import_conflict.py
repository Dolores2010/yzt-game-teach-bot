"""批量导入「同名关卡」冲突策略测试（skip / overwrite / create）。

「同名」按 ``(title, type)`` 且仅限本学期。
"""
from __future__ import annotations

import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.course import batch_import_level_configs
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.level import Level, LevelProgress
from app.db.models.term import Term
from app.db.models.user import User

TERM_ID = "2025-2026-2"


def payload_of(title: str, level_type: str = "basic", answer: str = "A",
               section: str = "第一小节") -> dict:
    return {
        "title": title, "label": title, "category": section, "type": level_type,
        "difficulty": "easy", "status": "locked", "enabled": True, "hints": [],
        "sectionTitle": section,
        "question": {"type": "choice", "title": title, "correctAnswer": answer,
                     "options": [{"label": "对", "value": "A"},
                                 {"label": "错", "value": "B"}]},
    }


class ImportConflictTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def _seed(self, session: Session) -> User:
        session.add(Term(term_id=TERM_ID, academic_year="2025-2026", semester=2,
                         name="测试学期", is_current=1, status="active",
                         created_at="2025-09-01 00:00:00"))
        user = User(id="u1", username="stu", realName="学生", role="student",
                    passwordHash=hash_password("123456"), status="active")
        session.add(user)
        session.flush()
        return user

    def _import(self, session: Session, levels: list[dict], on_conflict: str) -> dict:
        resp = batch_import_level_configs(
            payload={"levels": levels, "onConflict": on_conflict},
            db=session, term_id=TERM_ID,
        )
        self.assertEqual(resp.code, 0, resp.msg)
        return resp.data

    def test_skip_keeps_existing_and_creates_nothing(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            self._import(session, [payload_of("同名题")], "create")
            data = self._import(session, [payload_of("同名题")], "skip")

            self.assertEqual(data["skipped"], 1)
            self.assertEqual(data["created"], 0)
            count = len(session.execute(select(Level)).scalars().all())
            self.assertEqual(count, 1, "跳过时不应新增关卡")

    def test_skip_still_creates_non_duplicates(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            self._import(session, [payload_of("旧题")], "create")
            data = self._import(session, [payload_of("旧题"), payload_of("新题")], "skip")
            self.assertEqual(data["skipped"], 1)
            self.assertEqual(data["created"], 1)
            titles = {lv.title for lv in session.execute(select(Level)).scalars().all()}
            self.assertEqual(titles, {"旧题", "新题"})

    def test_overwrite_updates_in_place_and_keeps_id(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            self._import(session, [payload_of("同名题", answer="A")], "create")
            original = session.execute(select(Level)).scalars().one()
            original_id = original.id

            data = self._import(session, [payload_of("同名题", answer="B")], "overwrite")

            self.assertEqual(data["updated"], 1)
            self.assertEqual(data["created"], 0)
            rows = session.execute(select(Level)).scalars().all()
            self.assertEqual(len(rows), 1, "覆盖不应新增记录")
            self.assertEqual(rows[0].id, original_id, "必须保留原 id（进度/小节外键依赖它）")
            self.assertEqual(rows[0].question["correctAnswer"], "B")

    def test_overwrite_preserves_existing_progress(self) -> None:
        """覆盖内容不能把学生的闯关进度冲掉。"""
        with Session(self.engine) as session:
            user = self._seed(session)
            self._import(session, [payload_of("同名题")], "create")
            level = session.execute(select(Level)).scalars().one()
            session.add(LevelProgress(userId=user.id, levelId=level.id, termId=TERM_ID,
                                      status="completed", score=10, maxScore=10,
                                      attempts=1))
            session.flush()

            self._import(session, [payload_of("同名题", answer="B")], "overwrite")

            progress = session.execute(select(LevelProgress)).scalars().one()
            self.assertEqual(progress.status, "completed")
            self.assertEqual(progress.score, 10)

    def test_create_policy_still_duplicates(self) -> None:
        """create 保持旧行为：同名也新建（向后兼容）。"""
        with Session(self.engine) as session:
            self._seed(session)
            self._import(session, [payload_of("同名题")], "create")
            data = self._import(session, [payload_of("同名题")], "create")
            self.assertEqual(data["created"], 1)
            self.assertEqual(len(session.execute(select(Level)).scalars().all()), 2)

    def test_same_title_different_type_is_not_conflict(self) -> None:
        """同名但一个是基础题、一个是隐藏题，不算冲突。"""
        with Session(self.engine) as session:
            self._seed(session)
            self._import(session, [payload_of("同名题", "basic")], "create")
            data = self._import(session, [payload_of("同名题", "challenge")], "skip")
            self.assertEqual(data["skipped"], 0)
            self.assertEqual(data["created"], 1)

    def test_invalid_on_conflict_rejected(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            resp = batch_import_level_configs(
                payload={"levels": [payload_of("题")], "onConflict": "bogus"},
                db=session, term_id=TERM_ID,
            )
            self.assertEqual(resp.code, 4000)

    def test_default_policy_is_create(self) -> None:
        """不传 onConflict 时保持旧行为，避免既有调用方语义突变。"""
        with Session(self.engine) as session:
            self._seed(session)
            resp = batch_import_level_configs(
                payload={"levels": [payload_of("题")]}, db=session, term_id=TERM_ID)
            self.assertEqual(resp.code, 0)
            resp2 = batch_import_level_configs(
                payload={"levels": [payload_of("题")]}, db=session, term_id=TERM_ID)
            self.assertEqual(resp2.data["created"], 1)


if __name__ == "__main__":
    unittest.main()
