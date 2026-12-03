"""巡检数据访问层：运行、异常、动作、通知、记忆与可见范围。

与项目其他 store 一致：每个函数自行开启 ``session_scope()``，在事务内完成
``to_dict()``，不向外返回游离 ORM 实例。巡检主循环按阶段调用（加载快照 →
落异常 → 规划 → 执行工具 → 收尾），每个阶段一个短事务，慢操作不占连接。
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.db.models.patrol import PatrolAction, PatrolFinding, PatrolNotice, PatrolRun
from app.db.session import session_scope

logger = logging.getLogger("yzt")


def utcnow() -> datetime:
    """naive UTC，与 ``level_attempts`` / SQLite 存储格式一致。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id(prefix: str) -> str:
    """生成带前缀的短 ID，如 ``ptr_1a2b3c4d5e``。"""
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


# ============================ 运行 ============================
def create_run(term_id: str, trigger: str, scope_class_ids: list[str] | None,
               triggered_by: str | None, slot: str | None,
               started_at: datetime) -> str | None:
    """创建一次运行；定时槽位已存在时返回 None（唯一约束兜底）。"""
    run_id = new_id("ptr")
    try:
        with session_scope() as db:
            db.add(PatrolRun(
                id=run_id, termId=term_id, trigger=trigger,
                scopeClassIds=scope_class_ids, triggeredBy=triggered_by,
                slot=slot, status="running", planner="none",
                startedAt=started_at, createdAt=started_at,
            ))
            db.flush()
        return run_id
    except IntegrityError:
        logger.info("巡检槽位已存在，跳过：term=%s slot=%s", term_id, slot)
        return None


def finish_run(run_id: str, *, status: str, planner: str, summary: str,
               stats: dict, trace: list[dict], error: str | None = None) -> None:
    """收尾：写入状态、摘要、统计与决策轨迹。"""
    import json

    with session_scope() as db:
        run = db.get(PatrolRun, run_id)
        if run is None:
            return
        run.status = status
        run.planner = planner
        run.summary = summary
        run.stats = stats
        run.trace = json.dumps({"steps": trace}, ensure_ascii=False)
        run.error = error
        run.finishedAt = utcnow()


def get_run_record(run_id: str) -> dict | None:
    """读取运行（含 trace steps），供路由做权限裁剪。"""
    with session_scope() as db:
        run = db.get(PatrolRun, run_id)
        if run is None:
            return None
        return run.to_dict(include_trace=True)


def latest_run(term_id: str) -> dict | None:
    """本学期最近一次运行（不含 trace）。"""
    with session_scope() as db:
        run = db.execute(select(PatrolRun).where(
            PatrolRun.termId == term_id,
        ).order_by(PatrolRun.createdAt.desc()).limit(1)).scalars().first()
        return run.to_dict() if run else None


def has_running(term_id: str) -> bool:
    """本学期是否有仍在运行的巡检（含其他进程中断后残留的）。"""
    with session_scope() as db:
        return db.execute(select(PatrolRun.id).where(
            PatrolRun.termId == term_id, PatrolRun.status == "running",
        ).limit(1)).first() is not None


def list_runs(term_id: str, allowed_class_ids: set[str] | None,
              page: int, page_size: int, status: str | None = None) -> dict:
    """分页列出运行；教师只看到与自己班级相关的运行。"""
    with session_scope() as db:
        runs = list(db.execute(select(PatrolRun).where(
            PatrolRun.termId == term_id,
        ).order_by(PatrolRun.createdAt.desc())).scalars().all())
        if allowed_class_ids is not None:
            visible = set(db.execute(select(PatrolFinding.runId).where(
                PatrolFinding.termId == term_id,
                PatrolFinding.classId.in_(allowed_class_ids or {""}),
            )).scalars().all())
            runs = [r for r in runs
                    if r.id in visible
                    or bool(set(r.scopeClassIds or []) & allowed_class_ids)]
        if status:
            runs = [r for r in runs if r.status == status]
        total = len(runs)
        start = max(0, (page - 1) * page_size)
        page_items = [r.to_dict() for r in runs[start:start + page_size]]
        return {"list": page_items, "total": total, "page": page, "pageSize": page_size}


def get_run_detail(run_id: str, allowed_class_ids: set[str] | None) -> dict | None:
    """运行详情：按教师可见班级裁剪异常与动作，并脱敏跨班 trace。"""
    with session_scope() as db:
        run = db.get(PatrolRun, run_id)
        if run is None:
            return None
        findings = list(db.execute(select(PatrolFinding).where(
            PatrolFinding.runId == run_id,
        ).order_by(PatrolFinding.severity, PatrolFinding.id)).scalars().all())
        actions = list(db.execute(select(PatrolAction).where(
            PatrolAction.runId == run_id,
        ).order_by(PatrolAction.createdAt, PatrolAction.id)).scalars().all())

        if allowed_class_ids is not None:
            findings = [f for f in findings if f.classId in allowed_class_ids]
            visible_ids = {f.id for f in findings}
            actions = [a for a in actions if a.findingId in visible_ids]

        detail = run.to_dict(include_trace=True)
        # 定时任务 / 组长触发的跨班运行：教师只看结论，不看含其他班细节的 trace
        if allowed_class_ids is not None and run.scopeClassIds is None:
            detail["trace"] = [
                {k: v for k, v in step.items() if k != "detail"} for step in detail["trace"]
            ]
            detail["traceRedacted"] = True
        detail["findings"] = [f.to_dict() for f in findings]
        detail["actions"] = [a.to_dict() for a in actions]
        detail["noticeCount"] = len(db.execute(select(PatrolNotice.id).where(
            PatrolNotice.runId == run_id,
        )).all())
        return detail


