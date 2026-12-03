"""代码题批阅的「评判」环节：Prompt 组装与模型输出解析。

从 :mod:`app.services.grading_agent` 拆出，让主循环只保留
「感知 → 行动 → 评判 → 自评 → 决策 → 落库」的骨架。

本模块不做任何决策，只负责：把证据整理成 Prompt、把模型的自然语言输出
还原成可校验的结构化评分。解析不出结构即抛 ``ValueError``，由主循环降级
为流转教师——**宁可不给分，也不猜分**。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from app.db.models.grading import CodeSubmission

JUDGE_PROMPT = (
    "你是《智能体应用开发》课程的代码题批阅助教。请依据【评分要点】逐项评判学生代码，"
    "只输出一个 JSON 对象，不要任何解释、不要 Markdown 代码块。格式：\n"
    '{{"criteria": [{{"name": "要点名", "maxScore": 10, "score": 8, '
    '"evidence": "第12-18行", "reason": "扣分原因"}}], '
    '"totalScore": 24, "comment": "给学生的评语", "confidence": 0.8, '
    '"concerns": ["存疑之处"]}}\n'
    "要求：\n"
    "1. criteria 必须与【评分要点】逐条一一对应，名称与满分原样照抄，不得增删或改写。\n"
    "2. evidence 必须指向学生代码中的具体位置或片段；找不到依据就给 0 分并说明。\n"
    "3. totalScore 为各项得分之和，且不得超过总满分 {max_score}。\n"
    "4. confidence 是你对本次评分的把握（0~1）。以下情况必须给出**低于 0.6** 的值："
    "题意存在多种合理实现、评分要点过于笼统、代码逻辑你无法确认对错、"
    "或【工具观察】与你的判断相互矛盾。宁可偏低，也不要高估。\n"
    "5. concerns 列出你拿不准的地方；没有则给空数组。\n"
    "6. comment 面向学生，说明得分点与改进方向，200 字以内，纯文本不要 Markdown。"
)


def clamp(value: float, low: float, high: float) -> float:
    """把数值夹在闭区间内，防止模型给出越界分数或置信度。"""
    return max(low, min(high, value))


def parse_verdict(raw: str, max_score: int) -> Dict[str, Any]:
    """解析模型返回的评分 JSON；容忍代码块包裹与前后多余文字。

    与 :func:`app.services.rag_retrieval._parse_intent` 同一套容错手法。
    解析不出结构即抛 ``ValueError``，由调用方降级为流转教师。
    """
    match = re.search(r"\{.*\}", raw.strip(), re.DOTALL)
    if not match:
        raise ValueError("评分未返回 JSON")
    data = json.loads(match.group(0))

    criteria: List[Dict[str, Any]] = []
    for item in data.get("criteria") or []:
        if not isinstance(item, dict):
            continue
        criteria.append({
            "name": str(item.get("name", "")).strip(),
            "maxScore": int(item.get("maxScore") or 0),
            "score": int(clamp(float(item.get("score") or 0), 0, max_score)),
            "evidence": str(item.get("evidence", "")).strip(),
            "reason": str(item.get("reason", "")).strip(),
        })
    total = data.get("totalScore")
    if total is None:
        total = sum(c["score"] for c in criteria)
    return {
        "criteria": criteria,
        "totalScore": int(clamp(float(total), 0, max_score)),
        "comment": str(data.get("comment", "")).strip(),
        "confidence": clamp(float(data.get("confidence") or 0.0), 0.0, 1.0),
        "concerns": [str(c).strip() for c in (data.get("concerns") or []) if str(c).strip()],
    }


def build_messages(sub: CodeSubmission, criteria: List[Dict[str, Any]],
                   observations: Dict[str, Any]) -> List[Dict[str, str]]:
    """组装评判 Prompt：题干 + 评分要点 + 课程资料依据 + 工具观察 + 学生代码。"""
    rubric_text = "\n".join(
        f"{i}. {c['name']}（满分 {c['maxScore']} 分）" for i, c in enumerate(criteria, 1)
    ) or "（无）"
    excerpts = observations.get("rubricExcerpts") or []
    material = ("\n\n【课程资料依据】\n" + "\n---\n".join(excerpts)) if excerpts else ""
    static = observations.get("static") or {}
    observed = (
        f"语法检查：{'通过' if static.get('syntaxOk') else static.get('syntaxError')}"
        f"（{'已用解析器校验' if static.get('syntaxChecked') else '仅括号配对，弱信号'}）；"
        f"有效代码 {static.get('lineCount', 0)} 行；空函数体 {static.get('emptyBodies', 0)} 处；"
        f"占位符残留：{'有' if static.get('hasTodo') else '无'}"
    )
    user_content = (
        f"【题目】\n{sub.questionTitle}\n\n"
        f"【总满分】\n{sub.maxScore}\n\n"
        f"【评分要点】\n{rubric_text}{material}\n\n"
        f"【工具观察】\n{observed}\n\n"
        f"【学生代码】\n{sub.code}\n\n"
        "请据此逐项评分。"
    )
    return [
        {"role": "system", "content": JUDGE_PROMPT.format(max_score=sub.maxScore)},
        {"role": "user", "content": user_content},
    ]
