"""巡检的「判断」层：对学期快照做五类纯函数异常检测。

只吃普通 dict（见 :func:`patrol_scan.load_snapshot`），不碰数据库、不调 LLM，
因此可在离线合成数据上直接单测。所有阈值来自 ``settings.PATROL_*``。
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any

from app.core.config import settings


def _level_label(level: dict[str, Any]) -> str:
    """关卡在通知里的可读名称，如「第 3 关」。"""
    label = str(level.get("label") or "").strip()
    return label or f"第 {level.get('order', 0)} 关"


def _fingerprint(term_id: str, class_id: str, level_id: str | None, kind: str) -> str:
    raw = f"{term_id}|{class_id}|{level_id or ''}|{kind}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _pct(value: float) -> str:
    return f"{round(value * 100)}%"


def detect(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """对快照做五类异常检测，返回按严重度排序的异常列表。"""
    findings: list[dict[str, Any]] = []
    levels: list[dict[str, Any]] = snapshot["levels"]
    source = snapshot["source"]

    for class_id, student_ids in snapshot["students"].items():
        size = len(student_ids)
        if size < settings.PATROL_MIN_CLASS_SIZE:
            continue
        class_name = snapshot["classNames"].get(class_id, class_id)

        findings.extend(_detect_level_anomalies(snapshot, class_id, class_name,
                                                student_ids, levels, source))
        findings.extend(_detect_code_scores(snapshot, class_id, class_name,
                                            student_ids, source))

        risk = _detect_risk_students(snapshot, class_id, student_ids, levels)
        if risk:
            findings.append(risk)

    for item in findings:
        item.setdefault("termId", snapshot["termId"])

    # 同一班级同一关卡的低提交率若已由「下滑」覆盖，则去重
    dropped = {(f["classId"], f["levelId"]) for f in findings
               if f["kind"] == "submit_rate_drop"}
    findings = [f for f in findings
                if not (f["kind"] == "low_submit_rate" and (f["classId"], f["levelId"]) in dropped)]

    order = {"danger": 0, "warning": 1}
    findings.sort(key=lambda f: (order.get(f["severity"], 2), f["kind"], f["className"],
                                 f["levelId"] or ""))
    return findings[:settings.PATROL_MAX_FINDINGS]


def _detect_level_anomalies(snapshot: dict[str, Any], class_id: str, class_name: str,
                            student_ids: list[str], levels: list[dict[str, Any]],
                            source: str) -> list[dict[str, Any]]:
    """逐关卡检测提交率下滑、卡关与尝试尖峰。"""
    out: list[dict[str, Any]] = []
    size = len(student_ids)
    window_start = snapshot["windowStart"]
    prev_start = snapshot["prevStart"]
    attempts = snapshot["attempts"]
    progress = snapshot["progress"]
    class_of = snapshot["classOf"]

    # 每名学生的「当前关卡」：按顺序第一个未完成的基础关
    frontier: Counter[str] = Counter()
    for uid in student_ids:
        for level in levels:
            row = progress.get((uid, level["id"]))
            if not row or row["status"] != "completed":
                frontier[level["id"]] += 1
                break

    for level in levels:
        lid = level["id"]
        recent = [a for a in attempts
                  if a["levelId"] == lid and class_of.get(a["userId"]) == class_id
                  and a["createdAt"] >= window_start]
        prev = [a for a in attempts
                if a["levelId"] == lid and class_of.get(a["userId"]) == class_id
                and prev_start <= a["createdAt"] < window_start]
        recent_users = {a["userId"] for a in recent}
        prev_users = {a["userId"] for a in prev}
        recent_rate, prev_rate = len(recent_users) / size, len(prev_users) / size
        label = _level_label(level)
        metrics = {
            "source": source, "classSize": size,
            "recentRate": round(recent_rate, 4), "prevRate": round(prev_rate, 4),
            "recentStudents": len(recent_users), "prevStudents": len(prev_users),
            "frontierCount": frontier.get(lid, 0),
        }

        # 1) 提交率下滑
        completed_before = sum(
            1 for uid in student_ids
            if (row := progress.get((uid, lid))) and row["status"] == "completed"
            and (row["completedAt"] is None or row["completedAt"] < prev_start)
        )
        old_level = completed_before / size >= 0.95
        if (not old_level and prev_rate >= settings.PATROL_DROP_PREV_MIN
                and recent_rate <= prev_rate - settings.PATROL_DROP_ABS
                and recent_rate <= prev_rate * settings.PATROL_DROP_RATIO):
            lagging = _lagging_ids(student_ids, lid, recent_users, progress)
            out.append({
                "classId": class_id, "className": class_name,
                "levelId": lid, "levelTitle": level["title"],
                "kind": "submit_rate_drop",
                "severity": "danger" if recent_rate <= 0.30 else "warning",
                "title": f"{label}提交率从 {_pct(prev_rate)} 掉到 {_pct(recent_rate)}",
                "detail": (f"{class_name} 在最近 {settings.PATROL_LOOKBACK_DAYS} 天内"
                           f"{label}「{level['title']}」的提交率由 {_pct(prev_rate)} 降至 "
                           f"{_pct(recent_rate)}（{len(recent_users)}/{size} 人提交）。"),
                "metrics": {**metrics, "laggingStudentIds": lagging,
                            "laggingCount": len(lagging)},
                "fingerprint": _fingerprint(snapshot["termId"], class_id, lid,
                                            "submit_rate_drop"),
            })

        # 2) 卡关：至少 3 人停在这一关，且近期提交率低
        frontier_count = frontier.get(lid, 0)
        if (frontier_count >= 3 and recent_rate < 0.30
                and not any(f["levelId"] == lid and f["kind"] == "submit_rate_drop"
                            for f in out)):
            lagging = _lagging_ids(student_ids, lid, recent_users, progress)
            out.append({
                "classId": class_id, "className": class_name,
                "levelId": lid, "levelTitle": level["title"],
                "kind": "low_submit_rate", "severity": "warning",
                "title": (f"{label}有 {frontier_count} 名学生停滞，近 "
                          f"{settings.PATROL_LOOKBACK_DAYS} 天提交率仅 {_pct(recent_rate)}"),
                "detail": (f"{class_name} 有 {frontier_count} 名学生的当前关卡停在"
                           f"{label}「{level['title']}」，最近 {settings.PATROL_LOOKBACK_DAYS} 天"
                           f"仅 {len(recent_users)}/{size} 人提交。"),
                "metrics": {**metrics, "laggingStudentIds": lagging,
                            "laggingCount": len(lagging)},
                "fingerprint": _fingerprint(snapshot["termId"], class_id, lid,
                                            "low_submit_rate"),
            })

        # 3) 尝试次数尖峰 / 错题率高
        judged = [a for a in recent if a["correct"] is not None]
        errors = [a for a in judged if not a["correct"]]
        error_rate = len(errors) / len(judged) if judged else 0.0
        avg_attempts = len(recent) / len(recent_users) if recent_users else 0.0
        spike = len(recent_users) >= 3 and avg_attempts >= settings.PATROL_ATTEMPT_SPIKE
        error_heavy = (len(judged) >= settings.PATROL_MIN_SAMPLES
                       and error_rate >= settings.PATROL_ERROR_RATE)
        if spike or error_heavy:
            out.append({
                "classId": class_id, "className": class_name,
                "levelId": lid, "levelTitle": level["title"],
                "kind": "attempt_spike",
                "severity": "danger" if spike and error_heavy else "warning",
                "title": (f"{label}尝试 {len(recent)} 次，涉及 {len(recent_users)} 人，"
                          f"错误率 {_pct(error_rate)}"),
                "detail": (f"{class_name} 在最近 {settings.PATROL_LOOKBACK_DAYS} 天对"
                           f"{label}「{level['title']}」共尝试 {len(recent)} 次，"
                           f"人均 {avg_attempts:.1f} 次，已判分尝试错误率 {_pct(error_rate)}。"),
                "metrics": {**metrics, "attempts": len(recent),
                            "avgAttempts": round(avg_attempts, 2),
                            "judged": len(judged), "errorRate": round(error_rate, 4),
                            "answerDistribution": _answer_distribution(errors),
                            "correctAnswer": str((level.get("question") or {})
                                                 .get("correctAnswer", ""))},
                "fingerprint": _fingerprint(snapshot["termId"], class_id, lid,
                                            "attempt_spike"),
            })
    return out


def _lagging_ids(student_ids: list[str], level_id: str,
                 recent_users: set[str], progress: dict) -> list[str]:
    """该关未完成且近期没有提交的学生（本地推送对象）。"""
    out = []
    for uid in student_ids:
        if uid in recent_users:
            continue
        row = progress.get((uid, level_id))
        if not row or row["status"] != "completed":
            out.append(uid)
    return sorted(out)


def _answer_distribution(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """错误选项分布：按出现次数倒序，最多 5 项。"""
    counter = Counter((a["answer"] or "（空）")[:80] for a in errors)
    total = sum(counter.values()) or 1
    return [{"answer": ans, "count": n, "ratio": round(n / total, 4)}
            for ans, n in counter.most_common(5)]


def _detect_code_scores(snapshot: dict[str, Any], class_id: str, class_name: str,
                        student_ids: list[str], source: str) -> list[dict[str, Any]]:
    """代码题低分检测：按关卡聚合已判分提交。"""
    ids = set(student_ids)
    graded = [s for s in snapshot["submissions"]
              if s["studentId"] in ids and s["status"] == "graded"
              and s["score"] is not None]
    by_level: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sub in graded:
        by_level[sub["levelId"]].append(sub)

    out = []
    for level_id, rows in by_level.items():
        if len(rows) < settings.PATROL_MIN_SAMPLES:
            continue
        low = [r for r in rows
               if r["score"] < r["maxScore"] * settings.PATROL_LOW_SCORE_RATE]
        rate = len(low) / len(rows)
        if rate < 0.50:
            continue
        level = next((lv for lv in snapshot["levels"] if lv["id"] == level_id), None)
        label = _level_label(level) if level else "代码题"
        title = level["title"] if level else "代码题"
        comments: list[str] = []
        for row in low:
            text = (row["aiComment"] or row["comment"] or "").strip()
            if text and text not in comments:
                comments.append(text[:160])
            if len(comments) >= 3:
                break
        out.append({
            "classId": class_id, "className": class_name,
            "levelId": level_id, "levelTitle": title,
            "kind": "low_score_rate",
            "severity": "danger" if rate >= 0.75 else "warning",
            "title": f"{label}代码题低分率 {_pct(rate)}（{len(low)}/{len(rows)} 份）",
            "detail": (f"{class_name} 在{label}「{title}」的 {len(rows)} 份已判分提交中，"
                       f"{len(low)} 份低于满分 {settings.PATROL_LOW_SCORE_RATE:.0%}。"),
            "metrics": {"source": source, "classSize": len(student_ids),
                        "sampleCount": len(rows), "lowCount": len(low),
                        "lowRate": round(rate, 4),
                        "avgScore": round(sum(r["score"] for r in rows) / len(rows), 1),
                        "maxScore": rows[0]["maxScore"], "comments": comments},
            "fingerprint": _fingerprint(snapshot["termId"], class_id, level_id,
                                        "low_score_rate"),
        })
    return out


def _detect_risk_students(snapshot: dict[str, Any], class_id: str,
                          student_ids: list[str],
                          levels: list[dict[str, Any]]) -> dict[str, Any] | None:
    """落后学生：窗口内零尝试且基础关完成率低。"""
    class_of = snapshot["classOf"]
    recent_users = {a["userId"] for a in snapshot["attempts"]
                    if class_of.get(a["userId"]) == class_id
                    and a["createdAt"] >= snapshot["windowStart"]}
    progress = snapshot["progress"]
    total_levels = len(levels) or 1
    lagging = []
    for uid in student_ids:
        if uid in recent_users:
            continue
        done = sum(1 for lv in levels
                   if (row := progress.get((uid, lv["id"]))) and row["status"] == "completed")
        if done / total_levels < settings.PATROL_RISK_PROGRESS:
            lagging.append(uid)
    if not lagging:
        return None
    size = len(student_ids)
    class_name = snapshot["classNames"].get(class_id, class_id)
    return {
        "termId": snapshot["termId"],
        "classId": class_id, "className": class_name,
        "levelId": None, "levelTitle": "",
        "kind": "risk_students",
        "severity": "danger" if len(lagging) / size >= 0.30 else "warning",
        "title": (f"{class_name}有 {len(lagging)} 名学生近 "
                  f"{settings.PATROL_LOOKBACK_DAYS} 天未提交且进度落后"),
        "detail": (f"{class_name} 共 {size} 人，其中 {len(lagging)} 人最近 "
                   f"{settings.PATROL_LOOKBACK_DAYS} 天没有任何闯关记录，"
                   f"且基础关完成率低于 {settings.PATROL_RISK_PROGRESS:.0%}。"),
        "metrics": {"source": snapshot["source"], "classSize": size,
                    "laggingCount": len(lagging), "studentIds": sorted(lagging)},
        "fingerprint": _fingerprint(snapshot["termId"], class_id, None, "risk_students"),
    }
