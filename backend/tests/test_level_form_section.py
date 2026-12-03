"""单个新建/编辑关卡的「是否为隐藏关卡 + 所属小节」测试。

覆盖组长在关卡配置页手工新建/编辑时的行为：
* 普通题按所属小节进入 ``levelIds``；
* 隐藏题（type=challenge）绑定到该小节的 ``sectionKey``；
* 改小节会从原小节移出，不会残留；
* 不传 sectionTitle 时不动小节归属（保护批量启停等其他调用方）。
"""
from __future__ import annotations

import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.routes.course import (
    create_level_config,
    get_level_configs,
    update_level_config,
)
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.level import Level
from app.db.models.section import Section
from app.db.models.term import Term
from app.db.models.user import User

TERM_ID = "2025-2026-2"


def build_payload(title: str, level_type: str = "basic",
                  section: str | None = "第一小节") -> dict:
    payload = {
        "title": title, "label": title, "category": "测试知识点",
        "type": level_type, "difficulty": "easy", "status": "locked",
        "enabled": True, "hints": [],
        "question": {"type": "choice", "title": title, "correctAnswer": "A",
                     "options": [{"label": "对", "value": "A"},
                                 {"label": "错", "value": "B"}]},
    }
    if section is not None:
        payload["sectionTitle"] = section
    return payload


class SingleLevelSectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine)

    def _session(self) -> Session:
        session = Session(self.engine)
        session.add(Term(term_id=TERM_ID, academic_year="2025-2026", semester=2,
                         name="测试学期", is_current=1, status="active",
                         created_at="2025-09-01 00:00:00"))
        session.add(User(id="leader", username="leader", realName="组长", role="leader",
                         passwordHash=hash_password("testpass123"), status="active"))
        session.flush()
        return session

    def _sections(self, session: Session) -> dict[str, Section]:
        return {s.title: s for s in session.execute(
            select(Section).where(Section.termId == TERM_ID)).scalars().all()}

    # ---------------- 新建 ----------------
    def test_create_basic_level_joins_section(self) -> None:
        with self._session() as session:
            resp = create_level_config(payload=build_payload("普通题", "basic"), db=session,
                                       term_id=TERM_ID)
            self.assertEqual(resp.code, 0)
            level_id = resp.data["id"]

            section = self._sections(session)["第一小节"]
            self.assertIn(level_id, section.levelIds)

    def test_create_hidden_level_binds_section_key(self) -> None:
        with self._session() as session:
            resp = create_level_config(payload=build_payload("隐藏题", "challenge"),
                                       db=session, term_id=TERM_ID)
            self.assertEqual(resp.code, 0)
            self.assertEqual(resp.data["type"], "challenge")

            section = self._sections(session)["第一小节"]
            level = session.get(Level, resp.data["id"])
            self.assertEqual((level.question or {}).get("sectionKey"),
                             section.challengeKey)

    def test_create_reuses_existing_section(self) -> None:
        with self._session() as session:
            create_level_config(payload=build_payload("题1", section="同一节"),
                                db=session, term_id=TERM_ID)
            create_level_config(payload=build_payload("题2", section="同一节"),
                                db=session, term_id=TERM_ID)
            sections = session.execute(
                select(Section).where(Section.title == "同一节")).scalars().all()
            self.assertEqual(len(sections), 1)
            self.assertEqual(len(sections[0].levelIds), 2)

    def test_create_without_section_is_allowed(self) -> None:
        """不选小节时仍可建题（普通题不归属小节，隐藏题只受全局解锁约束）。"""
        with self._session() as session:
            resp = create_level_config(payload=build_payload("游离题", section=""),
                                       db=session, term_id=TERM_ID)
            self.assertEqual(resp.code, 0)
            self.assertEqual(self._sections(session), {})

    # ---------------- 编辑 ----------------
    def test_update_moves_level_between_sections(self) -> None:
        with self._session() as session:
            created = create_level_config(
                payload=build_payload("题", section="甲节"), db=session, term_id=TERM_ID)
            level_id = created.data["id"]

            update_level_config(id=level_id, payload={"sectionTitle": "乙节"},
                                db=session, term_id=TERM_ID)

            sections = self._sections(session)
            self.assertNotIn(level_id, sections["甲节"].levelIds, "应从原小节移除")
            self.assertIn(level_id, sections["乙节"].levelIds, "应加入新小节")

    def test_update_switch_basic_to_hidden_binds_section_key(self) -> None:
        with self._session() as session:
            created = create_level_config(
                payload=build_payload("可转隐藏", "basic", "第一节"), db=session, term_id=TERM_ID)
            level_id = created.data["id"]

            update_level_config(
                id=level_id,
                payload={"type": "challenge", "sectionTitle": "第一节"},
                db=session, term_id=TERM_ID,
            )

            level = session.get(Level, level_id)
            section = self._sections(session)["第一节"]
            self.assertEqual(level.type, "challenge")
            self.assertEqual((level.question or {}).get("sectionKey"),
                             section.challengeKey)
            self.assertNotIn(level_id, section.levelIds, "隐藏题不应留在 levelIds")

    def test_update_switch_hidden_to_basic_clears_section_key(self) -> None:
        with self._session() as session:
            created = create_level_config(
                payload=build_payload("可转普通", "challenge", "第一节"),
                db=session, term_id=TERM_ID)
            level_id = created.data["id"]

            update_level_config(
                id=level_id,
                payload={"type": "basic", "sectionTitle": "第一节"},
                db=session, term_id=TERM_ID,
            )

            level = session.get(Level, level_id)
            self.assertEqual(level.type, "basic")
            self.assertNotIn("sectionKey", level.question or {})
            self.assertIn(level_id, self._sections(session)["第一节"].levelIds)

    def test_update_without_section_title_keeps_membership(self) -> None:
        """批量启停等调用方只传 enabled，不能把小节归属清掉。"""
        with self._session() as session:
            created = create_level_config(
                payload=build_payload("题", section="第一节"), db=session, term_id=TERM_ID)
            level_id = created.data["id"]

            update_level_config(id=level_id, payload={"enabled": False},
                                db=session, term_id=TERM_ID)

            self.assertIn(level_id, self._sections(session)["第一节"].levelIds)

    def test_update_clear_section_removes_membership(self) -> None:
        with self._session() as session:
            created = create_level_config(
                payload=build_payload("题", section="第一节"), db=session, term_id=TERM_ID)
            level_id = created.data["id"]

            update_level_config(id=level_id, payload={"sectionTitle": ""},
                                db=session, term_id=TERM_ID)

            self.assertNotIn(level_id, self._sections(session)["第一节"].levelIds)

    # ---------------- 列表回显 ----------------
    def test_list_returns_section_title(self) -> None:
        with self._session() as session:
            create_level_config(payload=build_payload("普通", "basic", "甲节"),
                                db=session, term_id=TERM_ID)
            create_level_config(payload=build_payload("隐藏", "challenge", "乙节"),
                                db=session, term_id=TERM_ID)

            rows = {r["title"]: r for r in get_level_configs(
                page=1, page_size=50, db=session, term_id=TERM_ID).data["list"]}
            self.assertEqual(rows["普通"]["sectionTitle"], "甲节")
            self.assertEqual(rows["隐藏"]["sectionTitle"], "乙节")


if __name__ == "__main__":
    unittest.main()
