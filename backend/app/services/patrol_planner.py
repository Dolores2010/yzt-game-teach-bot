"""巡检的「规划」层：Prompt 组装、容错解析、校验、规则兜底与确定性下限。

送进大模型的只有**聚合指标**（异常类型、严重度、班级名、关卡名、比例、计数、
错误选项分布），**不含学生姓名、学号、代码或名单**。异常在提示词里用
``f1/f2...`` 引用，避免把数据库 ID 暴露给模型，也避免模型编造 ID。

设计原则与批阅智能体一致：**确定性规则可以否决模型，反之不行。**
每个 ``severity="danger"`` 的异常必须至少产生一条教师预警；模型漏掉时由
:func:`apply_floor` 补齐。模型不可用时全部退化为规则规划，巡检本身不失败。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Dict, List, Tuple

from app.core import llm
from app.core.config import settings
from app.core.embeddings import OllamaError

logger = logging.getLogger("yzt")

ACTION_TYPES = {"alert_teacher", "ingest_knowledge", "push_material", "observe"}

#: 规则规划的动作映射：异常类型 -> [(动作, 理由)]
RULE_MAP: dict[str, list[tuple[str, str]]] = {
    "submit_rate_drop": [
        ("alert_teacher", "提交率显著下滑，需教师确认是否教学安排或学生状态异常"),
        ("push_material", "给未完成该关且近期无提交的学生推送相关资料"),
    ],
    "low_submit_rate": [
        ("alert_teacher", "多名学生停滞在同一关，需教师介入排查卡点"),
    ],
    "attempt_spike": [
        ("ingest_knowledge", "高频错误可沉淀为知识条目，供课堂小助手直接答疑"),
        ("alert_teacher", "尝试次数或错误率异常，需教师关注题目难度与讲解"),
    ],
    "low_score_rate": [
        ("alert_teacher", "代码题低分率偏高，需教师复核评分要点与共性错误"),
        ("ingest_knowledge", "把低分共性错误整理为知识条目，减少重复答疑"),
    ],
    "risk_students": [
        ("push_material", "给近一周无提交且进度落后的学生推送复习资料"),
    ],
}

PLANNER_PROMPT = (
    "你是《智能体应用开发》课程的每日学情巡检规划器。你只看到聚合统计，"
    "看不到任何学生姓名、学号或代码。请判断每处异常应执行哪些动作。\n"
    "可用动作：\n"
    "- alert_teacher：给该班任课教师发站内预警（严重异常必须使用）；\n"
    "- ingest_knowledge：把该关高频错误汇总成一条知识条目写入课程知识库；\n"
    "- push_material：给未完成该关且近期无提交的落后学生推送相关资料；\n"
    "- observe：仅记录，不产生通知。\n"
    "约束：\n"
    "1. 每个 severity=danger 的异常至少规划一条 alert_teacher。\n"
    "2. 只在确有依据时规划动作；理由必须具体，说明为什么做、期望解决什么。\n"
    "3. 最多规划 {max_actions} 条动作；同一异常的同一动作不要重复。\n"
    "4. 参考【近期记忆】：冷却期内已执行过的同类动作会被系统跳过，不要为了凑数重复。\n"
    "5. 只输出一个 JSON 对象，不要解释、不要 Markdown 代码块。格式：\n"
    '{{"actions": [{{"findingId": "f1", "action": "alert_teacher", '
    '"rationale": "理由", "params": {{}}}}]}}'
)


def planner_view(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把异常裁剪成可外发的聚合视图（剥离学生 ID 等隐私字段）。"""
    views = []
    for index, finding in enumerate(findings, 1):
        metrics = dict(finding.get("metrics") or {})
        metrics.pop("studentIds", None)
        metrics.pop("laggingStudentIds", None)
        views.append({
            "ref": f"f{index}",
            "kind": finding.get("kind"),
            "severity": finding.get("severity"),
            "className": finding.get("className"),
            "levelId": finding.get("levelId"),
            "levelTitle": finding.get("levelTitle"),
            "title": finding.get("title"),
            "detail": finding.get("detail"),
            "metrics": metrics,
        })
    return views


