"""巡检检测器离线评测：在带标注的合成快照上计算精确率 / 召回率。

与 ``scripts.check_patrol_agent`` 的区别：自检脚本是「断言通过/失败」，回答的是
「功能有没有坏」；本脚本回答的是「检测得准不准」——每个场景都写明**期望命中
哪几类异常**，再逐类统计 TP / FP / FN，产出可以直接写进答辩材料的数字。

完全离线：不连数据库、不调大模型、不写向量库，可在任意机器直接运行。

用法：``python -m scripts.eval_patrol``（或由 ``scripts.eval_report`` 调用）
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable

from app.services import patrol_detect as detector

NOW = datetime(2026, 10, 19, 2, 0, 0)
WINDOW = NOW - timedelta(days=7)   # 近 7 天窗口起点
PREV = NOW - timedelta(days=14)    # 前 7 天窗口起点
BEFORE = NOW - timedelta(days=30)  # 窗口之前（用于「老关卡」抑制）
TERM = "2025-2026-2"
CLASS = "c1"
CLASS_NAME = "软件 2301 班"

KINDS = ("submit_rate_drop", "low_submit_rate", "attempt_spike",
         "low_score_rate", "risk_students")


def _levels(code_at: int | None = None) -> list[dict]:
    """5 个基础关卡；``code_at`` 指定哪一关是代码题（30 分）。"""
    out = []
    for index in range(1, 6):
        is_code = code_at == index
        out.append({
            "id": f"lv{index}", "title": f"第 {index} 关知识点", "label": f"第 {index} 关",
            "order": index, "score": 30 if is_code else 10,
            "question": {"type": "code" if is_code else "choice",
                         "title": f"第 {index} 关知识点", "correctAnswer": "B"},
        })
    return out


def _snapshot(students: int = 10, levels: list[dict] | None = None) -> dict:
    ids = [f"u{i}" for i in range(1, students + 1)]
    return {
        "termId": TERM, "now": NOW, "windowStart": WINDOW, "prevStart": PREV,
        "source": "attempts", "classNames": {CLASS: CLASS_NAME},
        "classOf": {uid: CLASS for uid in ids}, "students": {CLASS: ids},
        "levels": levels if levels is not None else _levels(),
        "attempts": [], "progress": {}, "submissions": [],
    }


def _complete(uid: str, level_id: str, at: datetime) -> tuple[tuple[str, str], dict]:
    return (uid, level_id), {"status": "completed", "score": 10, "maxScore": 10,
                             "completedAt": at}


def _baseline_progress(snap: dict, done: int = 3) -> dict:
    """所有学生完成前 ``done`` 关（窗口之前），避免落后学生检测误报。"""
    ids = snap["students"][CLASS]
    return {_complete(uid, f"lv{i}", BEFORE)[0]: _complete(uid, f"lv{i}", BEFORE)[1]
            for uid in ids for i in range(1, done + 1)}


def _attempt(uid: str, level_id: str, at: datetime, correct: bool = True,
             answer: str = "A") -> dict:
    return {"userId": uid, "levelId": level_id, "questionType": "choice",
            "correct": correct, "answer": answer, "createdAt": at}


# ---------------------------- 场景 ----------------------------
def _case_drop() -> tuple[str, dict, set[str]]:
    """80% → 30%：必须命中提交率下滑（同时验证 low_submit_rate 被去重）。"""
    snap = _snapshot()
    snap["progress"] = _baseline_progress(snap)
    for i in range(1, 9):
        snap["attempts"].append(_attempt(f"u{i}", "lv4", PREV + timedelta(days=1)))
    for i in range(1, 4):
        snap["attempts"].append(_attempt(f"u{i}", "lv4", WINDOW + timedelta(days=1)))
    return "提交率 80%→30%", snap, {"submit_rate_drop"}


def _case_mild_drop() -> tuple[str, dict, set[str]]:
    """80% → 60%：未越过阈值，不应报下滑，也不应报卡关。"""
    snap = _snapshot()
    snap["progress"] = _baseline_progress(snap)
    for i in range(1, 9):
        snap["attempts"].append(_attempt(f"u{i}", "lv4", PREV + timedelta(days=1)))
    for i in range(1, 7):
        snap["attempts"].append(_attempt(f"u{i}", "lv4", WINDOW + timedelta(days=1)))
    return "提交率 80%→60%（未越线）", snap, set()


def _case_low_submit() -> tuple[str, dict, set[str]]:
    """全班停在某一关且近 7 天提交率 20%：命中卡关。"""
    snap = _snapshot()
    snap["progress"] = _baseline_progress(snap)
    for i in range(1, 3):
        snap["attempts"].append(_attempt(f"u{i}", "lv4", WINDOW + timedelta(days=1)))
    return "全班卡关（提交率 20%）", snap, {"low_submit_rate"}


def _case_spike() -> tuple[str, dict, set[str]]:
    """人均 3 次尝试且全员答错：命中尝试尖峰。"""
    snap = _snapshot()
    snap["progress"] = _baseline_progress(snap)
    for i in range(1, 6):
        for minute in range(3):
            snap["attempts"].append(_attempt(
                f"u{i}", "lv4", WINDOW + timedelta(days=1, minutes=minute),
                correct=False, answer="A"))
    return "尝试尖峰（人均 3 次、全错）", snap, {"attempt_spike"}


def _case_error_heavy() -> tuple[str, dict, set[str]]:
    """10 次已判分尝试中 7 次答错：命中高错误率（人均仅 1 次，不算尖峰）。"""
    snap = _snapshot()
    snap["progress"] = _baseline_progress(snap)
    for i in range(1, 11):
        snap["attempts"].append(_attempt(
            f"u{i}", "lv4", WINDOW + timedelta(days=1), correct=i > 7, answer="A"))
    return "高错误率（7/10 答错）", snap, {"attempt_spike"}


def _case_low_score() -> tuple[str, dict, set[str]]:
    """6 份已判分代码提交全部低分：命中代码低分率。"""
    snap = _snapshot(levels=_levels(code_at=4))
    snap["progress"] = _baseline_progress(snap)
    for i in range(1, 6):
        snap["attempts"].append(_attempt(f"u{i}", "lv4", WINDOW + timedelta(days=1)))
    snap["submissions"] = [
        {"studentId": f"u{i}", "levelId": "lv4", "maxScore": 30, "score": 10,
         "status": "graded", "aiComment": "边界条件未处理", "comment": "",
         "submittedAt": WINDOW + timedelta(days=1)}
        for i in range(1, 7)
    ]
    return "代码题低分率 100%", snap, {"low_score_rate"}


def _case_risk() -> tuple[str, dict, set[str]]:
    """全员零尝试且零进度：命中卡关 + 落后学生。"""
    snap = _snapshot()
    return "全员零尝试、零进度", snap, {"low_submit_rate", "risk_students"}


def _case_healthy() -> tuple[str, dict, set[str]]:
    """全员早已完成全部关卡：零异常（检测器不应无中生有）。"""
    snap = _snapshot()
    snap["progress"] = _baseline_progress(snap, done=5)
    return "全员已完成（健康）", snap, set()


def _case_tiny_class() -> tuple[str, dict, set[str]]:
    """2 人小班：样本不足，全部检测器跳过。"""
    snap = _snapshot(students=2)
    for i in range(1, 3):
        snap["attempts"].append(_attempt(f"u{i}", "lv1", WINDOW + timedelta(days=1),
                                         correct=False, answer="A"))
    return "2 人小班（样本不足）", snap, set()


CASES: list[Callable[[], tuple[str, dict, set[str]]]] = [
    _case_drop, _case_mild_drop, _case_low_submit, _case_spike, _case_error_heavy,
    _case_low_score, _case_risk, _case_healthy, _case_tiny_class,
]


def evaluate() -> dict[str, Any]:
    """跑全部场景，返回逐场景结果与逐类精确率 / 召回率。"""
    rows = []
    for case in CASES:
        name, snapshot, expected = case()
        got = {f["kind"] for f in detector.detect(snapshot)}
        rows.append({
            "name": name,
            "expected": sorted(expected),
            "got": sorted(got),
            "missing": sorted(expected - got),
            "extra": sorted(got - expected),
            "exact": expected == got,
        })

    metrics = []
    for kind in KINDS:
        tp = sum(1 for r in rows if kind in r["expected"] and kind in r["got"])
        fp = sum(1 for r in rows if kind not in r["expected"] and kind in r["got"])
        fn = sum(1 for r in rows if kind in r["expected"] and kind not in r["got"])
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        metrics.append({"kind": kind, "tp": tp, "fp": fp, "fn": fn,
                        "precision": precision, "recall": recall})

    exact = sum(1 for r in rows if r["exact"])
    micro_tp = sum(m["tp"] for m in metrics)
    micro_fp = sum(m["fp"] for m in metrics)
    micro_fn = sum(m["fn"] for m in metrics)
    return {
        "cases": rows,
        "metrics": metrics,
        "total": len(rows),
        "exact": exact,
        "exactRate": exact / len(rows) if rows else 0.0,
        "micro": {
            "tp": micro_tp, "fp": micro_fp, "fn": micro_fn,
            "precision": micro_tp / (micro_tp + micro_fp) if micro_tp + micro_fp else None,
            "recall": micro_tp / (micro_tp + micro_fn) if micro_tp + micro_fn else None,
        },
        "thresholds": {
            "minClassSize": _setting("PATROL_MIN_CLASS_SIZE"),
            "dropPrevMin": _setting("PATROL_DROP_PREV_MIN"),
            "dropAbs": _setting("PATROL_DROP_ABS"),
            "dropRatio": _setting("PATROL_DROP_RATIO"),
            "attemptSpike": _setting("PATROL_ATTEMPT_SPIKE"),
            "errorRate": _setting("PATROL_ERROR_RATE"),
            "lowScoreRate": _setting("PATROL_LOW_SCORE_RATE"),
            "minSamples": _setting("PATROL_MIN_SAMPLES"),
            "riskProgress": _setting("PATROL_RISK_PROGRESS"),
        },
    }


def _setting(name: str) -> Any:
    from app.core.config import settings
    return getattr(settings, name, None)


def _main() -> int:
    result = evaluate()
    print(f"=== 巡检检测器评测：{result['total']} 个场景，"
          f"整场完全一致 {result['exact']}/{result['total']} ===")
    for row in result["cases"]:
        flag = "PASS" if row["exact"] else "DIFF"
        print(f"{flag} | {row['name']}：期望 {row['expected']} 实得 {row['got']}")
    print("\n逐类指标：")
    for m in result["metrics"]:
        if m["tp"] + m["fp"] + m["fn"] == 0:
            continue
        p = "—" if m["precision"] is None else f"{m['precision']:.2f}"
        r = "—" if m["recall"] is None else f"{m['recall']:.2f}"
        print(f"  {m['kind']:<18} TP={m['tp']} FP={m['fp']} FN={m['fn']} "
              f"P={p} R={r}")
    micro = result["micro"]
    print(f"\n微平均：TP={micro['tp']} FP={micro['fp']} FN={micro['fn']}")
    return 0 if result["exact"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(_main())
