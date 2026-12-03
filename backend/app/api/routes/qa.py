"""智能问答（RAG）、知识库管理、求助广场 —— API 路由。

问答检索、问答记录与求助广场均按学期隔离（`X-Term-Id`），归档学期只读。
``/api/knowledge/*`` 为扁平知识库通道，入库切片不绑定学期，各学期通用。
所有接口统一返回 ``{"code", "data", "msg"}``（SSE 流式接口除外）。
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, get_term_id, require_user, term_write_guard
from app.core.embeddings import OllamaError
from app.db import vector_store
from app.db.models.user import User
from app.db.models.qa import PlazaAnswer, PlazaQuestion, QaRecord
from app.db.session import session_scope
from app.models.schemas import (
    APIResponse,
    AskRequest,
    PlazaAnswerCreate,
    PlazaQuestionCreate,
)
from app.services import rag_service, store
from app.services.document_processor import DocumentParseError, process_document

logger = logging.getLogger("yzt")
router = APIRouter()


# ============================ 知识库管理 ============================
async def _ingest_path(saved_path: Path, term_id: str) -> dict:
    """解析 + 向量化入库。解析为 CPU 密集，放线程池避免阻塞事件循环。"""
    chunks = await asyncio.to_thread(process_document, saved_path)
    count = await vector_store.add_chunks(chunks, extra_meta={"term_id": term_id})
    return {"doc": saved_path.name, "chunks": count, "total_in_store": vector_store.count()}


async def _ingest_background(saved_path: Path, term_id: str) -> None:
    try:
        result = await _ingest_path(saved_path, term_id)
        logger.info("后台入库完成：%s", result)
    except Exception as exc:  # 后台任务异常仅记录日志
        logger.exception("后台入库失败（%s）：%s", saved_path.name, exc)


@router.post("/api/knowledge/ingest", summary="上传课程文件并向量化入库")
async def ingest_knowledge(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="课程文件：PDF / DOCX / PPTX / XLSX / XLS / HTML / TXT"),
    background: bool = Query(False, description="true=后台异步处理；false=同步处理并返回切片数"),
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    raw_name = file.filename or ""
    suffix = Path(raw_name).suffix.lower()
    if suffix not in settings.SUPPORTED_EXTENSIONS:
        return APIResponse.fail(
            f"不支持的文件类型：{suffix or '未知'}，"
            f"仅支持 {', '.join(sorted(settings.SUPPORTED_EXTENSIONS))}",
            code=4001,
        )

    # 保存上传文件（全程使用 pathlib.Path）
    settings.ensure_dirs()
    saved_path = settings.UPLOAD_DIR / (Path(raw_name).name or f"upload{suffix}")
    try:
        # UploadFile 的读取与落盘都是阻塞 IO；50MB 课件直接写会卡住整个事件循环，
        # 其他学生的问答/提交请求会一起停顿。改为异步读取 + 线程池写盘。
        content = await file.read()
        await asyncio.to_thread(saved_path.write_bytes, content)
    except Exception as exc:
        return APIResponse.fail(f"文件保存失败：{exc}", code=5001)

    # 后台异步处理（演示 BackgroundTasks）
    if background:
        background_tasks.add_task(_ingest_background, saved_path, term_id)
        return APIResponse.ok(
            {"doc": saved_path.name, "status": "processing"},
            msg="文件已接收，正在后台解析入库",
        )

    # 同步处理（默认，保证“先跑通”并即时返回结果）
    try:
        result = await _ingest_path(saved_path, term_id)
    except DocumentParseError as exc:
        return APIResponse.fail(str(exc), code=4002)
    except OllamaError as exc:
        return APIResponse.fail(str(exc), code=5002)
    except Exception as exc:
        logger.exception("入库失败")
        return APIResponse.fail(f"入库失败：{exc}", code=5000)
    return APIResponse.ok(result, msg="入库成功")


@router.get("/api/knowledge/documents", summary="已入库文档列表")
def list_knowledge_documents(term_id: str = Depends(get_term_id)):
    """列出向量知识库中已入库的文档及其切片数（课程资料管理页用）。"""
    try:
        docs = vector_store.list_documents(term_id)
    except Exception as exc:
        logger.exception("获取知识库文档列表失败")
        return APIResponse.fail(f"获取失败：{exc}", code=5000)
    return APIResponse.ok({"items": docs, "total_chunks": vector_store.count(term_id)})


@router.delete("/api/knowledge/documents/{doc}", summary="删除已入库文档")
def delete_knowledge_document(doc: str, db: Session = Depends(get_db),
                              term_id: str = Depends(get_term_id)):
    """按文档名删除其在向量库中的全部切片。"""
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    try:
        removed = vector_store.delete_document(doc, term_id)
    except Exception as exc:
        logger.exception("删除知识库文档失败")
        return APIResponse.fail(f"删除失败：{exc}", code=5000)
    if removed == 0:
        return APIResponse.fail("文档不存在或已删除", code=4004)
    return APIResponse.ok({"doc": doc, "removed": removed}, msg="删除成功")


# ============================ 智能问答（RAG）============================
@router.post("/api/qa/ask", summary="RAG 智能问答（非流式）")
async def qa_ask(req: AskRequest, term_id: str = Depends(get_term_id),
                 user: User = Depends(require_user)):
    """仅检索本学期课程资料（含无学期归属的通用切片）作答。"""
    try:
        result = await rag_service.answer_question(req.question, user.id, term_id)
    except OllamaError as exc:
        return APIResponse.fail(str(exc), code=5002)
    except Exception as exc:
        logger.exception("问答失败")
        return APIResponse.fail(f"问答失败：{exc}", code=5000)
    return APIResponse.ok(result)


@router.post("/api/qa/ask/stream", summary="RAG 智能问答（SSE 流式）")
async def qa_ask_stream(req: AskRequest, term_id: str = Depends(get_term_id),
                        user: User = Depends(require_user)):
    async def event_generator():
        try:
            async for event in rag_service.answer_question_stream(
                req.question, user.id, term_id
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except OllamaError as exc:
            yield f"data: {json.dumps({'type': 'error', 'msg': str(exc)}, ensure_ascii=False)}\n\n"
        except Exception as exc:  # noqa: BLE001
            logger.exception("流式问答失败")
            yield f"data: {json.dumps({'type': 'error', 'msg': f'流式问答失败：{exc}'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 禁用 Nginx 缓冲，确保逐字下发
        },
    )


# ============================ 求助广场 ============================
@router.post("/api/plaza/questions", summary="发布求助问题")
def create_plaza_question(req: PlazaQuestionCreate, db: Session = Depends(get_db),
                          term_id: str = Depends(get_term_id),
                          user: User = Depends(require_user)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    try:
        with session_scope() as session:
            question = store.create_question(session, user.id, req.title, req.content,
                                             term_id=term_id)
    except Exception as exc:
        logger.exception("发布问题失败")
        return APIResponse.fail(f"发布失败：{exc}", code=5000)
    return APIResponse.ok(question, msg="发布成功")


@router.get("/api/plaza/questions", summary="获取问题列表（分页 + 状态筛选）")
def list_plaza_questions(
    status: Optional[str] = Query(None, description="状态筛选：open / resolved"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    term_id: str = Depends(get_term_id),
):
    try:
        with session_scope() as session:
            data = store.list_questions(session, status, page, page_size, term_id=term_id)
    except Exception as exc:
        logger.exception("查询问题列表失败")
        return APIResponse.fail(f"查询失败：{exc}", code=5000)
    return APIResponse.ok(data)


@router.get("/api/plaza/questions/{question_id}", summary="获取问题详情（含回答）")
def get_plaza_question(question_id: int, term_id: str = Depends(get_term_id)):
    with session_scope() as session:
        question = store.get_question_with_answers(session, question_id)
    if question is None or question["termId"] != term_id:
        return APIResponse.fail("问题不存在", code=4004)
    return APIResponse.ok(question)


@router.post("/api/plaza/questions/{question_id}/answers", summary="回答某个问题")
def answer_plaza_question(question_id: int, req: PlazaAnswerCreate,
                          db: Session = Depends(get_db),
                          term_id: str = Depends(get_term_id),
                          user: User = Depends(require_user)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    question = db.get(PlazaQuestion, question_id)
    if not question or question.termId != term_id:
        return APIResponse.fail("问题不存在", code=4004)
    try:
        with session_scope() as session:
            answer = store.create_answer(session, question_id, user.id, req.content)
    except Exception as exc:
        logger.exception("回答失败")
        return APIResponse.fail(f"回答失败：{exc}", code=5000)
    if answer is None:
        return APIResponse.fail("问题不存在", code=4004)
    return APIResponse.ok(answer, msg="回答成功")


@router.post("/api/plaza/answers/{answer_id}/accept", summary="采纳回答（回答者互助积分 +1）")
def accept_plaza_answer(answer_id: int, db: Session = Depends(get_db),
                        term_id: str = Depends(get_term_id),
                        user: User = Depends(require_user)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    answer_row = db.get(PlazaAnswer, answer_id)
    question = db.get(PlazaQuestion, answer_row.questionId) if answer_row else None
    if not question or question.termId != term_id:
        return APIResponse.fail("回答不存在", code=4004)
    if question.userId != user.id:
        return APIResponse.fail("只有提问者可以采纳回答", code=4001)
    try:
        with session_scope() as session:
            result = store.accept_answer(session, answer_id)
            help_score = store.get_user_help_score(session, result["answerer_id"]) if result else None
    except Exception as exc:
        logger.exception("采纳失败")
        return APIResponse.fail(f"采纳失败：{exc}", code=5000)

    if result is None:
        return APIResponse.fail("回答不存在", code=4004)

    payload = {
        "answer_id": result["answer_id"],
        "question_id": result["question_id"],
        "answerer_id": result["answerer_id"],
        "help_score": help_score,
    }
    if result.get("already_accepted"):
        return APIResponse.ok(payload, msg="该回答此前已被采纳")
    return APIResponse.ok(payload, msg="采纳成功，回答者互助积分 +1")


# ============================ 课堂小助手流转 ============================
@router.get("/api/qa/history", summary="获取当前学生提问历史")
def list_qa_history(page: int = Query(1, ge=1),
                    page_size: int = Query(20, ge=1, le=100),
                    user: User = Depends(require_user),
                    term_id: str = Depends(get_term_id)):
    """学生查看自己本学期的提问历史（含自动回答与流转记录）。"""
    with session_scope() as session:
        data = store.list_qa_records(session, user_id=user.id, page=page, page_size=page_size,
                                     term_id=term_id)
    return APIResponse.ok(data)


@router.get("/api/qa/forwarded", summary="获取流转给教师的问题列表")
def list_forwarded_questions(page: int = Query(1, ge=1),
                             page_size: int = Query(20, ge=1, le=100),
                             user: User = Depends(require_user),
                             term_id: str = Depends(get_term_id)):
    """教师查看本学期流转问题（status=forwarded）。"""
    if user.role not in ("teacher", "leader"):
        return APIResponse.fail("无权限：仅教师/课程组长可查看流转问题", code=4001)
    with session_scope() as session:
        data = store.list_qa_records(session, status="forwarded", page=page, page_size=page_size,
                                     term_id=term_id)
    return APIResponse.ok(data)


@router.put("/api/qa/questions/{question_id}/resolve", summary="教师解答流转问题")
def resolve_qa_question(question_id: int, answer: str = Body(..., embed=True),
                        user: User = Depends(require_user),
                        db: Session = Depends(get_db),
                        term_id: str = Depends(get_term_id)):
    """教师解答流转问题，写 answer 并置 status=resolved。"""
    if user.role not in ("teacher", "leader"):
        return APIResponse.fail("无权限：仅教师/课程组长可解答流转问题", code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    record = db.get(QaRecord, question_id)
    if not record or record.termId != term_id:
        return APIResponse.fail("问题不存在", code=4004)
    with session_scope() as session:
        ok = store.resolve_qa_record(session, question_id, answer)
    if not ok:
        return APIResponse.fail("问题不存在", code=4004)
    return APIResponse.ok(None, msg="解答成功")