def build_messages(views: List[Dict[str, Any]],
                   memory: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """组装规划 Prompt：动作目录 + 异常视图 + 近期记忆。"""
    payload = {
        "findings": views,
        "memory": memory[-settings.PATROL_MEMORY_RUNS:],
    }
    return [
        {"role": "system", "content": PLANNER_PROMPT.format(
            max_actions=settings.PATROL_MAX_ACTIONS)},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def parse_plan(raw: str) -> List[Any]:
    """从模型输出中容错提取 actions 数组；解析失败抛 ValueError。"""
    match = re.search(r"\{.*\}", (raw or "").strip(), re.DOTALL)
    if not match:
        raise ValueError("规划未返回 JSON")
    data = json.loads(match.group(0))
    actions = data.get("actions") if isinstance(data, dict) else None
    if not isinstance(actions, list):
        raise ValueError("规划 JSON 缺少 actions 数组")
    return actions


def validate_plan(items: List[Any], refs: set[str],
                  max_actions: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """校验并去重模型规划，返回 ``(采纳, 拒绝)``，拒绝项带原因供日志展示。"""
    accepted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    seen: set[Tuple[str, str]] = set()

    for item in items:
        if not isinstance(item, dict):
            rejected.append({"item": item, "reason": "动作不是对象"})
            continue
        ref = str(item.get("findingId", "")).strip()
        action = str(item.get("action", "")).strip()
        rationale = str(item.get("rationale", "")).strip()
        params = item.get("params") if isinstance(item.get("params"), dict) else {}

        if ref not in refs:
            rejected.append({"item": item, "reason": f"未知异常引用 {ref or '（空）'}"})
        elif action not in ACTION_TYPES:
            rejected.append({"item": item, "reason": f"未知动作 {action or '（空）'}"})
        elif len(rationale) < 4:
            rejected.append({"item": item, "reason": "缺少可解释的规划理由"})
        elif (ref, action) in seen:
            rejected.append({"item": item, "reason": "同一异常的同一动作重复"})
        elif len(accepted) >= max_actions:
            rejected.append({"item": item, "reason": f"超过单次动作上限 {max_actions}"})
        else:
            seen.add((ref, action))
            accepted.append({"findingId": ref, "action": action,
                             "rationale": rationale, "params": params})
    return accepted, rejected


def rule_plan(views: List[Dict[str, Any]],
              max_actions: int) -> List[Dict[str, Any]]:
    """确定性规则规划：LLM 关闭 / 超时 / 输出不可解析时使用。"""
    actions: List[Dict[str, Any]] = []
    for view in views:
        for action, rationale in RULE_MAP.get(str(view.get("kind")), []):
            actions.append({"findingId": view["ref"], "action": action,
                            "rationale": f"规则兜底：{rationale}", "params": {}})
            if len(actions) >= max_actions:
                return actions
    return actions


def apply_floor(accepted: List[Dict[str, Any]],
                views: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """确定性下限：每个危险级异常至少有一条 alert_teacher。

    返回补齐后的动作与新增说明。补进来的动作不受 ``PATROL_MAX_ACTIONS``
    约束——安全下限优先于数量上限。
    """
    alerted = {a["findingId"] for a in accepted if a["action"] == "alert_teacher"}
    added: List[str] = []
    for view in views:
        if view.get("severity") != "danger" or view["ref"] in alerted:
            continue
        accepted.append({
            "findingId": view["ref"], "action": "alert_teacher",
            "rationale": "确定性兜底：危险级异常必须通知教师，模型未规划该动作。",
            "params": {},
        })
        added.append(view["ref"])
    return accepted, added


async def plan(views: List[Dict[str, Any]],
               memory: List[Dict[str, Any]]) -> Dict[str, Any]:
    """执行规划，返回 ``{planner, actions, rejected, floorAdded, reason, elapsedMs}``。

    任何异常都退化为规则规划，**绝不抛给巡检主循环**。
    """
    started = time.perf_counter()
    refs = {v["ref"] for v in views}
    max_actions = settings.PATROL_MAX_ACTIONS

    def result(planner: str, actions: List[Dict[str, Any]], rejected: List[Dict[str, Any]],
               reason: str, added: List[str] | None = None) -> Dict[str, Any]:
        return {"planner": planner, "actions": actions, "rejected": rejected,
                "floorAdded": added or [], "reason": reason,
                "elapsedMs": int((time.perf_counter() - started) * 1000)}

    if not views:
        return result("none", [], [], "本次未发现异常，无需规划")

    rule_actions = rule_plan(views, max_actions)
    if not settings.PATROL_LLM_ENABLED:
        actions, added = apply_floor(list(rule_actions), views)
        return result("rule", actions, [], "PATROL_LLM_ENABLED=false，使用规则规划", added)
    if settings.CHAT_BACKEND == "local":
        actions, added = apply_floor(list(rule_actions), views)
        return result("rule", actions, [], "CHAT_BACKEND=local，无可用大模型，使用规则规划", added)

    try:
        raw = await asyncio.wait_for(
            llm.chat(build_messages(views, memory)),
            timeout=settings.PATROL_AGENT_TIMEOUT,
        )
        accepted, rejected = validate_plan(parse_plan(raw), refs, max_actions)
        if not accepted:
            actions, added = apply_floor(list(rule_actions), views)
            return result("rule", actions, rejected,
                          "模型未给出可采纳动作，已退回规则规划", added)
        actions, added = apply_floor(accepted, views)
        reason = (f"大模型规划 {len(accepted) + len(rejected)} 条，采纳 {len(accepted)} 条、"
                  f"拒绝 {len(rejected)} 条")
        if added:
            reason += f"；确定性下限补充 {len(added)} 条教师预警"
        logger.info("巡检规划完成：%s", reason)
        return result("llm", actions, rejected, reason, added)
    except (asyncio.TimeoutError, OllamaError, ValueError, json.JSONDecodeError,
            TypeError) as exc:
        actions, added = apply_floor(list(rule_actions), views)
        return result("rule", actions, [], f"大模型规划不可用（{exc}），已退回规则规划", added)
    except Exception as exc:  # 兜底：规划失败不能拖垮巡检
        logger.exception("巡检规划异常")
        actions, added = apply_floor(list(rule_actions), views)
        return result("rule", actions, [], f"规划异常（{exc}），已退回规则规划", added)