def recover_stale_runs(max_age_minutes: int | None = None) -> int:
    """把残留的 ``running`` 运行标记失败，并释放当天槽位。

    启动时（``max_age_minutes=None``）回收全部残留记录；运行期传入超时分钟数，
    只回收「已经跑了太久」的那条——与查重任务的 ``recover_interrupted_tasks``
    同一思路：否则一条中断记录会永久占住 ``(termId, slot)``，当天的定时巡检
    再也跑不起来，手动触发也会一直提示「已有巡检正在运行」。
    """
    now = utcnow()
    cutoff = now - timedelta(minutes=max_age_minutes) if max_age_minutes else None
    with session_scope() as db:
        rows = db.execute(select(PatrolRun).where(PatrolRun.status == "running")).scalars().all()
        if cutoff is not None:
            rows = [r for r in rows if r.startedAt is None or r.startedAt <= cutoff]
        for run in rows:
            run.status = "failed"
            run.error = "运行超时或进程中断，巡检未完成"
            run.slot = None
            run.finishedAt = now
        return len(rows)


def count_scheduled_since(term_id: str, since: datetime) -> int:
    """统计某时刻以来该学期的定时巡检次数（用于每日重试上限）。"""
    with session_scope() as db:
        rows = db.execute(select(PatrolRun.id).where(
            PatrolRun.termId == term_id,
            PatrolRun.trigger == "scheduled",
            PatrolRun.createdAt >= since,
        )).all()
        return len(rows)


# ============================ 异常与动作 ============================
def save_findings(run_id: str, term_id: str, findings: list[dict]) -> list[dict]:
    """落库本次异常，返回带数据库 ID 的列表（保持入参顺序）。"""
    saved: list[dict] = []
    seen: set[str] = set()
    with session_scope() as db:
        for item in findings:
            fp = item["fingerprint"]
            if fp in seen:
                continue
            seen.add(fp)
            row = PatrolFinding(
                id=new_id("pf"), runId=run_id, termId=term_id,
                classId=item.get("classId"), className=item.get("className", ""),
                levelId=item.get("levelId"), levelTitle=item.get("levelTitle", ""),
                kind=item["kind"], severity=item.get("severity", "warning"),
                title=item["title"], detail=item.get("detail", ""),
                metrics=item.get("metrics") or {}, fingerprint=fp,
            )
            db.add(row)
            saved.append({**item, "id": row.id})
        db.flush()
    return saved


def add_action(run_id: str, finding: dict, action_type: str, status: str,
               rationale: str, params: dict, result: dict,
               executed_at: datetime | None) -> str:
    """记录一项动作（含被拒绝 / 冷却跳过的记录）。"""
    action_id = new_id("pa")
    with session_scope() as db:
        db.add(PatrolAction(
            id=action_id, runId=run_id, findingId=finding["id"],
            termId=finding.get("termId", ""), actionType=action_type,
            status=status, rationale=rationale, params=params or {},
            result=result or {}, fingerprint=finding["fingerprint"],
            executedAt=executed_at,
        ))
        db.flush()
    return action_id


def recently_executed(fingerprint: str, action_type: str, hours: int) -> bool:
    """同一异常 + 同一动作在冷却期内是否已执行过（记忆）。"""
    since = utcnow() - timedelta(hours=hours)
    with session_scope() as db:
        return db.execute(select(PatrolAction.id).where(
            PatrolAction.fingerprint == fingerprint,
            PatrolAction.actionType == action_type,
            PatrolAction.status == "executed",
            PatrolAction.createdAt >= since,
        ).limit(1)).first() is not None


def load_memory(term_id: str, limit: int) -> list[dict]:
    """最近 N 次完成的巡检（异常与动作摘要），作为规划记忆。"""
    with session_scope() as db:
        runs = list(db.execute(select(PatrolRun).where(
            PatrolRun.termId == term_id, PatrolRun.status == "completed",
        ).order_by(PatrolRun.createdAt.desc()).limit(max(1, limit))).scalars().all())
        memory = []
        for run in runs:
            findings = list(db.execute(select(PatrolFinding).where(
                PatrolFinding.runId == run.id,
            ).order_by(PatrolFinding.id).limit(30)).scalars().all())
            actions = list(db.execute(select(PatrolAction).where(
                PatrolAction.runId == run.id,
            ).order_by(PatrolAction.id).limit(30)).scalars().all())
            memory.append({
                "runId": run.id,
                "createdAt": run.createdAt.isoformat() if run.createdAt else None,
                "summary": run.summary,
                "findings": [{"kind": f.kind, "title": f.title,
                              "fingerprint": f.fingerprint} for f in findings],
                "actions": [{"actionType": a.actionType, "status": a.status,
                             "fingerprint": a.fingerprint} for a in actions],
            })
        return memory


def clear_run_slot(run_id: str) -> None:
    """失败收尾时释放定时槽位，让当天可以重试。"""
    with session_scope() as db:
        db.execute(update(PatrolRun).where(PatrolRun.id == run_id).values(slot=None))
