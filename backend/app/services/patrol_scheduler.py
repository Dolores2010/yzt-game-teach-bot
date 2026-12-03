"""每日巡检的自主调度：进程内 asyncio 循环，不引入 APScheduler 等第三方依赖。

部署形态是「单进程 uvicorn」（启动脚本禁止 ``--workers``，SQLite / ChromaDB /
查重锁都不支持多 worker），因此进程内循环 + ``(termId, slot)`` 唯一约束
足以保证**每个学期每天只跑一次**：

- 到达 ``PATROL_DAILY_HOUR`` 后，下一次 tick 触发当天巡检；当天已占位则跳过；
- 进程在 02:00 时没开，只要当天之后启动就会补跑；
- 启动时 :func:`recover_on_startup` 把上次残留的 ``running`` 记录标记失败并
  释放槽位，否则一条中断记录会让当天再也跑不起来；
- 运行期每次 tick 还会回收「跑太久」的 running 记录，避免卡死一次就永久停摆；
- **巡检本身就在当前事件循环里 await**，不再丢线程池后另起 ``asyncio.run``
  （同进程嵌套两个事件循环在 uvloop 下不稳定）；
- 关闭时由 ``main.py`` 取消任务，循环响应 ``CancelledError`` 退出。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.db.session import session_scope
from app.db.term_store import get_current_term, is_term_writable
from app.services import patrol_store as store
from app.services.patrol_agent import run_patrol_async

logger = logging.getLogger("yzt")


def recover_on_startup() -> None:
    """回收上次进程中断留下的 running 记录（含槽位释放）。"""
    try:
        count = store.recover_stale_runs()
        if count:
            logger.warning("巡检：回收 %d 条中断的运行记录，已释放当天槽位", count)
    except Exception:  # 建表前的极端情况不应阻止服务启动
        logger.exception("巡检：启动回收失败")


def _due_term() -> str | None:
    """当前学期且可写时返回 termId（同步查询，调用方放线程里）。"""
    term = get_current_term()
    if not term:
        return None
    term_id = term["termId"]
    with session_scope() as db:
        return term_id if is_term_writable(db, term_id) else None


async def run_if_due() -> dict[str, Any] | None:
    """到点则跑当天唯一一次定时巡检；未到点 / 不可写 / 已跑过返回 None。

    每次 tick 先回收「卡住太久」的 running 记录：进程被强杀时留下的记录会
    永久占住巡检入口，只靠启动时回收不足以自愈。
    """
    if not settings.PATROL_ENABLED:
        return None
    now_local = datetime.now()
    if now_local.hour < settings.PATROL_DAILY_HOUR:
        return None
    term_id = await asyncio.to_thread(_due_term)
    if not term_id:
        return None
    await asyncio.to_thread(store.recover_stale_runs, settings.PATROL_RUN_TIMEOUT_MINUTES)
    if await asyncio.to_thread(store.has_running, term_id):
        return None
    # 每天最多尝试 N 次：失败后会释放槽位，没有上限就会每 5 分钟重跑一整天
    midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    since_utc = midnight.astimezone(timezone.utc).replace(tzinfo=None)
    attempts = await asyncio.to_thread(store.count_scheduled_since, term_id, since_utc)
    if attempts >= max(1, settings.PATROL_MAX_DAILY_ATTEMPTS):
        return None
    result = await run_patrol_async(
        term_id, trigger="scheduled", slot=now_local.strftime("%Y-%m-%d"))
    if result.get("status") in ("completed", "failed"):
        logger.info("每日巡检完成：%s", result.get("summary") or result.get("reason"))
    return result


async def scheduler_loop(stop_event: asyncio.Event) -> None:
    """每 ``PATROL_TICK_SECONDS`` 检查一次是否到点；巡检在事件循环内执行。"""
    logger.info("巡检调度器已启动：每天 %02d:00 之后执行一次，检查间隔 %d 秒",
                settings.PATROL_DAILY_HOUR, settings.PATROL_TICK_SECONDS)
    interval = max(5, settings.PATROL_TICK_SECONDS)
    while not stop_event.is_set():
        try:
            await run_if_due()
        except asyncio.CancelledError:
            raise
        except Exception:  # 调度循环不能因单次失败退出
            logger.exception("巡检调度 tick 失败")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
