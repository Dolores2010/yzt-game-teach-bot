"""巡检智能体离线自检：检测器、规划器、安全下限与源码禁项。

完全离线：不连数据库、不调大模型、不写向量库，可在任意机器直接运行。
覆盖计划中的关键断言：

- 「提交率 80% → 30%」必须命中，且标题可读；「80% → 60%」不得误报；
- 尝试尖峰 / 代码低分 / 健康数据零异常；
- 规划视图剥离学生 ID，用 ``f1..fn`` 合成引用；
- 校验器拒绝未知引用 / 未知动作 / 空理由 / 重复 / 超限；
- 危险级异常由确定性下限补齐 ``alert_teacher``；
- LLM 关闭时退回规则规划；
- 巡检模块源码不含 ``subprocess`` / ``exec`` / ``eval`` / ``compile`` / ``os.system``。

用法：``python -m scripts.check_patrol_agent``
"""
from __future__ import annotations

import asyncio
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services import patrol_detect as detector
from app.services import patrol_planner as planner

failures: list[str] = []

NOW = datetime(2026, 10, 19, 2, 0, 0)
WINDOW = NOW - timedelta(days=7)
PREV = NOW - timedelta(days=14)
TERM = "2025-2026-2"


def expect(label: str, actual: Any, want: Any) -> None:
    flag = "PASS" if actual == want else "FAIL"
    if flag == "FAIL":
        failures.append(f"{label}: {actual!r} != {want!r}")
    print(f"{flag} | {label}")


def expect_true(label: str, cond: bool, detail: Any = "") -> None:
    flag = "PASS" if cond else "FAIL"
    if not cond:
        failures.append(f"{label}{(' — ' + str(detail)) if detail else ''}")
    print(f"{flag} | {label}")


# ============================ 合成快照 ============================
def make_level(level_id: str, order: int, title: str, qtype: str = "choice") -> dict:
    return {"id": level_id, "title": title, "label": f"第 {order} 关", "order": order,
            "score": 10, "question": {"type": qtype, "title": title,
                                      "correctAnswer": "B"}}


def make_snapshot(students: int = 10, levels: list[dict] | None = None,
                  attempts: list[dict] | None = None,
                  progress: dict | None = None,
                  submissions: list[dict] | None = None,
                  source: str = "attempts") -> dict:
    ids = [f"u{i}" for i in range(1, students + 1)]
    return {
        "termId": TERM, "now": NOW, "windowStart": WINDOW, "prevStart": PREV,
        "source": source, "classNames": {"c1": "软件 2301 班"},
        "classOf": {uid: "c1" for uid in ids},
        "students": {"c1": ids},
        "levels": levels if levels is not None else [make_level("lv1", 1, "变量与类型")],
        "attempts": attempts or [], "progress": progress or {},
        "submissions": submissions or [],
    }


def attempt(uid: str, level_id: str, at: datetime, correct: bool = True,
            answer: str = "A") -> dict:
    return {"userId": uid, "levelId": level_id, "questionType": "choice",
            "correct": correct, "answer": answer, "createdAt": at}


def kinds_of(findings: list[dict]) -> list[str]:
    return [f["kind"] for f in findings]


# ============================ 检测器 ============================
print("=== 检测器 ===")

snap = make_snapshot()
snap["attempts"] = ([attempt(f"u{i}", "lv1", PREV + timedelta(days=1))
                     for i in range(1, 9)]
                    + [attempt(f"u{i}", "lv1", WINDOW + timedelta(days=1))
                       for i in range(1, 4)])
findings = detector.detect(snap)
drops = [f for f in findings if f["kind"] == "submit_rate_drop"]
expect("80%→30% 命中提交率下滑", len(drops), 1)
if drops:
    drop = drops[0]
    expect_true("标题写明 80% 与 30%",
                "80%" in drop["title"] and "30%" in drop["title"], drop["title"])
    expect("下滑判为危险级", drop["severity"], "danger")
    expect_true("指标含滞后学生名单", bool(drop["metrics"].get("laggingStudentIds")))
    expect_true("同班同关不再重复报卡关", "low_submit_rate" not in kinds_of(findings))

snap = make_snapshot()
snap["attempts"] = ([attempt(f"u{i}", "lv1", PREV + timedelta(days=1))
                     for i in range(1, 9)]
                    + [attempt(f"u{i}", "lv1", WINDOW + timedelta(days=1))
                       for i in range(1, 7)])
expect("80%→60% 不误报下滑", len([f for f in detector.detect(snap)
                                    if f["kind"] == "submit_rate_drop"]), 0)

snap = make_snapshot(students=5)
for i in range(1, 6):
    for minute in range(3):
        snap["attempts"].append(
            attempt(f"u{i}", "lv1", WINDOW + timedelta(days=1, minutes=minute),
                    correct=False, answer="A"))
spikes = [f for f in detector.detect(snap) if f["kind"] == "attempt_spike"]
expect("人均 3 次尝试命中尖峰", len(spikes), 1)
if spikes:
    expect_true("尖峰带错误选项分布",
                bool(spikes[0]["metrics"].get("answerDistribution")))
    expect_true("尖峰带正确答案（供知识条目）",
                spikes[0]["metrics"].get("correctAnswer") == "B")

