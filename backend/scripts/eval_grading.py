"""批阅智能体评测：把智能体给分与教师最终给分对齐比较。

数据来源是**真实数据库**中的 ``code_submissions``：
- ``ai_score`` 有值 = 智能体评过；
- ``graded_by = 'teacher'`` 且 ``score`` 与 ``ai_score`` 不同 = 教师改过分。

两个口径必须分开看：

1. **自动定分样本**（``ai_action='auto_graded'`` 且教师未改动）：一致率天然高，
   只能说明「它自己给自己打分很稳定」，不能当效果证据；
2. **教师复核样本**（``graded_by='teacher'``）：这是唯一有意义的对照，但它天然
   偏向 AI 出错的那部分（没出错的不会被改），因此算出来的 MAE 是**保守上限**。

报告里两者都写清，不做取舍。样本不足时照常输出计数，由人判断可信度。

用法：``python -m scripts.eval_grading``（或由 ``scripts.eval_report`` 调用）
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db.models.grading import CodeSubmission
from app.db.session import init_db, session_scope


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def evaluate() -> dict[str, Any]:
    """统计批阅智能体的定分行为与人工一致性。"""
    # 先建表并执行守卫式迁移，避免在未启动过应用的库上因缺 ai_* 列报错
    init_db()
    with session_scope() as db:
        rows = db.execute(select(CodeSubmission).where(
            CodeSubmission.aiScore.is_not(None))).scalars().all()
        data = [{
            "id": r.id, "maxScore": r.maxScore or 0, "score": r.score,
            "aiScore": r.aiScore, "aiConfidence": r.aiConfidence,
            "aiAction": r.aiAction or "", "gradedBy": r.gradedBy or "",
            "status": r.status or "", "termId": r.termId or "",
        } for r in rows]

    total = len(data)
    actions: dict[str, int] = {}
    for row in data:
        actions[row["aiAction"] or "unknown"] = actions.get(row["aiAction"] or "unknown", 0) + 1

    confidences = [r["aiConfidence"] for r in data if r["aiConfidence"] is not None]
    mean_conf = round(sum(confidences) / len(confidences), 4) if confidences else None

    auto = [r for r in data if r["aiAction"] == "auto_graded"]
    auto_kept = [r for r in auto if r["gradedBy"] != "teacher"]
    auto_overridden = [r for r in auto if r["gradedBy"] == "teacher"
                       and r["score"] is not None and r["score"] != r["aiScore"]]

    # 教师复核样本：以教师最终分与智能体分对照（按满分归一化，跨题可比）
    pairs = [r for r in data
             if r["gradedBy"] == "teacher" and r["score"] is not None
             and r["maxScore"] > 0]
    normalized = [abs(r["score"] - r["aiScore"]) / r["maxScore"] for r in pairs]
    mae = round(sum(normalized) / len(normalized), 4) if normalized else None
    exact = sum(1 for r in pairs if r["score"] == r["aiScore"])
    within_10 = sum(1 for r in pairs
                    if abs(r["score"] - r["aiScore"]) / r["maxScore"] <= 0.10)

    return {
        "total": total,
        "actions": actions,
        "meanConfidence": mean_conf,
        "autoCount": len(auto),
        "autoKeptCount": len(auto_kept),
        "autoOverriddenCount": len(auto_overridden),
        "autoErrorRate": _rate(len(auto_overridden), len(auto)),
        "needsReviewCount": actions.get("needs_review", 0),
        "failedCount": actions.get("failed", 0),
        "reviewRate": _rate(actions.get("needs_review", 0), total),
        "pairs": len(pairs),
        "mae": mae,
        "exactMatch": _rate(exact, len(pairs)),
        "within10": _rate(within_10, len(pairs)),
        "terms": sorted({r["termId"] for r in data if r["termId"]}),
        # 演示数据（scripts/seed_demo 播入）的份数：>0 时报告里要如实标注来源
        "demoSamples": sum(1 for r in data if str(r["id"]).startswith("demo-")),
    }


def _main() -> int:
    result = evaluate()
    print(f"=== 批阅智能体评测：{result['total']} 份智能体评过的提交 ===")
    print(f"行为分布：{result['actions']}，平均置信度 {result['meanConfidence']}")
    print(f"自动定分 {result['autoCount']} 份，其中被教师改动 "
          f"{result['autoOverriddenCount']} 份"
          f"（{result['autoErrorRate']}）")
    print(f"教师复核样本 {result['pairs']} 份：归一化 MAE={result['mae']}，"
          f"完全一致率={result['exactMatch']}，误差≤10% 占比={result['within10']}")
    if result["total"] == 0:
        print("提示：尚无智能体评过的提交。可先运行 python -m scripts.seed_demo，"
              "或在真实环境积累批阅记录。")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
