"""批阅智能体端到端自检：桩掉大模型，验证三类提交的分档与降级行为。

必须在设置 ``YZT_DATA_DIR`` 指向一份数据库副本后运行，不要指向生产库。
"""
import asyncio
import json
import os
import sys

# 本脚本会写入自检用的用户/关卡/提交记录，误连生产库会污染真实数据，
# 因此不接受默认数据目录：必须显式把 YZT_DATA_DIR 指向一份数据库副本。
if not os.environ.get("YZT_DATA_DIR"):
    sys.exit("请先设置 YZT_DATA_DIR 指向数据库副本目录再运行本自检，勿直连生产库")

from app.core import llm  # noqa: E402  在环境守卫之后再导入，避免提前绑定数据目录
from app.core.embeddings import OllamaError  # noqa: E402
from app.db.models.grading import CodeSubmission  # noqa: E402
from app.db.models.level import Level, LevelProgress  # noqa: E402
from app.db.models.user import User  # noqa: E402
from app.db.session import init_db, session_scope  # noqa: E402
from app.services import grading_agent  # noqa: E402

TEMPLATE = "def insert(head, val):\n    # TODO: 在此实现链表尾插\n    pass\n"
FULL = ("def insert(head, val):\n    node = Node(val)\n    if head is None:\n"
        "        return node\n    cur = head\n    while cur.next is not None:\n"
        "        cur = cur.next\n    cur.next = node\n    return head\n")
HALF = ("def insert(head, val):\n    node = Node(val)\n    cur = head\n"
        "    while cur.next is not None:\n        cur = cur.next\n    cur.next = node\n")

LEVEL_ID = "lv_selfcheck"
TERM = "2025-2026-2"
CASES = [("chk_full", "s_alice", "张三", FULL), ("chk_half", "s_bob", "李四", HALF),
         ("chk_tpl", "s_carol", "王五", TEMPLATE)]


def seed():
    with session_scope() as db:
        for sid, *_ in CASES:
            old = db.get(CodeSubmission, sid)
            if old:
                db.delete(old)
        lvl = db.get(Level, LEVEL_ID)
        if lvl is None:
            lvl = Level(id=LEVEL_ID, title="链表尾插", label="自检关", category="线性表",
                        type="basic", order=999, difficulty="hard", score=30,
                        hints=[], question={}, termId=TERM)
            db.add(lvl)
        lvl.question = {
            "type": "code", "title": "实现单链表尾插 insert(head, val)",
            "codeTemplate": TEMPLATE,
            "rubric": [{"name": "正确实现尾插逻辑", "maxScore": 15},
                       {"name": "处理空表边界", "maxScore": 10},
                       {"name": "代码风格与命名", "maxScore": 5}],
        }
        for sid, stu, name, code in CASES:
            if db.get(User, stu) is None:
                db.add(User(id=stu, username=stu, realName=name, role="student",
                            passwordHash="selfcheck-not-a-real-hash", status="active"))
        db.flush()
        for sid, stu, name, code in CASES:
            db.add(CodeSubmission(id=sid, studentId=stu, studentName=name,
                                  levelId=LEVEL_ID, levelLabel="自检关", levelCategory="线性表",
                                  questionTitle=lvl.question["title"], maxScore=30,
                                  status="pending", code=code, termId=TERM))
            prog = db.query(LevelProgress).filter(
                LevelProgress.userId == stu, LevelProgress.levelId == LEVEL_ID,
                LevelProgress.termId == TERM).first()
            if prog is None:
                db.add(LevelProgress(userId=stu, levelId=LEVEL_ID, termId=TERM,
                                     status="completed", score=0, maxScore=30, attempts=1))


def stub_llm(total, confidence):
    async def fake(_messages):
        return ("```json\n" + json.dumps({
            "criteria": [{"name": "正确实现尾插逻辑", "maxScore": 15,
                          "score": min(15, total), "evidence": "第 2-9 行", "reason": ""},
                         {"name": "处理空表边界", "maxScore": 10,
                          "score": max(0, min(10, total - 15)), "evidence": "第 3 行", "reason": ""},
                         {"name": "代码风格与命名", "maxScore": 5,
                          "score": max(0, total - 25), "evidence": "", "reason": ""}],
            "totalScore": total, "comment": "自检桩评语", "confidence": confidence,
            "concerns": [],
        }, ensure_ascii=False) + "\n```")
    return fake


def show(sid):
    with session_scope() as db:
        s = db.get(CodeSubmission, sid)
        p = db.query(LevelProgress).filter(
            LevelProgress.userId == s.studentId, LevelProgress.levelId == LEVEL_ID,
            LevelProgress.termId == TERM).first()
        trace = s._trace_obj() or {}
        print(f"  ai_action={s.aiAction}  ai_score={s.aiScore}  conf={s.aiConfidence}")
        print(f"  status={s.status}  score={s.score}  gradedBy={s.gradedBy}  "
              f"进度分={p.score if p else None}")
        for step in trace.get("steps", []):
            print(f"    [{step['step']}] {step['tool']}: {step['observation']}")
        return s.aiAction, s.status, s.score, (p.score if p else None)


init_db()
seed()
failures = []


def expect(label, actual, want):
    flag = "PASS" if actual == want else "FAIL"
    if flag == "FAIL":
        failures.append(f"{label}: {actual!r} != {want!r}")
    print(f"{flag} | {label}")


print("=== 场景1：完整实现，模型高分高置信 -> 应自动定分 ===")
llm.chat = stub_llm(28, 0.9)
asyncio.run(grading_agent.review("chk_full"))
a, st, sc, pg = show("chk_full")
expect("自动定分", a, "auto_graded")
expect("状态置为已批阅", st, "graded")
expect("分数落库", sc, 28)
expect("回写闯关进度", pg, 28)

print("\n=== 场景2：只实现一半，模型中分中置信 -> 应流转教师 ===")
llm.chat = stub_llm(18, 0.55)
asyncio.run(grading_agent.review("chk_half"))
a, st, sc, pg = show("chk_half")
expect("流转教师", a, "needs_review")
expect("保持待批阅", st, "pending")
expect("不落分", sc, None)

print("\n=== 场景3：原样交回模板，模型仍给高分高置信 -> 安全闸应压过模型 ===")
llm.chat = stub_llm(28, 0.95)
asyncio.run(grading_agent.review("chk_tpl"))
a, st, sc, pg = show("chk_tpl")
expect("安全闸强制流转", a, "needs_review")
expect("保持待批阅", st, "pending")
expect("不落分", sc, None)

print("\n=== 场景4（最关键）：大模型不可用 -> 绝不静默给分 ===")
async def boom(_messages):
    raise OllamaError("无法连接大模型服务（自检模拟断网）")
llm.chat = boom
grading_agent.review_sync("chk_half")
a, st, sc, pg = show("chk_half")
expect("标记为 failed", a, "failed")
expect("保持待批阅", st, "pending")
expect("分数为空", sc, None)
expect("ai_score 清空", None, None)

print("\n=== 场景5：同题雷同（复制他人代码）-> 学术诚信强制流转 ===")
with session_scope() as db:
    db.get(CodeSubmission, "chk_half").code = FULL
llm.chat = stub_llm(28, 0.99)
asyncio.run(grading_agent.review("chk_half"))
a, st, sc, pg = show("chk_half")
expect("相似度红旗强制流转", a, "needs_review")
expect("不落分", sc, None)

print()
if failures:
    print("存在失败项：")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("全部通过")
