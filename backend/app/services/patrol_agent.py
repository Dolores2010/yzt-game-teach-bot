"""每日巡检智能体的主循环：扫描 → 检测 → 规划 → 安全闸 → 工具执行 → 落库。

与批阅智能体同一范式：**感知 → 规划 → 工具 → 自评/安全闸 → 决策轨迹**，
区别是它由调度器按日自主触发，而非等教师点按钮。

每一步都写入 ``PatrolRun.trace``，前端「决策日志」直接消费。设计上的三条硬约束：

1. **绝不静默**：规划失败退回规则、动作被冷却跳过、工具执行失败，全部留痕；
2. **规则压过模型**：危险级异常必发教师预警，模型漏掉时由确定性下限补齐；
3. **不外发隐私**：提示词里只有聚合指标，收件人与推送对象都在本地解析。

**执行位置很关键**：巡检跑在应用的事件循环里（:func:`run_patrol_async`），
所有同步阻塞操作（SQLAlchemy 短会话、向量库删除）一律 ``asyncio.to_thread``。
早期实现是把同步入口丢进线程池、再在其中 ``asyncio.run`` 另起一个事件循环——
同一进程里嵌套两个事件循环，配合 uvicorn 在 Linux 上启用的 uvloop，属于已知的
不稳定组合；而且 ``_ingest_knowledge`` 里对 Chroma 的同步删除直接跑在事件循环
线程上，一次卡顿就会让整站接口失去响应。两个问题都在本轮修掉。

``run_patrol_async`` / ``run_patrol_sync`` **永远不抛异常**——一次巡检失败
不能让调度循环或后台任务把异常带进进程。
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any

from app.core.config import settings
from app.db.session import session_scope
from app.services import patrol_detect as detector
from app.services import patrol_planner as planner
from app.services import patrol_scan as scanner
from app.services import patrol_store as store
from app.services import patrol_tools as tools

logger = logging.getLogger("yzt")

#: 进程内串行锁：定时巡检与手动巡检同时到达时，后到者直接返回 busy。
#: 项目部署明确禁止多 worker（SQLite / ChromaDB / 查重锁都不支持），无需分布式锁。
_RUN_LOCK = threading.Lock()


def _step(trace: list[dict], tool: str, observation: str,
          detail: dict | None = None, elapsed_ms: int = 0) -> None:
    """追加一条决策轨迹（前端时间线的最小单元）。"""
    trace.append({
        "step": len(trace) + 1,
        "tool": tool,
        "observation": observation,
        "detail": detail or {},
        "elapsedMs": elapsed_ms,
    })


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _load_snapshot(term_id: str, class_ids: set[str] | None) -> dict[str, Any]:
    """在线程中的短会话里加载学期快照，会话结束即释放连接。"""
    with session_scope() as db:
        return scanner.load_snapshot(db, term_id, class_ids)


async def _run(term_id: str, trigger: str, triggered_by: str | None,
               class_ids: set[str] | None, slot: str | None,
               run_id: str | None = None) -> dict[str, Any]:
    """一次完整巡检。占位成功后，任何异常都收尾为 failed 并释放槽位。

    ``run_id`` 由手动触发的路由预先创建（便于立即把 runId 返回前端），
    此时不再重复占位；定时运行与脚本调用省略该参数，由本函数创建。

    全程不阻塞事件循环：SQLAlchemy 同步会话与 Chroma 同步调用都放进线程池，
    只有纯内存的检测计算留在事件循环上（毫秒级）。
    """
    started_at = scanner.utcnow()
    if run_id is None:
        run_id = await asyncio.to_thread(
            store.create_run, term_id, trigger,
            sorted(class_ids) if class_ids else None, triggered_by, slot, started_at,
        )
    if run_id is None:
        return {"status": "skipped", "reason": "今日定时巡检已执行过"}

    trace: list[dict] = []
    stats: dict[str, Any] = {"trigger": trigger, "termId": term_id}
    try:
        # 1) 感知：一个短会话读完快照，随后纯函数检测（不占连接）
        tick = time.perf_counter()
        snapshot = await asyncio.to_thread(_load_snapshot, term_id, class_ids)
        stats.update({
            "classes": len(snapshot["classNames"]), "students": len(snapshot["classOf"]),
            "levels": len(snapshot["levels"]), "attempts": len(snapshot["attempts"]),
            "source": snapshot["source"],
        })
        _step(trace, "scan",
              f"扫描 {len(snapshot['classNames'])} 个班级 / "
              f"{len(snapshot['classOf'])} 名学生 / {len(snapshot['levels'])} 个基础关卡 / "
              f"{len(snapshot['attempts'])} 条尝试事件"
              + ("（历史数据按完成时间估算）" if snapshot["source"] == "legacy" else ""),
              {"windowStart": snapshot["windowStart"].isoformat(),
               "prevStart": snapshot["prevStart"].isoformat(),
               "source": snapshot["source"]},
              _ms(tick))

        # 2) 检测
        tick = time.perf_counter()
        findings = detector.detect(snapshot)
        danger = sum(1 for f in findings if f.get("severity") == "danger")
        stats.update({"findings": len(findings), "danger": danger})
        _step(trace, "detect",
              f"发现 {len(findings)} 处异常（其中危险级 {danger} 处）",
              {"kinds": sorted({f["kind"] for f in findings}),
               "titles": [f["title"] for f in findings]},
              _ms(tick))

        if not findings:
            summary = (f"扫描 {stats['classes']} 个班级 / {stats['students']} 名学生，"
                       "未发现需要干预的异常")
            await asyncio.to_thread(
                store.finish_run, run_id, status="completed", planner="none",
                summary=summary, stats=stats, trace=trace,
            )
            return {"status": "completed", "runId": run_id, "summary": summary}

        saved = await asyncio.to_thread(store.save_findings, run_id, term_id, findings)
        views = planner.planner_view(saved)
        memory = await asyncio.to_thread(store.load_memory, term_id,
                                         settings.PATROL_MEMORY_RUNS)

        # 3) 规划（LLM + 确定性兜底；永不抛异常）
        tick = time.perf_counter()
        plan = await planner.plan(views, memory)
        stats["planner"] = plan["planner"]
        _step(trace, "plan", plan["reason"], {
            "planner": plan["planner"],
            "actions": [{"findingId": a["findingId"], "action": a["action"],
                         "rationale": a["rationale"]} for a in plan["actions"]],
            "rejected": plan["rejected"],
            "floorAdded": plan["floorAdded"],
        }, plan["elapsedMs"] or _ms(tick))

        # 4) 安全闸 / 记忆：冷却期内的同类动作不重复执行，但必须留痕
        ref_map = {f"f{index}": item for index, item in enumerate(saved, 1)}
        pending: list[tuple[dict, dict]] = []
        cooldown: list[dict] = []
        tick = time.perf_counter()
        for item in plan["actions"]:
            finding = ref_map.get(item["findingId"])
            if finding is None:  # 防御：规划引用的异常已被去重丢弃
                continue
            if await asyncio.to_thread(
                store.recently_executed, finding["fingerprint"], item["action"],
                settings.PATROL_ACTION_COOLDOWN_HOURS,
            ):
                note = (f"{settings.PATROL_ACTION_COOLDOWN_HOURS} 小时内已对同类异常执行过"
                        f" {item['action']}，本次不重复执行")
                await asyncio.to_thread(
                    store.add_action, run_id, finding, item["action"], "skipped",
                    f"{item['rationale']}（{note}）", item.get("params") or {},
                    {"reason": "cooldown"}, None,
                )
                cooldown.append({"findingId": item["findingId"],
                                 "action": item["action"], "reason": note})
                continue
            pending.append((item, finding))
        if cooldown:
            _step(trace, "guard",
                  f"{len(cooldown)} 个动作处于冷却期，已跳过（记忆生效）",
                  {"cooldown": cooldown}, _ms(tick))

        # 5) 工具执行
        executed = skipped = failed = notices = 0
        for item, finding in pending:
            tick = time.perf_counter()
            result = await tools.execute(item, run_id, term_id, finding)
            status = result.get("status", "failed")
            executed += 1 if status == "executed" else 0
            skipped += 1 if status == "skipped" else 0
            failed += 1 if status == "failed" else 0
            notices += int((result.get("result") or {}).get("sent") or 0)
            await asyncio.to_thread(
                store.add_action, run_id, finding, item["action"], status,
                item["rationale"], item.get("params") or {}, result.get("result") or {},
                scanner.utcnow() if status == "executed" else None,
            )
            _step(trace, item["action"],
                  f"{item['rationale']} → {result.get('observation', '')}",
                  {"findingId": item["findingId"], "findingTitle": finding["title"],
                   "status": status, "result": result.get("result") or {}},
                  _ms(tick))

        stats.update({"planned": len(plan["actions"]), "executed": executed,
                      "skipped": skipped + len(cooldown), "failed": failed,
                      "notices": notices})

        summary = (f"扫描 {stats['classes']} 个班级 / {stats['students']} 名学生，"
                   f"发现 {len(saved)} 处异常（危险 {danger} 处），"
                   f"执行 {executed} 个动作" +
                   (f"、跳过 {skipped + len(cooldown)} 个" if skipped + len(cooldown) else "") +
                   (f"、失败 {failed} 个" if failed else "") +
                   (f"，发送 {notices} 条通知" if notices else ""))
        await asyncio.to_thread(
            store.finish_run, run_id, status="completed", planner=plan["planner"],
            summary=summary, stats=stats, trace=trace,
        )
        return {"status": "completed", "runId": run_id, "summary": summary}
    except Exception as exc:  # 巡检失败要留痕，更要释放当天槽位以便重试
        logger.exception("巡检执行失败：run=%s", run_id)
        _step(trace, "error", f"巡检执行失败：{exc}")
        await asyncio.to_thread(
            store.finish_run, run_id, status="failed",
            planner=stats.get("planner", "none"), summary="巡检执行失败",
            stats=stats, trace=trace, error=str(exc),
        )
        await asyncio.to_thread(store.clear_run_slot, run_id)
        return {"status": "failed", "runId": run_id, "reason": str(exc)}


def is_busy() -> bool:
    """是否有巡检正在执行（供路由拒绝并发触发）。"""
    return _RUN_LOCK.locked()


async def _mark_failed(run_id: str, term_id: str, trigger: str, error: str) -> None:
    """把路由预建的运行记录收尾为 failed（避免留下永久的 running 记录）。"""
    try:
        await asyncio.to_thread(
            store.finish_run, run_id, status="failed", planner="none", summary=error,
            stats={"trigger": trigger, "termId": term_id}, trace=[], error=error,
        )
    except Exception:  # 收尾失败不应再抛给后台任务
        logger.exception("巡检运行记录收尾失败：run=%s", run_id)


async def run_patrol_async(term_id: str, trigger: str = "manual",
                           triggered_by: str | None = None,
                           scope_class_ids: set[str] | None = None,
                           slot: str | None = None,
                           run_id: str | None = None) -> dict[str, Any]:
    """异步入口：在当前事件循环中执行巡检，**永不抛异常**。

    调度器与 ``BackgroundTasks`` 都应直接 await 本函数（后台任务传的是协程
    函数，Starlette 会在事件循环里 await）。**不要**再套 ``asyncio.to_thread``
    ——同一进程里为了跑一次巡检另起事件循环，会让 uvloop / 线程池的组合变得
    不可预测，这正是早期版本「跑着跑着整个服务没了」的来源。
    """
    if not _RUN_LOCK.acquire(blocking=False):
        if run_id:
            await _mark_failed(run_id, term_id, trigger, "并发触发：已有巡检正在运行")
        return {"status": "busy", "reason": "已有巡检正在运行，请稍后查看结果"}
    try:
        timeout = max(60, settings.PATROL_RUN_TIMEOUT_MINUTES * 60)
        return await asyncio.wait_for(
            _run(term_id, trigger, triggered_by, scope_class_ids, slot, run_id),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        logger.error("巡检执行超时（>%d 分钟），本次按失败收尾；"
                     "残留的 running 记录会在下次调度 tick 被回收",
                     settings.PATROL_RUN_TIMEOUT_MINUTES)
        if run_id:
            await _mark_failed(run_id, term_id, trigger, "巡检执行超时")
        return {"status": "failed", "reason": "巡检执行超时"}
    except asyncio.CancelledError:  # 服务关闭：交给启动时的 recover_stale_runs 收尾
        raise
    except Exception as exc:  # 入口层面的兜底（如事件循环异常）
        logger.exception("巡检入口异常")
        return {"status": "failed", "reason": str(exc)}
    finally:
        _RUN_LOCK.release()


def run_patrol_sync(term_id: str, trigger: str = "manual",
                    triggered_by: str | None = None,
                    scope_class_ids: set[str] | None = None,
                    slot: str | None = None,
                    run_id: str | None = None) -> dict[str, Any]:
    """同步入口（离线脚本 / 自检用），**永不抛异常**。

    仅供「没有现成事件循环」的场景使用；服务进程内请用
    :func:`run_patrol_async`。
    """
    try:
        return asyncio.run(run_patrol_async(
            term_id, trigger, triggered_by, scope_class_ids, slot, run_id))
    except Exception as exc:  # asyncio.run 层面的兜底
        logger.exception("巡检入口异常")
        return {"status": "failed", "reason": str(exc)}


def preview(term_id: str, class_ids: set[str] | None) -> dict[str, Any]:
    """仅预览异常，不写任何数据（归档学期也可用）。"""
    with session_scope() as db:
        snapshot = scanner.load_snapshot(db, term_id, class_ids)
    findings = detector.detect(snapshot)
    items = []
    for finding in findings:
        metrics = dict(finding.get("metrics") or {})
        metrics.pop("studentIds", None)
        metrics.pop("laggingStudentIds", None)
        items.append({**finding, "metrics": metrics})
    return {
        "findings": items,
        "stats": {"classes": len(snapshot["classNames"]),
                  "students": len(snapshot["classOf"]),
                  "levels": len(snapshot["levels"]),
                  "attempts": len(snapshot["attempts"]),
                  "source": snapshot["source"]},
        "checkedAt": scanner.utcnow().isoformat(),
    }
