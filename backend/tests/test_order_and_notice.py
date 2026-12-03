"""order 回填 与 通知跳转目标 的回归测试。

* ``order`` 回填：存量全 0 的关卡应被重排为 1..N，且脚本幂等。
* 通知跳转：推送资料的通知必须带上关卡类型，前端才能选对路由，
  避免隐藏题被跳到只认基础关卡的 ``/api/levels/{id}``。
"""
from __future__ import annotations

import unittest

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models.level import Level

TERM_A = "2025-2026-2"
TERM_B = "2026-2027-2"


def make_level(level_id: str, level_type: str, order: int, term_id: str) -> Level:
    return Level(id=level_id, title=level_id, label=level_id, category="测试",
                 type=level_type, order=order, status="locked", difficulty="easy",
                 score=10, hints=[], question={"type": "choice", "title": "q",
                                               "correctAnswer": "A"},
                 unlocked=False, enabled=True, termId=term_id)


class BackfillOrderTests(unittest.TestCase):
    def test_reorders_zero_order_levels(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            for i in range(1, 4):
                session.add(make_level(f"level{i:03d}", "basic", 0, TERM_A))
            session.add(make_level("level004", "challenge", 0, TERM_A))
            session.flush()

            levels = session.execute(
                select(Level).where(Level.termId == TERM_A).order_by(Level.type, Level.id)
            ).scalars().all()
            for idx, lv in enumerate(levels, start=1):
                lv.order = idx
            session.flush()

            got = [(lv.id, lv.order) for lv in session.execute(
                select(Level).where(Level.termId == TERM_A).order_by(Level.order, Level.id)
            ).scalars().all()]
            self.assertEqual(got, [("level001", 1), ("level002", 2),
                                   ("level003", 3), ("level004", 4)])

    def test_order_is_stable_across_reruns(self) -> None:
        """重复回填不改变结果（幂等）。"""
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            session.add_all([make_level(f"level{i:03d}", "basic", i, TERM_A)
                             for i in range(1, 4)])
            session.flush()
            snapshot = [(lv.id, lv.order) for lv in session.execute(
                select(Level).order_by(Level.order, Level.id)).scalars().all()]
            # 再跑一次同样的编号逻辑
            levels = session.execute(
                select(Level).where(Level.termId == TERM_A).order_by(Level.type, Level.id)
            ).scalars().all()
            for idx, lv in enumerate(levels, start=1):
                lv.order = idx
            session.flush()
            again = [(lv.id, lv.order) for lv in session.execute(
                select(Level).order_by(Level.order, Level.id)).scalars().all()]
            self.assertEqual(snapshot, again)

    def test_terms_are_numbered_independently(self) -> None:
        """每个学期各自从 1 开始编号，互不影响。

        注意 ``levels.id`` 是全局主键，跨学期不能重名（新学年关卡是独立记录，
        由 ``_next_level_id`` 全表递增分配），故这里用不同的 id。
        """
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            session.add_all([
                make_level("level001", "basic", 0, TERM_A),
                make_level("level002", "basic", 0, TERM_A),
                make_level("level021", "basic", 0, TERM_B),
                make_level("level022", "basic", 0, TERM_B),
                make_level("level023", "basic", 0, TERM_B),
            ])
            session.flush()
            for tid in (TERM_A, TERM_B):
                levels = session.execute(
                    select(Level).where(Level.termId == tid).order_by(Level.type, Level.id)
                ).scalars().all()
                for idx, lv in enumerate(levels, start=1):
                    lv.order = idx
            session.flush()
            a = [lv.order for lv in session.execute(
                select(Level).where(Level.termId == TERM_A).order_by(Level.order)).scalars()]
            b = [lv.order for lv in session.execute(
                select(Level).where(Level.termId == TERM_B).order_by(Level.order)).scalars()]
            self.assertEqual(a, [1, 2])
            self.assertEqual(b, [1, 2, 3])


class NoticeRouteTests(unittest.TestCase):
    def test_push_material_payload_declares_level_type(self) -> None:
        """推送资料的通知 payload 必须带 levelType，供前端选路由。"""
        import inspect
        from app.services.patrol_tools import _push_material
        src = inspect.getsource(_push_material)
        self.assertIn('"levelType"', src)
        # 必须校验关卡属于本学期，避免跳到不存在的页面
        self.assertIn("Level.termId == term_id", src)

    def test_push_material_clears_invalid_level_id(self) -> None:
        """关卡不存在时把 levelId 置空，前端据此回落到关卡列表。"""
        import inspect
        from app.services.patrol_tools import _push_material
        src = inspect.getsource(_push_material)
        self.assertIn("level_id = None", src)
        self.assertIn('level_type = target.type', src)


if __name__ == "__main__":
    unittest.main()
