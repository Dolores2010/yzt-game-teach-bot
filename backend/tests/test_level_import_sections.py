"""Excel 导入「是否为隐藏关卡 / 所属小节」的测试。

验证导入时：
* 普通题按「所属小节」归入小节；
* 隐藏题自动绑定到同一小节的隐藏位置（``question.sectionKey``），
  从而在「该小节完成后解锁」；
* 同名小节复用，不重复创建。
"""
from __future__ import annotations

import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.course import batch_import_level_configs
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.level import Level
from app.db.models.section import Section
from app.db.models.term import Term
from app.db.models.user import User

TERM_ID = "2025-2026-2"


def make_payload(title: str, level_type: str, section: str, answer: str = "A") -> dict:
    return {
        "title": title, "label": title, "category": section, "type": level_type,
        "difficulty": "easy", "status": "locked", "enabled": True, "hints": [],
        "sectionTitle": section,
        "question": {"type": "choice", "title": title, "correctAnswer": answer,
                     "options": [{"label": "对", "value": "A"},
                                 {"label": "错", "value": "B"}]},
    }


class LevelImportSectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def _seed(self, session: Session) -> User:
        session.add(Term(term_id=TERM_ID, academic_year="2025-2026", semester=2,
                         name="测试学期", is_current=1, status="active",
                         created_at="2025-09-01 00:00:00"))
        user = User(id="leader-t", username="leader", realName="组长", role="leader",
                    passwordHash=hash_password("testpass123"), status="active")
        session.add(user)
        session.flush()
        return user

    def test_basic_levels_grouped_by_section(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            resp = batch_import_level_configs(
                payload={"levels": [
                    make_payload("普通1", "basic", "第一小节"),
                    make_payload("普通2", "basic", "第一小节"),
                    make_payload("普通3", "basic", "第二小节"),
                ]},
                db=session, term_id=TERM_ID,
            )
            self.assertEqual(resp.code, 0)

            sections = {s.title: s for s in session.execute(
                select(Section).where(Section.termId == TERM_ID)).scalars().all()}
            self.assertEqual(set(sections), {"第一小节", "第二小节"})
            self.assertEqual(len(sections["第一小节"].levelIds), 2)
            self.assertEqual(len(sections["第二小节"].levelIds), 1)

    def test_hidden_level_bound_to_its_section_key(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            resp = batch_import_level_configs(
                payload={"levels": [
                    make_payload("普通1", "basic", "第一小节"),
                    make_payload("隐藏A", "challenge", "第一小节"),
                    make_payload("隐藏B", "challenge", "第一小节"),
                ]},
                db=session, term_id=TERM_ID,
            )
            self.assertEqual(resp.code, 0)

            section = session.execute(
                select(Section).where(Section.title == "第一小节")).scalars().one()
            # 两道隐藏题都挂在同一个隐藏位置下（一位置多题）
            hidden = session.execute(
                select(Level).where(Level.type == "challenge")).scalars().all()
            self.assertEqual(len(hidden), 2)
            for lv in hidden:
                self.assertEqual((lv.question or {}).get("sectionKey"), section.challengeKey)

    def test_same_section_title_reuses_existing_section(self) -> None:
        with Session(self.engine) as session:
            self._seed(session)
            batch_import_level_configs(
                payload={"levels": [make_payload("普通1", "basic", "第一小节")]},
                db=session, term_id=TERM_ID)
            batch_import_level_configs(
                payload={"levels": [make_payload("普通2", "basic", "第一小节")]},
                db=session, term_id=TERM_ID)

            sections = session.execute(
                select(Section).where(Section.title == "第一小节")).scalars().all()
            self.assertEqual(len(sections), 1, "同名小节应复用，不能重复创建")
            self.assertEqual(len(sections[0].levelIds), 2)

    def test_hidden_level_not_added_to_section_level_ids(self) -> None:
        """levelIds 只装普通题；隐藏题靠 sectionKey 关联，不能混进去。"""
        with Session(self.engine) as session:
            self._seed(session)
            batch_import_level_configs(
                payload={"levels": [
                    make_payload("普通1", "basic", "第一小节"),
                    make_payload("隐藏A", "challenge", "第一小节"),
                ]},
                db=session, term_id=TERM_ID)
            section = session.execute(
                select(Section).where(Section.title == "第一小节")).scalars().one()
            self.assertEqual(len(section.levelIds), 1)


if __name__ == "__main__":
    unittest.main()
