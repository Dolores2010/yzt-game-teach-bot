"""每日巡检智能体 —— API 路由。

教师 / 组长可查看巡检运行列表与决策详情、手动触发一次巡检（或仅预览异常）；
三端登录用户都能读取并标记本人的站内通知（教师预警 / 学生资料推送）。

权限要点：
- ``/api/patrol/`` 不在 ``enforce_api_access`` 的硬限制前缀内，故此处显式校验角色；
- 教师手动触发只扫描所辖班级，读列表/详情也按班级裁剪；组长看全学期；
- 真实运行受学期写守卫（归档学期 4003），``dryRun`` 只读，任何学期都可用。
所有接口统一返回 ``{"code", "data", "msg"}``。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.class_access import assigned_class_ids
from app.core.config import settings
from app.core.deps import get_db, get_term_id, require_user, term_write_guard
from app.db.models.user import User
from app.db.term_store import is_term_writable
from app.models.schemas import APIResponse
from app.services import patrol_agent
from app.services import patrol_notice_store as notice_store
from app.services import patrol_scan as scanner
from app.services import patrol_store as store

router = APIRouter()


def _require_staff(user: User) -> APIResponse | None:
    """巡检的触发与查看仅限教师 / 组长。"""
    if user.role not in ("teacher", "leader"):
        return APIResponse.fail("无权限：仅教师/课程组长可使用每日巡检", code=4001)
    return None


def _next_due(last_run: dict | None) -> str:
    """下一次定时巡检时间（本地时间）：今日未到点则今日，已跑过则明日。"""
    now = datetime.now()
    candidate = now.replace(hour=settings.PATROL_DAILY_HOUR, minute=0,
                            second=0, microsecond=0)
    if now < candidate:
        return candidate.isoformat(timespec="minutes")
    if last_run and last_run.get("slot") == now.strftime("%Y-%m-%d"):
        return (candidate + timedelta(days=1)).isoformat(timespec="minutes")
    # 已过点但今天还没跑：调度器下一个 tick 就会执行
    return now.isoformat(timespec="minutes")


@router.post("/api/patrol/run", summary="触发一次巡检（或仅预览异常）")
def run_patrol(background: BackgroundTasks,
               dryRun: bool = Body(False, embed=True, description="仅预览异常，不写库"),
               force: bool = Body(False, embed=True, description="忽略残留的运行中记录"),
               user: User = Depends(require_user), db: Session = Depends(get_db),
               term_id: str = Depends(get_term_id)):
    """手动触发。``dryRun`` 同步返回异常预览；真实运行后台执行并立即返回 runId。"""
    denied = _require_staff(user)
    if denied:
        return denied
    allowed = assigned_class_ids(db, user, term_id)

    if dryRun:
        data = patrol_agent.preview(term_id, allowed)
        if allowed is not None and not allowed:
            data["notice"] = "您在本学期尚未分配班级，扫描结果为 0"
        return APIResponse.ok(data, msg="异常预览完成（未写入任何数据）")

    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    if not settings.PATROL_ENABLED:
        return APIResponse.fail("每日巡检已在配置中关闭", code=4001)
    if patrol_agent.is_busy():
        return APIResponse.fail("已有巡检正在执行，请稍后查看结果", code=4001)
    if store.has_running(term_id):
        if not force:
            return APIResponse.fail("本学期已有巡检正在运行，请稍后查看结果", code=4001)
        store.recover_stale_runs()

    run_id = store.create_run(
        term_id, "manual", sorted(allowed) if allowed is not None else None,
        user.id, None, scanner.utcnow(),
    )
    if run_id is None:
        return APIResponse.fail("巡检启动失败，请稍后重试", code=4001)
    # 传协程函数：Starlette 会在事件循环里 await，不另起线程与事件循环
    background.add_task(patrol_agent.run_patrol_async, term_id, "manual",
                        user.id, allowed, None, run_id)
    return APIResponse.ok({"runId": run_id, "status": "running"}, msg="巡检已开始")


@router.get("/api/patrol/runs", summary="巡检运行列表")
def list_runs(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
              status: str | None = Query(None, description="running/completed/failed"),
              user: User = Depends(require_user), db: Session = Depends(get_db),
              term_id: str = Depends(get_term_id)):
    denied = _require_staff(user)
    if denied:
        return denied
    allowed = assigned_class_ids(db, user, term_id)
    return APIResponse.ok(store.list_runs(term_id, allowed, page, pageSize, status))


@router.get("/api/patrol/runs/{run_id}", summary="巡检运行详情（含决策日志）")
def run_detail(run_id: str = Path(..., description="运行 id"),
               user: User = Depends(require_user), db: Session = Depends(get_db),
               term_id: str = Depends(get_term_id)):
    denied = _require_staff(user)
    if denied:
        return denied
    allowed = assigned_class_ids(db, user, term_id)
    detail = store.get_run_detail(run_id, allowed)
    if detail is None or detail.get("termId") != term_id:
        return APIResponse.fail("巡检记录不存在或无权查看", code=4004)
    return APIResponse.ok(detail)


@router.get("/api/patrol/status", summary="巡检状态")
def run_status(user: User = Depends(require_user), db: Session = Depends(get_db),
               term_id: str = Depends(get_term_id)):
    denied = _require_staff(user)
    if denied:
        return denied
    last = store.latest_run(term_id)
    return APIResponse.ok({
        "enabled": settings.PATROL_ENABLED,
        "llmEnabled": settings.PATROL_LLM_ENABLED,
        "dailyHour": settings.PATROL_DAILY_HOUR,
        "lookbackDays": settings.PATROL_LOOKBACK_DAYS,
        "writable": is_term_writable(db, term_id),
        "running": patrol_agent.is_busy() or store.has_running(term_id),
        "lastRun": last,
        "nextDueAt": _next_due(last),
    })


@router.get("/api/patrol/notices", summary="我的站内通知")
def list_notices(unread: bool = Query(False), page: int = Query(1, ge=1),
                 pageSize: int = Query(20, ge=1, le=100),
                 user: User = Depends(require_user),
                 term_id: str = Depends(get_term_id)):
    return APIResponse.ok(notice_store.list_notices(
        user.id, term_id, unread, page, pageSize))


@router.put("/api/patrol/notices/{notice_id}/read", summary="标记通知已读")
def mark_notice_read(notice_id: str = Path(..., description="通知 id"),
                     user: User = Depends(require_user)):
    if not notice_store.mark_notice_read(user.id, notice_id):
        return APIResponse.fail("通知不存在", code=4004)
    return APIResponse.ok({"id": notice_id, "read": True})
