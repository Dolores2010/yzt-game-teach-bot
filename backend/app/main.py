"""FastAPI 启动入口：挂载路由、CORS、统一异常处理、生命周期初始化。

启动方式（在 backend 目录下）::

    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import (
    qa, user, level, dashboard, plagiarism, course, material, gamification,
    teacher, grading, file, term, patrol,
)
from app.core.config import settings
from app.db.session import init_db
from app.db.badges import ensure_badges
from app.db.session import SessionLocal
from app.db.models.user import User
from app.db.models.term import Term, TermEnrollment
from app.core.security import decode_access_token
from app.models.schemas import APIResponse
from app.services.patrol_scheduler import recover_on_startup, scheduler_loop
from app.services.plagiarism_service import recover_interrupted_tasks
from sqlalchemy import select

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("yzt")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create runtime directories, tables, and the fixed badge catalog.
    settings.ensure_dirs()
    init_db()
    ensure_badges()
    # 回收上次进程残留的查重任务与临时目录（详见 recover_interrupted_tasks）
    recover_interrupted_tasks()
    # 巡检：先把中断的 running 记录标记失败并释放当天槽位，再启动进程内调度
    recover_on_startup()
    patrol_stop = asyncio.Event()
    patrol_task: asyncio.Task | None = None
    if settings.PATROL_ENABLED:
        patrol_task = asyncio.create_task(scheduler_loop(patrol_stop))
        logger.info(
            "每日巡检：已启用 | 每天 %02d:00 后自动执行 | 规划大模型：%s",
            settings.PATROL_DAILY_HOUR,
            "启用" if settings.PATROL_LLM_ENABLED else "关闭（规则规划）",
        )
    else:
        logger.info("每日巡检：已关闭（PATROL_ENABLED=false）")
    logger.info("元·智体 后端启动完成 | 数据目录：%s", settings.DATA_DIR)
    logger.info(
        "LLM：%s | Chat：%s | Embedding：%s",
        settings.LLM_BASE_URL,
        settings.LLM_CHAT_MODEL,
        settings.LLM_EMBED_MODEL,
    )
    # 把「课堂小助手到底走不走大模型」写进启动日志：这两项配错时，回答会静默退化成
    # 知识库逐条摘录，界面上和网关故障完全一样，没有日志就无从判断。
    logger.info(
        "问答后端 CHAT_BACKEND=%s | 嵌入后端 EMBEDDING_BACKEND=%s | API Key：%s",
        settings.CHAT_BACKEND,
        settings.EMBEDDING_BACKEND,
        "已配置" if settings.LLM_API_KEY else "未配置",
    )
    if settings.CHAT_BACKEND == "local":
        logger.warning(
            "CHAT_BACKEND=local：课堂小助手只会输出知识库检索摘录（逐条罗列，非自然语言），"
            "全程不调用大模型。需要润色请在 backend/.env 设置 CHAT_BACKEND=auto 并配好 LLM_API_KEY。"
        )
    yield
    # 关闭：停止巡检调度循环，等待任务退出（避免 reload 时留下重复调度）
    if patrol_task is not None:
        patrol_stop.set()
        patrol_task.cancel()
        with suppress(asyncio.CancelledError):
            await patrol_task

app = FastAPI(
    title="元·智体 AI 教学助手 —— 智能答疑与 RAG",
    description="基于 FastAPI + ChromaDB + Ollama 的本地 RAG 问答与学生互助广场。",
    version="1.0.0",
    lifespan=lifespan,
)

# 跨域（本地前端联调）。使用通配来源时不开启 credentials，符合浏览器规范。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


#: 认证检查专用线程池。认证需要查库（用户状态 + 学生选课），若直接写在
#: ``async def`` 中间件里会阻塞事件循环；若借用路由线程池，则每个请求要占
#: 两份线程配额，并发直接腰斩。单独 8 个线程足够支撑每秒数千次主键查询。
_access_pool = ThreadPoolExecutor(
    max_workers=max(2, settings.AUTH_THREADS), thread_name_prefix="yzt-auth"
)


def _check_access(token: str, path: str, selected_term: str,
                  method: str) -> tuple[int, str] | None:
    """同步完成认证与角色判定（在线程池中执行）。

    返回 ``None`` 表示放行，否则返回 ``(业务错误码, 提示文案)``。
    查询用户与选课共用一个会话，避免每个请求开两次连接。
    """
    payload = decode_access_token(token)
    if not payload:
        return 4010, "未登录或登录已过期"

    with SessionLocal() as db:
        user = db.get(User, payload.get("sub"))
        if user is None or user.status != "active":
            return 4010, "未登录或登录已过期"
        role = user.role

        if role == "student" and not path.startswith(("/api/terms", "/api/user/")):
            term = selected_term
            if not term:
                term = db.scalar(select(Term.term_id).where(Term.is_current == 1)) or ""
                if not term:
                    term = db.scalar(
                        select(Term.term_id).order_by(Term.academic_year, Term.semester)
                    ) or ""
            enrolled = db.execute(select(TermEnrollment.id).where(
                TermEnrollment.user_id == user.id,
                TermEnrollment.term_id == term,
                TermEnrollment.status == "active",
            )).first()
            if enrolled is None:
                return 4001, "无权限查看该学期"

    restricted = ("/api/teacher/", "/api/grading/", "/api/dashboard/",
                  "/api/plagiarism/")
    if path.startswith(restricted) and role not in ("teacher", "leader"):
        return 4001, "无权限访问"

    if path.startswith(("/api/course/level-configs", "/api/course/team")) and role != "leader":
        return 4001, "仅课程组长可访问"

    leader_write = (
        path.startswith(("/api/course/materials", "/api/course/level-configs",
                         "/api/course/team", "/api/course/files", "/api/knowledge/"))
        and method not in ("GET", "HEAD")
    )
    if leader_write and role != "leader":
        return 4001, "仅课程组长可操作"
    return None


@app.middleware("http")
async def enforce_api_access(request: Request, call_next):
    """Require a live account and enforce role boundaries for legacy routes."""
    path = request.url.path
    if not path.startswith("/api/") or path in ("/api/health", "/api/user/login"):
        return await call_next(request)

    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    selected_term = request.headers.get("X-Term-Id", "").strip()
    try:
        decision = await asyncio.get_running_loop().run_in_executor(
            _access_pool, _check_access, token, path, selected_term, request.method
        )
    except Exception:  # 认证链路异常不能把整个请求变成未捕获 500
        logger.exception("认证检查失败：%s", path)
        return JSONResponse(content=APIResponse.fail("认证服务繁忙，请稍后重试", code=5000).model_dump())
    if decision is not None:
        code, msg = decision
        return JSONResponse(content=APIResponse.fail(msg, code=code).model_dump())
    return await call_next(request)

app.include_router(qa.router, tags=["qa"])
app.include_router(user.router, tags=["user"])
app.include_router(level.router, tags=["level"])
app.include_router(dashboard.router, tags=["dashboard"])
app.include_router(plagiarism.router, tags=["plagiarism"])
app.include_router(course.router, tags=["course"])
app.include_router(material.router, tags=["material"])
app.include_router(gamification.router, tags=["gamification"])
app.include_router(teacher.router, tags=["teacher"])
app.include_router(grading.router, tags=["grading"])
app.include_router(file.router, tags=["file"])
app.include_router(term.router, tags=["term"])
app.include_router(patrol.router, tags=["patrol"])


# --------------------------- 统一异常处理 ---------------------------
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """请求参数校验失败 -> 统一格式。"""
    return JSONResponse(
        status_code=200,
        content={"code": 4000, "data": None, "msg": f"请求参数错误：{exc.errors()}"},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """兜底异常 -> 统一格式，避免泄漏堆栈给前端。"""
    logger.exception("未捕获异常：%s", exc)
    return JSONResponse(
        status_code=200,
        content={"code": 5000, "data": None, "msg": f"服务器内部错误：{exc}"},
    )


# --------------------------- 基础端点 ---------------------------
@app.get("/", summary="服务信息")
async def root():
    return {
        "code": 0,
        "data": {"service": "yzt-rag", "version": "1.0.0", "docs": "/docs"},
        "msg": "success",
    }


@app.get("/api/health", summary="健康检查")
async def health():
    return {"code": 0, "data": {"status": "ok"}, "msg": "success"}
