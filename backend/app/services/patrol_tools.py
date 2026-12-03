"""巡检的「工具」层：教师预警、知识入库、资料推送、仅观察。

所有工具都在**本地**执行，不外发任何数据：收件人、学生对象与资料选择均由
数据库和本地向量库解析，LLM 只参与「规划」，不参与「发给谁、发什么」。

每个工具返回统一结构::

    {"status": "executed" | "skipped" | "failed", "result": {...},
     "observation": "给决策日志看的一句话"}

工具内部吸收异常并转为 ``failed``，由主循环记录后继续执行其他动作——
一次动作失败不应让整次巡检失败。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.core.config import settings
from app.db import vector_store
from app.db.models.course import TeamMember
from app.db.models.level import Level
from app.db.models.user import User
from app.db.session import session_scope
from app.services import patrol_notice_store as notice_store
from app.services import patrol_store as store
from app.services.document_processor import chunk_blocks

logger = logging.getLogger("yzt")


async def execute(action: dict[str, Any], run_id: str, term_id: str,
                  finding: dict[str, Any]) -> dict[str, Any]:
    """执行一条规划动作，返回统一结果；任何异常都转为 failed。"""
    kind = action.get("action")
    rationale = action.get("rationale", "")
    try:
        if kind == "alert_teacher":
            return await asyncio.to_thread(_alert_teacher, run_id, term_id, finding, rationale)
        if kind == "ingest_knowledge":
            return await _ingest_knowledge(run_id, term_id, finding, rationale)
        if kind == "push_material":
            return await _push_material(run_id, term_id, finding, rationale)
        if kind == "observe":
            return {"status": "executed", "result": {"observed": True},
                    "observation": "仅记录观察，不产生通知"}
        return {"status": "failed", "result": {"error": f"未知动作 {kind}"},
                "observation": f"未知动作 {kind}"}
    except Exception as exc:  # 工具失败不拖垮整次巡检
        logger.exception("巡检工具执行失败：%s", kind)
        return {"status": "failed", "result": {"error": str(exc)},
                "observation": f"{kind} 执行失败：{exc}"}


# ---------------------------- 教师预警 ----------------------------
def _alert_teacher(run_id: str, term_id: str, finding: dict[str, Any],
                   rationale: str) -> dict[str, Any]:
    """给该班任课教师发预警；班内无教师时回落到课程组长。"""
    recipients = _class_teachers(term_id, finding.get("classId") or "")
    fallback = not recipients
    if fallback:
        with session_scope() as db:
            recipients = [
                (u.id, u.realName) for u in db.execute(select(User).where(
                    User.role == "leader", User.status == "active",
                )).scalars().all()
            ]
    if not recipients:
        return {"status": "skipped", "result": {"sent": 0},
                "observation": "未找到该班任课教师或课程组长，预警未发送"}

    title = f"【巡检预警】{finding['title']}"[:250]
    content = finding.get("detail", "")
    if rationale:
        content = f"{content}\n\n巡检建议：{rationale}"
    sent = deduped = 0
    for user_id, _name in recipients:
        notice_id = notice_store.add_notice(
            run_id, term_id, user_id, "teacher", "alert", title, content,
            payload={"runId": run_id, "classId": finding.get("classId"),
                     "levelId": finding.get("levelId"), "kind": finding.get("kind"),
                     "actionType": "alert_teacher"},
            fingerprint=f"{finding['fingerprint']}:alert",
        )
        sent += 1 if notice_id else 0
        deduped += 0 if notice_id else 1
    mode = "课程组长（该班未分配教师）" if fallback else "任课教师"
    return {
        "status": "executed" if sent else "skipped",
        "result": {"sent": sent, "deduped": deduped, "recipientRole": mode},
        "observation": (f"向{mode}发送 {sent} 条预警"
                        + (f"，{deduped} 条处于冷却期已跳过" if deduped else "")),
    }


def _class_teachers(term_id: str, class_id: str) -> list[tuple[str, str]]:
    """该班任课教师（在读学期团队内匹配 classIds）。SQLite JSON 过滤不可靠，内存筛。"""
    if not class_id:
        return []
    with session_scope() as db:
        members = db.execute(select(TeamMember).where(
            TeamMember.termId == term_id,
            TeamMember.status == "active",
            TeamMember.role == "teacher",
        )).scalars().all()
        user_ids = [m.userId for m in members if class_id in (m.classIds or [])]
        if not user_ids:
            return []
        users = db.execute(select(User).where(
            User.id.in_(user_ids), User.role == "teacher", User.status == "active",
        )).scalars().all()
        return [(u.id, u.realName) for u in users]


# ---------------------------- 知识入库 ----------------------------
def build_digest(finding: dict[str, Any], rationale: str) -> str:
    """确定性生成知识条目正文（不让 LLM 代写，避免把编造内容写进知识库）。"""
    metrics = finding.get("metrics") or {}
    level = finding.get("levelTitle") or finding.get("className") or "学情"
    lines = [
        f"【巡检知识条目】{finding.get('className', '')} · {level}",
        f"生成日期：{datetime.now().strftime('%Y-%m-%d')}",
        f"异常类型：{finding.get('kind')}",
        f"观察结论：{finding.get('detail') or finding.get('title')}",
    ]
    if metrics.get("prevRate") is not None:
        lines.append(f"提交率：前 {settings.PATROL_LOOKBACK_DAYS} 天 "
                     f"{round(metrics['prevRate'] * 100)}% → 近 "
                     f"{settings.PATROL_LOOKBACK_DAYS} 天 "
                     f"{round(metrics.get('recentRate', 0) * 100)}%")
    distribution = metrics.get("answerDistribution") or []
    if distribution:
        lines.append("高频错误选项（按出现次数）：")
        for index, item in enumerate(distribution, 1):
            lines.append(f"{index}. 选项 {item.get('answer')} —— {item.get('count')} 次"
                         f"（占错误 {round(item.get('ratio', 0) * 100)}%）")
    if metrics.get("correctAnswer"):
        lines.append(f"正确答案：{metrics['correctAnswer']}")
    comments = metrics.get("comments") or []
    if comments:
        lines.append("代码题常见问题：")
        lines.extend(f"- {text}" for text in comments)
    if metrics.get("lowRate") is not None:
        lines.append(f"代码题低分率：{round(metrics['lowRate'] * 100)}%"
                     f"（样本 {metrics.get('sampleCount', 0)} 份）")
    if rationale:
        lines.append(f"教学建议：{rationale}")
    return "\n".join(lines)


async def _ingest_knowledge(run_id: str, term_id: str, finding: dict[str, Any],
                            rationale: str) -> dict[str, Any]:
    """把异常与高频错误写成一条知识条目，按 file_id 幂等覆盖。"""
    level_key = finding.get("levelId") or finding.get("classId") or "class"
    file_id = f"patrol:{term_id}:{level_key}"
    doc_name = f"巡检知识：{finding.get('className', '')} · {finding.get('levelTitle') or '学情'}"
    digest = build_digest(finding, rationale)
    chunks = chunk_blocks([{"text": digest, "page": 0}], doc_name)
    # Chroma 是同步调用，必须离开事件循环：删除会扫描全部集合并在磁盘上落改动，
    # 直接跑在事件循环线程上会把整站接口一起卡住。
    await asyncio.to_thread(vector_store.delete_by_file_id, file_id)
    count = await vector_store.add_chunks(
        chunks, extra_meta={"file_id": file_id, "folder_id": "", "term_id": term_id},
    )
    return {"status": "executed",
            "result": {"chunks": count, "doc": doc_name, "fileId": file_id},
            "observation": f"已写入知识库：{doc_name}（{count} 个切片，可被课堂小助手检索）"}


# ---------------------------- 资料推送 ----------------------------
async def _push_material(run_id: str, term_id: str, finding: dict[str, Any],
                         rationale: str) -> dict[str, Any]:
    """给落后学生推送与该关相关的课程资料（同一班共用一条推荐）。"""
    metrics = finding.get("metrics") or {}
    target_ids = list(metrics.get("studentIds") or [])
    target_ids += [uid for uid in (metrics.get("laggingStudentIds") or [])
                   if uid not in target_ids]
    target_ids = target_ids[:settings.PATROL_PUSH_MAX_STUDENTS]
    if not target_ids:
        return {"status": "skipped", "result": {"sent": 0},
                "observation": "没有需要推送资料的落后学生"}

    with session_scope() as db:
        students = db.execute(select(User).where(
            User.id.in_(target_ids), User.role == "student", User.status == "active",
        )).scalars().all()
    if not students:
        return {"status": "skipped", "result": {"sent": 0},
                "observation": "目标学生均已停用或不存在，跳过推送"}

    query = " ".join(filter(None, [
        finding.get("levelTitle"), finding.get("title"), finding.get("detail"),
    ]))[:300]
    sources = await vector_store.similarity_search(query, top_k=3, term_id=term_id)
    # 不把巡检知识本身推给学生，避免自引用
    sources = [s for s in sources if not (s.get("doc") or "").startswith("巡检知识：")][:3]
    if not sources:
        return {"status": "skipped", "result": {"sent": 0, "candidates": len(students)},
                "observation": "知识库中没有与该关相关的课程资料，跳过推送"}

    source_text = "、".join(
        f"《{s.get('doc', '未命名资料')}》" + (f"第 {s['page']} 页" if s.get("page") else "")
        for s in sources
    )
    title = f"【学习资料推荐】{finding.get('levelTitle') or '近期课程'}"[:250]
    content = (f"你在「{finding.get('levelTitle') or '近期课程'}」的学习进度需要关注。\n"
               f"建议先复习：{source_text}。\n"
               + (f"\n学习建议：{rationale}" if rationale else ""))
    # 通知点击会跳转到该关卡；先确认它属于本学期且确实存在，并记下类型，
    # 前端据此选「基础关卡」还是「隐藏挑战」路由，避免跳到不存在的页面。
    level_id = finding.get("levelId")
    level_type = ""
    if level_id:
        with session_scope() as db:
            target = db.execute(select(Level).where(
                Level.id == level_id, Level.termId == term_id,
            )).scalars().first()
        if target is None:
            level_id = None
        else:
            level_type = target.type
    sent = deduped = 0
    for student in students:
        notice_id = notice_store.add_notice(
            run_id, term_id, student.id, "student", "material", title, content,
            payload={"runId": run_id, "levelId": level_id, "levelType": level_type,
                     "actionType": "push_material",
                     "sources": [{"doc": s.get("doc"), "page": s.get("page")}
                                 for s in sources]},
            fingerprint=f"{finding['fingerprint']}:material",
        )
        sent += 1 if notice_id else 0
        deduped += 0 if notice_id else 1
    return {"status": "executed",
            "result": {"sent": sent, "deduped": deduped,
                       "sources": [{"doc": s.get("doc"), "page": s.get("page")}
                                   for s in sources]},
            "observation": (f"向 {sent} 名学生推送资料（{source_text}）"
                            + (f"，{deduped} 人处于冷却期已跳过" if deduped else ""))}