snap = make_snapshot(students=10, levels=[make_level("lv2", 2, "链表尾插", "code")])
snap["submissions"] = [
    {"studentId": f"u{i}", "levelId": "lv2", "maxScore": 30, "score": 5,
     "status": "graded", "aiComment": "边界未处理", "comment": "",
     "submittedAt": WINDOW + timedelta(days=1)}
    for i in range(1, 6)
]
low_scores = [f for f in detector.detect(snap) if f["kind"] == "low_score_rate"]
expect("代码题 5 份全低分命中", len(low_scores), 1)
if low_scores:
    expect("全低分判为危险级", low_scores[0]["severity"], "danger")
    expect_true("低分带共性评语", bool(low_scores[0]["metrics"].get("comments")))

snap = make_snapshot(students=5)
snap["attempts"] = [attempt(f"u{i}", "lv1", WINDOW + timedelta(days=1))
                    for i in range(1, 6)]
snap["progress"] = {
    (f"u{i}", "lv1"): {"status": "completed", "score": 10, "maxScore": 10,
                       "completedAt": WINDOW + timedelta(days=1)}
    for i in range(1, 6)
}
expect("健康数据零异常", detector.detect(snap), [])

# ============================ 规划器 ============================
print("\n=== 规划器 ===")

raw_findings = [{
    "kind": "submit_rate_drop", "severity": "danger", "className": "软件 2301 班",
    "levelId": "lv1", "levelTitle": "变量与类型",
    "title": "第 1 关提交率从 80% 掉到 30%", "detail": "近 7 天提交率下滑",
    "metrics": {"studentIds": ["u1"], "laggingStudentIds": ["u2"], "recentRate": 0.3},
    "fingerprint": "fp1",
}]
views = planner.planner_view(raw_findings)
expect("规划视图用合成引用", views[0]["ref"], "f1")
expect("规划视图剥离 studentIds",
       "studentIds" in views[0]["metrics"], False)
expect("规划视图剥离 laggingStudentIds",
       "laggingStudentIds" in views[0]["metrics"], False)

accepted, rejected = planner.validate_plan([
    {"findingId": "f1", "action": "alert_teacher", "rationale": "提交率跌破阈值"},
    {"findingId": "f9", "action": "alert_teacher", "rationale": "引用不存在的异常"},
    {"findingId": "f1", "action": "drop_table", "rationale": "动作不在目录内"},
    {"findingId": "f1", "action": "observe", "rationale": ""},
    {"findingId": "f1", "action": "alert_teacher", "rationale": "同一动作重复"},
], {"f1"}, 6)
expect("校验器采纳 1 条", len(accepted), 1)
expect("校验器拒绝 4 条", len(rejected), 4)

accepted, rejected = planner.validate_plan([
    {"findingId": "f1", "action": action, "rationale": "测试上限"}
    for action in ("alert_teacher", "ingest_knowledge", "push_material", "observe")
], {"f1"}, 2)
expect("超限被拒绝", len(accepted), 2)
expect("超限拒绝 2 条", len(rejected), 2)

items = planner.parse_plan(
    '```json\n{"actions": [{"findingId": "f1", "action": "observe", '
    '"rationale": "仅记录"}]}\n```')
expect("容错解析 Markdown 包裹", len(items), 1)

floored, added = planner.apply_floor(
    [{"findingId": "f1", "action": "ingest_knowledge", "rationale": "沉淀知识"}],
    views)
expect("确定性下限补齐教师预警", added, ["f1"])
expect_true("补齐后含 alert_teacher",
            any(a["action"] == "alert_teacher" for a in floored))

rule = planner.rule_plan(views, 6)
expect("规则兜底映射：下滑 -> 预警 + 推送",
       [a["action"] for a in rule], ["alert_teacher", "push_material"])

old_flag = settings.PATROL_LLM_ENABLED
settings.PATROL_LLM_ENABLED = False
try:
    result = asyncio.run(planner.plan(views, []))
finally:
    settings.PATROL_LLM_ENABLED = old_flag
expect("LLM 关闭时走规则规划", result["planner"], "rule")
expect_true("规则规划结果非空", len(result["actions"]) >= 1)

# ============================ 源码禁项 ============================
print("\n=== 源码禁项（不执行任何学生代码 / 外部命令）===")
app_dir = Path(__file__).resolve().parent.parent / "app"
sources = [
    app_dir / "services" / "patrol_agent.py",
    app_dir / "services" / "patrol_detect.py",
    app_dir / "services" / "patrol_notice_store.py",
    app_dir / "services" / "patrol_planner.py",
    app_dir / "services" / "patrol_scan.py",
    app_dir / "services" / "patrol_store.py",
    app_dir / "services" / "patrol_tools.py",
    app_dir / "services" / "patrol_scheduler.py",
    app_dir / "api" / "routes" / "patrol.py",
]
BANNED = {
    "subprocess": r"\bsubprocess\b",
    "os.system": r"\bos\.system\b",
    "exec(": r"\bexec\s*\(",
    "eval(": r"\beval\s*\(",
    "compile(": r"\bcompile\s*\(",
}
for path in sources:
    if not path.exists():
        expect_true(f"{path.name} 存在", False)
        continue
    text = path.read_text(encoding="utf-8")
    for label, pattern in BANNED.items():
        expect_true(f"{path.name} 不含 {label}", not re.search(pattern, text))

print()
if failures:
    print("存在失败项：")
    for item in failures:
        print("  -", item)
    sys.exit(1)
print("全部通过")
