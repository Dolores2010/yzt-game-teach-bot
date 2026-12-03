"""巡检智能体端到端自检：真实落库 + 规则规划 + 冷却记忆。

脚本自行把 ``YZT_DATA_DIR`` 指向临时目录，**绝不触碰生产库**；
关闭大模型与远程向量，全部走本地确定性路径，可在离线机器运行。

验证链路：扫描 → 检测 → 规划（规则兜底）→ 工具执行（预警 / 知识入库）
→ 决策日志落库；第二次运行验证「记忆」生效：同类动作被冷却跳过，
且不重复发送通知。

用法：``python -m scripts.check_patrol_e2e``
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import timedelta

TMP_DIR = tempfile.mkdtemp(prefix="yzt_patrol_")
os.environ["YZT_DATA_DIR"] = TMP_DIR
os.environ["PATROL_ENABLED"] = "true"
os.environ["PATROL_LLM_ENABLED"] = "false"
os.environ["EMBEDDING_BACKEND"] = "local"
os.environ["CHAT_BACKEND"] = "local"

from app.db.models.course import ClassInfo, TeamMember  # noqa: E402
from app.db.models.level import Level, LevelAttempt  # noqa: E402
from app.db.models.term import Term, TermEnrollment  # noqa: E402
from app.db.models.user import User  # noqa: E402
from app.db.session import init_db, session_scope  # noqa: E402
from app.services import patrol_agent  # noqa: E402
from app.services import patrol_notice_store as notice_store  # noqa: E402
from app.services import patrol_store as store  # noqa: E402
from app.services.patrol_scan import utcnow  # noqa: E402

TERM = "2025-2026-2"
NOW = utcnow()
WINDOW_START = NOW - timedelta(days=7)
PREV_START = NOW - timedelta(days=14)
failures: list[str] = []


def expect(label: str, actual, want) -> None:
    flag = "PASS" if actual == want else "FAIL"
    if flag == "FAIL":
        failures.append(f"{label}: {actual!r} != {want!r}")
    print(f"{flag} | {label}")


def expect_true(label: str, cond: bool, detail="") -> None:
    flag = "PASS" if cond else "FAIL"
    if not cond:
        failures.append(f"{label}{(' — ' + str(detail)) if detail else ''}")
    print(f"{flag} | {label}")


def seed() -> None:
    """一个班 10 名学生：上一窗口 8 人提交（80%），近窗口 3 人各错 3 次（30%）。"""
    with session_scope() as db:
        db.add(Term(term_id=TERM, academic_year="2025-2026", semester=2,
                    name="2025-2026学年 第二学期", is_current=1, status="active",
                    created_at=NOW.isoformat(timespec="seconds")))
        db.add(ClassInfo(classId="c1", className="软件 2301 班", termId=TERM))
        db.add(User(id="t1", username="t1", realName="王老师", role="teacher",
                    passwordHash="selfcheck-not-a-real-hash", status="active"))
        db.add(TeamMember(userId="t1", realName="王老师", username="t1",
                          role="teacher", classIds=["c1"], classNames=["软件 2301 班"],
                          termId=TERM))
        db.add(Level(id="lv1", title="变量与类型", label="第 1 关", category="基础",
                     type="basic", order=1, difficulty="easy", score=10, hints=[],
                     question={"type": "choice", "title": "选出正确的变量类型",
                               "correctAnswer": "B"}, termId=TERM))
        for i in range(1, 11):
            uid = f"s{i}"
            db.add(User(id=uid, username=uid, realName=f"学生{i}", role="student",
                        passwordHash="selfcheck-not-a-real-hash", status="active"))
            db.add(TermEnrollment(user_id=uid, term_id=TERM, class_id="c1",
                                  class_name="软件 2301 班", status="active",
                                  created_at=NOW.isoformat(timespec="seconds")))
        db.flush()
        for i in range(1, 9):
            db.add(LevelAttempt(userId=f"s{i}", levelId="lv1", termId=TERM,
                                questionType="choice", correct=True, answer="B",
                                createdAt=PREV_START + timedelta(days=2)))
        for i in range(1, 4):
            for minute in range(3):
                db.add(LevelAttempt(
                    userId=f"s{i}", levelId="lv1", termId=TERM,
                    questionType="choice", correct=False, answer="A",
                    createdAt=WINDOW_START + timedelta(days=1, minutes=minute)))


init_db()
seed()
print(f"临时数据目录：{TMP_DIR}\n")

print("=== 第一轮：自主扫描 → 规划 → 工具执行 ===")
first = patrol_agent.run_patrol_sync(TERM, trigger="manual", triggered_by="t1")
expect("巡检完成", first.get("status"), "completed")
run_id = first.get("runId", "")
record = store.get_run_record(run_id) or {}
detail = store.get_run_detail(run_id, None) or {}

tools = [step["tool"] for step in record.get("trace", [])]
expect_true("决策轨迹含扫描", "scan" in tools, tools)
expect_true("决策轨迹含检测", "detect" in tools, tools)
expect_true("决策轨迹含规划", "plan" in tools, tools)
expect("规划方式为规则兜底", record.get("planner"), "rule")

kinds = {f["kind"] for f in detail.get("findings", [])}
expect_true("命中提交率下滑", "submit_rate_drop" in kinds, kinds)
expect_true("命中尝试尖峰", "attempt_spike" in kinds, kinds)
titles = [f["title"] for f in detail.get("findings", [])]
expect_true("标题可直接作为预警文案",
            any("80%" in t and "30%" in t for t in titles), titles)

actions = {a["actionType"]: a["status"] for a in detail.get("actions", [])}
expect("教师预警已执行", actions.get("alert_teacher"), "executed")
expect("知识条目已入库", actions.get("ingest_knowledge"), "executed")

notices = notice_store.list_notices("t1", TERM, False, 1, 50)
expect_true("教师收到站内预警", notices["total"] >= 1, notices["total"])
expect_true("预警初始未读", notices["unreadCount"] >= 1, notices["unreadCount"])
first_notice_count = notices["total"]

print("\n=== 第二轮：记忆生效（冷却跳过，不重复打扰）===")
second = patrol_agent.run_patrol_sync(TERM, trigger="manual", triggered_by="t1")
detail2 = store.get_run_detail(second.get("runId", ""), None) or {}
record2 = store.get_run_record(second.get("runId", "")) or {}
skipped = [a for a in detail2.get("actions", []) if a["status"] == "skipped"]
expect_true("冷却期内的教师预警被跳过",
            any(a["actionType"] == "alert_teacher" for a in skipped),
            [(a["actionType"], a["status"]) for a in detail2.get("actions", [])])
expect_true("冷却期内的知识入库被跳过",
            any(a["actionType"] == "ingest_knowledge" for a in skipped))
expect_true("决策轨迹显式记录冷却（记忆留痕）",
            any(s["tool"] == "guard" for s in record2.get("trace", [])),
            [s["tool"] for s in record2.get("trace", [])])
expect("冷却期内不重复发送通知",
       notice_store.list_notices("t1", TERM, False, 1, 50)["total"],
       first_notice_count)

print()
if failures:
    print("存在失败项：")
    for item in failures:
        print("  -", item)
    sys.exit(1)
print("全部通过")
