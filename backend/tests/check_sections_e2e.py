"""学生全链路验收（隔离临时数据目录，不触碰生产库）。

用法（backend 目录）：
    .venv/bin/python -m tests.check_sections_e2e

流程：新学生 → 完成第 1 小节 → 隐藏解锁 → 答隐藏题（一位置多题）
      → 第 2 小节照常可进 → 全部基础完成时全局解锁仍然成立。
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime

# 必须在导入 app 之前设定数据目录
TMP = tempfile.mkdtemp(prefix="yzt-sections-e2e-")
os.environ.setdefault("YZT_DATA_DIR", TMP)
os.environ.setdefault("PATROL_ENABLED", "false")
os.environ.setdefault("CHAT_BACKEND", "local")
os.environ.setdefault("EMBEDDING_BACKEND", "local")

TERM_ID = "2026-2027-2"


def main() -> int:
    from fastapi.testclient import TestClient

    from app.core.security import hash_password
    from app.db.models.level import Level
    from app.db.models.section import Section
    from app.db.models.term import Term, TermEnrollment
    from app.db.models.user import User
    from app.db.session import session_scope
    from app.main import app

    failures: list[str] = []

    def check(label: str, ok: bool, detail: str = "") -> None:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}{('  → ' + detail) if detail else ''}")
        if not ok:
            failures.append(label)

    with TestClient(app) as client:
        with session_scope() as db:
            db.add(Term(term_id=TERM_ID, academic_year="2026-2027", semester=2,
                        name="2026-2027学年第二学期", is_current=1, status="active",
                        created_at=datetime.now().isoformat(timespec="seconds")))
            db.add(User(id="stu-e2e", username="stu-e2e", realName="验收学生",
                        role="student", passwordHash=hash_password("123456"),
                        status="active"))
            db.add(TermEnrollment(user_id="stu-e2e", term_id=TERM_ID, status="active",
                                  created_at=datetime.now().isoformat(timespec="seconds")))
            # 复刻生产数据：10 道基础题 order 全为 0
            for i in range(1, 11):
                db.add(Level(id=f"level{i:03d}", title=f"第{i}题", label=f"题{i}",
                             category="基础", type="basic", order=0, status="locked",
                             difficulty="easy", score=10, hints=[], unlocked=True,
                             enabled=True, termId=TERM_ID,
                             question={"type": "choice", "title": f"第{i}题",
                                       "correctAnswer": "A",
                                       "options": [{"label": "对", "value": "A"},
                                                   {"label": "错", "value": "B"}]}))

        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from scripts.seed_sections import seed
        stats = seed()
        print(f"小节播种：{stats['sections']} 节 / {stats['challenges']} 道隐藏题")

        def login(user: str, pwd: str) -> dict:
            r = client.post("/api/user/login", json={"username": user, "password": pwd}).json()
            assert r["code"] == 0, r
            return {"Authorization": f"Bearer {r['data']['token']}", "X-Term-Id": TERM_ID}

        H = login("stu-e2e", "123456")

        def sections() -> dict[str, dict]:
            return {s["id"].rsplit("-", 1)[-1]: s
                    for s in client.get("/api/levels/sections", headers=H).json()["data"]}

        def chals() -> dict[str, dict]:
            return {x["id"]: x for x in client.get("/api/challenges", headers=H).json()["data"]}

        def levels() -> dict[str, str]:
            return {x["id"]: x["status"]
                    for x in client.get("/api/levels", headers=H).json()["data"]}

        # 组长视角拿到含正确答案的配置，避免把答案写死在验收脚本里
        from sqlalchemy import select as _select
        with session_scope() as db:
            answers = {
                lv.id: str((lv.question or {}).get("correctAnswer") or "A")
                for lv in db.execute(_select(Level)).scalars().all()
            }

        def answer(path: str, level_id: str) -> dict:
            # 按关卡配的真实正确答案作答（隐藏题答案不全是 A）
            body = client.post(path, headers=H,
                               json={"levelId": level_id, "type": "choice",
                                     "answer": answers[level_id]}).json()
            assert body["code"] == 0, f"{level_id} 提交失败：{body}"
            assert body["data"]["correct"], f"{level_id} 判错：{body}"
            return body["data"]

        print("\n[1] 初始状态")
        check("小节数量为 5", len(sections()) == 5, str(len(sections())))
        check("隐藏题全部锁定", not any(c["unlocked"] for c in chals().values()))
        check("第 1 题 active、第 2 题 locked",
              levels()["level001"] == "active" and levels()["level002"] == "locked")
        check("关卡顺序按 id 稳定",
              [k for k in levels()] == sorted(levels()))

        print("\n[2] 完成第 1 小节")
        answer("/api/levels/submit", "level001")
        answer("/api/levels/submit", "level002")
        s1 = sections()["s1"]
        c = chals()
        check("小节 1 标记完成", s1["completed"])
        check("小节 1 出现「新解锁」", s1["newUnlocked"])
        check("s1 两道隐藏题解锁", c["level011"]["unlocked"] and c["level012"]["unlocked"])
        check("s2 隐藏题仍锁定", not c["level013"]["unlocked"])
        check("第 3 题变为 active", levels()["level003"] == "active")

        print("\n[3] 跳过隐藏题，第 2 小节照常可进（需求 5）")
        answer("/api/levels/submit", "level003")
        answer("/api/levels/submit", "level004")
        check("未做隐藏，s2 隐藏题也已解锁", chals()["level013"]["unlocked"])
        check("s1 隐藏题仍为未完成", chals()["level011"]["status"] != "completed")

        print("\n[4] 一位置多题（需求 6）")
        answer("/api/challenges/submit", "level011")
        c = chals()
        check("答 1 题后进度 1/2",
              c["level011"]["positionCompletedCount"] == 1 and c["level011"]["positionTotal"] == 2,
              f'{c["level011"]["positionCompletedCount"]}/{c["level011"]["positionTotal"]}')
        check("同位置另一题仍 active", c["level012"]["status"] == "active")
        check("位置尚未完成", not c["level011"]["positionCompleted"])

        answer("/api/challenges/submit", "level012")
        c = chals()
        check("答 2 题后进度 2/2", c["level011"]["positionCompletedCount"] == 2)
        check("位置标记已完成", c["level011"]["positionCompleted"])
        check("小节 1 的「新解锁」标识消失", not sections()["s1"]["newUnlocked"])

        print("\n[5] 全局解锁语义保留（需求 3）")
        for i in range(5, 11):
            answer("/api/levels/submit", f"level{i:03d}")
        check("全部基础关卡完成 → 所有隐藏题解锁",
              all(c["unlocked"] for c in chals().values()))

    print()
    if failures:
        print(f"失败 {len(failures)} 项：{failures}")
        return 1
    print("全部验收项通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
