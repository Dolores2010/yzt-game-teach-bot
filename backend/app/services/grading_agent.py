"""代码题批阅智能体。

一次批阅是一个完整的决策闭环：

    感知（题目 / 评分要点 / 学生代码）
      → 行动（按需调用 grading_tools 的工具收集证据）
      → 评判（大模型按评分要点逐项打分）
      → 自评（模型给出置信度）
      → 决策（安全闸校验 → 自动定分 或 主动流转教师）
      → 落库（结论 + 完整决策轨迹）

**设计要点：确定性规则可以否决大模型，反之不行。** 模型只负责「这份代码实现得
怎么样」这类主观判断；而「学生根本没动模板」「与他人代码高度雷同」「语法都没通过
却给了高分」「压根没有评分依据」这些**可验证的客观事实**由工具给出，一旦命中就
强制流转教师，无论模型多自信。教学场景里误判一个分的代价远高于多让教师看一眼。

**任何异常都不抛给调用方**：批阅失败即 ``ai_action="failed"``，提交保持 pending
等待人工，绝不出现「模型挂了却静默给分」。
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from time import perf_counter
from typing import Any, Dict, List, Optional, Tuple

from app.core import llm
from app.core.concurrency import KeyedLock, LockBusy
from app.core.config import settings
from app.core.embeddings import OllamaError
from app.db.models.grading import CodeSubmission
from app.db.models.level import Level, LevelProgress
from app.db.session import session_scope
from app.services import grading_judge as judge
from app.services import grading_tools as tools
from app.services.badge_service import evaluate_badges

logger = logging.getLogger("yzt")

#: 同一份提交只允许一个批阅在跑：自动批阅与教师手动重跑可能同时触发，
#: 两个流程会互相覆盖分数与决策轨迹。按 submission_id 分段，不同提交并行。
_review_locks = KeyedLock()


def _decide(verdict: Dict[str, Any], observations: Dict[str, Any],
            has_rubric: bool) -> Dict[str, Any]:
    """安全闸 + 置信度判定，返回最终决策。

    红旗全部来自工具给出的**客观事实**，命中即强制流转教师；只有在完全没有红旗、
    且模型自评置信度达标时才允许自动定分。
    """
    red_flags: List[str] = []

    template = observations.get("template") or {}
    if template.get("applicable") and template.get("diff") is not None:
        if template["diff"] < settings.GRADING_TEMPLATE_DIFF_MIN:
            red_flags.append(
                f"与代码模板差异仅 {template['diff']:.0%}（下限 "
                f"{settings.GRADING_TEMPLATE_DIFF_MIN:.0%}），学生可能未作答"
            )

    peer = observations.get("peer") or {}
    if peer.get("maxSimilarity", 0.0) >= settings.GRADING_PEER_SIMILARITY_MAX:
        red_flags.append(
            f"与「{peer.get('peerName') or '其他学生'}」的提交相似度 "
            f"{peer['maxSimilarity']:.0%}，涉及学术诚信，须教师裁定"
        )

    static = observations.get("static") or {}
    if static.get("syntaxChecked") and not static.get("syntaxOk"):
        if verdict["totalScore"] > 0:
            red_flags.append(
                f"语法解析失败（{static.get('syntaxError')}）但模型仍给了 "
                f"{verdict['totalScore']} 分，证据自相矛盾"
            )
    if static.get("onlyComments"):
        red_flags.append("提交内容只有注释，没有可执行代码")

    confidence = verdict["confidence"]
    if not has_rubric:
        # 无评分依据时置信度封顶：模型此时是在凭先验打分，不足以自动定分
        confidence = min(confidence, settings.GRADING_AUTO_CONFIDENCE - 0.01)
        red_flags.append("关卡未配置评分要点且课程资料中未检索到评分依据")

    if red_flags:
        reason = "；".join(red_flags)
        return {"action": "needs_review", "confidence": confidence,
                "threshold": settings.GRADING_AUTO_CONFIDENCE,
                "redFlags": red_flags, "reason": f"命中安全闸，已流转教师：{reason}"}
    if confidence >= settings.GRADING_AUTO_CONFIDENCE:
        return {"action": "auto_graded", "confidence": confidence,
                "threshold": settings.GRADING_AUTO_CONFIDENCE, "redFlags": [],
                "reason": f"无红旗且自评置信度 {confidence:.2f} 达标，自动定分"}
    return {"action": "needs_review", "confidence": confidence,
            "threshold": settings.GRADING_AUTO_CONFIDENCE, "redFlags": [],
            "reason": (f"自评置信度 {confidence:.2f} 低于阈值 "
                       f"{settings.GRADING_AUTO_CONFIDENCE:.2f}，主动流转教师复核")}


def sync_progress_score(db, submission: CodeSubmission) -> None:
    """把批阅得分回写到学生的闯关进度。

    代码题提交时先记 0 分（评分尚未产生），批阅定分后必须回写，否则智能体的
    评分永远进不了学生成绩。教师手动评分时走同一函数，保证两条路径一致。
    """
    if submission.score is None:
        return
    progress = db.query(LevelProgress).filter(
        LevelProgress.userId == submission.studentId,
        LevelProgress.levelId == submission.levelId,
        LevelProgress.termId == submission.termId,
    ).first()
    if progress is None:
        return
    progress.score = submission.score
    db.flush()
    # 代码题分数到位后才可能满足「满分」等成就条件，回写后立即补判
    evaluate_badges(db, submission.studentId, submission.termId)


async def _run_tools(db, sub: CodeSubmission, level: Optional[Level],
                     trace: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], bool]:
    """依次调用工具收集证据，返回 ``(观察结果, 评分要点, 是否有评分依据)``。"""
    def record(tool: str, observation: str, detail: Any, started: float) -> None:
        trace.append({"step": len(trace) + 1, "tool": tool, "observation": observation,
                      "detail": detail, "elapsedMs": int((perf_counter() - started) * 1000)})

    observations: Dict[str, Any] = {}

    started = perf_counter()
    criteria = tools.fetch_rubric(level)
    has_rubric = bool(criteria)
    record("fetch_rubric",
           f"关卡配置中读到 {len(criteria)} 条评分要点" if criteria else "关卡未配置评分要点",
           criteria, started)

    # 仅在组长未配置时才检索——这是「按观察结果决定下一步」的分支，不是固定流水线
    if not criteria:
        started = perf_counter()
        retrieved = await tools.retrieve_rubric(sub.questionTitle, sub.maxScore, sub.termId)
        has_rubric = retrieved["hit"]
        criteria = retrieved["criteria"]
        observations["rubricSources"] = retrieved.get("sources") or []
        observations["rubricExcerpts"] = retrieved.get("excerpts") or []
        record("retrieve_rubric",
               (f"从课程资料检索到评分依据（{len(retrieved['sources'])} 处出处），已生成通用评分档"
                if retrieved["hit"] else "课程资料中未检索到与本题相关的评分依据"),
               retrieved.get("sources"), started)

    started = perf_counter()
    language = tools.detect_language(sub.code, sub.questionTitle)
    static = tools.static_check(sub.code, language)
    observations["static"] = static
    record("static_check",
           (f"语言推断为 {language}；"
            + ("语法解析通过" if static["syntaxOk"] else f"语法检查未通过（{static['syntaxError']}）")
            + f"；有效代码 {static['lineCount']} 行"
            + (f"；检出 {static['emptyBodies']} 处空函数体" if static["emptyBodies"] else "")
            + ("；残留 TODO 占位" if static["hasTodo"] else "")),
           static, started)

    started = perf_counter()
    template = tools.template_diff(sub.code, (level.question or {}).get("codeTemplate", "") if level else "")
    observations["template"] = template
    record("template_diff",
           (f"相对代码模板的改动度 {template['diff']:.0%}" if template["applicable"]
            else "本题未配置代码模板，跳过比对"),
           template, started)

    started = perf_counter()
    peer = tools.peer_similarity(db, sub)
    observations["peer"] = peer
    record("peer_similarity",
           (f"与 {peer['comparedCount']} 份同题提交比对，最高相似度 {peer['maxSimilarity']:.0%}"
            if peer["comparedCount"] else "本题暂无其他学生提交，跳过比对"),
           peer, started)

    return observations, criteria, has_rubric


def _persist_failure(sub: CodeSubmission, trace: List[Dict[str, Any]], reason: str) -> Dict[str, Any]:
    """批阅失败：只记录原因，保持 pending 等待人工，绝不落分。"""
    decision = {"action": "failed", "confidence": None, "redFlags": [], "reason": reason}
    sub.aiAction = "failed"
    sub.aiScore = None
    sub.aiConfidence = None
    sub.aiGradedAt = datetime.now()
    sub.aiTrace = json.dumps({"steps": trace, "decision": decision}, ensure_ascii=False)
    logger.warning("提交 %s 批阅失败，已保持待批阅：%s", sub.id, reason)
    return decision


async def review(submission_id: str) -> Dict[str, Any]:
    """批阅一份代码提交，返回决策结果 dict。全程不抛异常。"""
    started_at = perf_counter()
    with session_scope() as db:
        sub = db.get(CodeSubmission, submission_id)
        if sub is None:
            return {"action": "failed", "reason": "提交记录不存在"}
        if not settings.GRADING_AI_ENABLED:
            return {"action": "skipped", "reason": "批阅智能体已关闭（GRADING_AI_ENABLED=false）"}

        level = db.get(Level, sub.levelId)
        trace: List[Dict[str, Any]] = []
        try:
            observations, criteria, has_rubric = await _run_tools(db, sub, level, trace)
        except Exception as exc:  # 工具层异常同样不能让批阅静默给分
            logger.exception("提交 %s 的证据收集失败", sub.id)
            return _persist_failure(sub, trace, f"证据收集失败：{exc}")

        if settings.CHAT_BACKEND == "local":
            return _persist_failure(sub, trace,
                                    "CHAT_BACKEND=local，未配置可用的大模型，无法评判")

        judge_started = perf_counter()
        try:
            raw = await asyncio.wait_for(
                llm.chat(judge.build_messages(sub, criteria, observations)),
                timeout=settings.GRADING_AGENT_TIMEOUT,
            )
            verdict = judge.parse_verdict(raw, sub.maxScore)
        except (asyncio.TimeoutError, OllamaError, ValueError, json.JSONDecodeError) as exc:
            return _persist_failure(sub, trace, f"大模型评判不可用：{exc}")
        except Exception as exc:
            logger.exception("提交 %s 的评判异常", sub.id)
            return _persist_failure(sub, trace, f"评判异常：{exc}")

        trace.append({
            "step": len(trace) + 1, "tool": "llm_judge",
            "observation": (f"按 {len(verdict['criteria'])} 条要点逐项评分，合计 "
                            f"{verdict['totalScore']}/{sub.maxScore}，自评置信度 "
                            f"{verdict['confidence']:.2f}"),
            "detail": verdict,
            "elapsedMs": int((perf_counter() - judge_started) * 1000),
        })

        decision = _decide(verdict, observations, has_rubric)
        trace.append({"step": len(trace) + 1, "tool": "decide",
                      "observation": decision["reason"], "detail": decision, "elapsedMs": 0})

        sub.aiScore = verdict["totalScore"]
        sub.aiConfidence = decision["confidence"]
        sub.aiAction = decision["action"]
        sub.aiComment = verdict["comment"]
        sub.aiGradedAt = datetime.now()
        sub.aiTrace = json.dumps({
            "model": settings.LLM_CHAT_MODEL,
            "durationMs": int((perf_counter() - started_at) * 1000),
            # 逐项评分与存疑项提到顶层，教师端直接渲染，不必从 steps 里翻 detail
            "criteria": verdict["criteria"],
            "concerns": verdict["concerns"],
            "steps": trace,
            "decision": decision,
        }, ensure_ascii=False)

        if decision["action"] == "auto_graded":
            sub.score = verdict["totalScore"]
            sub.comment = verdict["comment"]
            sub.status = "graded"
            sub.gradedBy = "ai"
            db.flush()
            sync_progress_score(db, sub)
        logger.info("提交 %s 批阅完成：%s（%s 分，置信度 %.2f）", sub.id,
                    decision["action"], verdict["totalScore"], decision["confidence"] or 0.0)
        return decision


def review_sync(submission_id: str) -> Dict[str, Any]:
    """同步包装，返回决策结果。

    供两处调用：``BackgroundTasks`` 的后台批阅、以及教师手动重跑的同步路由。
    两者都由 FastAPI 放在线程池里执行，线程内没有运行中的事件循环，
    ``asyncio.run`` 可安全使用，同时避免批阅的阻塞 DB 操作卡住事件循环。
    """
    try:
        with _review_locks.acquire(submission_id, blocking=False):
            return asyncio.run(review(submission_id))
    except LockBusy:
        logger.info("提交 %s 已有批阅任务在运行，本次跳过", submission_id)
        return {"action": "skipped", "reason": "该提交正在批阅中，请稍后刷新"}
    except Exception as exc:  # 后台任务的异常无人接收，必须就地记录
        logger.exception("批阅任务异常：%s", submission_id)
        return {"action": "failed", "reason": f"批阅任务异常：{exc}"}
