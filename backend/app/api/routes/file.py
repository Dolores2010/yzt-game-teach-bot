"""云盘式课程资料管理 —— API 路由。

文件/文件夹无限嵌套目录树；文件实体平铺存 data/uploads/{uuid}.{ext}。
文档型文件（pdf/docx/pptx/xlsx/xls/html/txt 等）可手动「加入知识库」向量化，
与 RAG 解耦；支持类型取自 ``settings.SUPPORTED_EXTENSIONS``。
所有接口统一返回 ``{"code", "data", "msg"}``，仅 leader 可访问。

目录树按学期隔离（请求头 ``X-Term-Id``）：同一教师在不同学年看到各自的
云盘内容；归档学期只读（``code=4003``）。入库切片写入 ``term_id``，
使课堂小助手检索时不串学年。
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, get_term_id, require_user, term_write_guard
from app.db import vector_store
from app.db.models.course_file import CourseFile
from app.db.models.user import User
from app.models.schemas import APIResponse
from app.services.document_processor import DocumentParseError, process_document

logger = logging.getLogger("yzt")
router = APIRouter()

# 上传大小上限：500MB（本地部署，磁盘/内存有限）
MAX_UPLOAD_BYTES = 500 * 1024 * 1024

# 可加入知识库的扩展名。直接引 settings.SUPPORTED_EXTENSIONS，不再复制一份：
# 两处各自维护时必然漂移（历史问题：云盘报「仅支持 PDF/DOCX/PPTX」，
# 而课程资料那边已能入库 xls/html）。
_INGESTIBLE = settings.SUPPORTED_EXTENSIONS

# 允许上传的扩展名白名单（存任意，但仅 _INGESTIBLE 可向量化入库）
_UPLOADABLE = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".md", ".csv",
    ".htm", ".html",
    ".png", ".jpg", ".jpeg", ".gif",
    ".mp4", ".avi", ".mov", ".webm", ".mkv",
    ".zip", ".rar", ".7z",
} | _INGESTIBLE
# 视频扩展名（上传时必填标题+介绍）
_VIDEO = {".mp4", ".avi", ".mov", ".webm", ".mkv"}


def _require_leader(user: User) -> str | None:
    """校验 leader 权限，返回错误提示或 None。"""
    if user.role != "leader":
        return "无权限：仅课程组长可管理课程资料"
    return None


def _next_id(db) -> str:
    """生成下一个 CourseFile id：按当前数量递增（跨学期不复用）。"""
    count = db.query(CourseFile).count()
    return f"cf{count + 1:04d}"


def _list_children(db, parent_id: str | None, term_id: str) -> list[CourseFile]:
    """列出某目录下本学期的直接子项（文件夹在前，再按名称排序）。"""
    stmt = select(CourseFile).where(CourseFile.termId == term_id)
    if parent_id:
        stmt = stmt.where(CourseFile.parentId == parent_id)
    else:
        stmt = stmt.where(CourseFile.parentId.is_(None))
    items = db.execute(stmt).scalars().all()
    # 文件夹在前，同类按名称排序
    items.sort(key=lambda x: (0 if x.type == "folder" else 1, x.name))
    return items


def _is_ancestor_of(db, ancestor_id: str, node_id: str) -> bool:
    """判断 ancestor_id 是否是 node_id 的祖先（含自身），用于移动防环。"""
    cur_id = node_id
    visited: set[str] = set()
    while cur_id:
        if cur_id in visited:  # 防御性：避免异常环
            break
        visited.add(cur_id)
        if cur_id == ancestor_id:
            return True
        node = db.get(CourseFile, cur_id)
        if not node:
            break
        cur_id = node.parentId
    return False


def _build_breadcrumb(db, file_id: str | None) -> list[dict]:
    """构建从根到当前目录的祖先链（面包屑）。"""
    chain: list[dict] = []
    cur_id = file_id
    visited: set[str] = set()
    while cur_id and cur_id not in visited:
        visited.add(cur_id)
        node = db.get(CourseFile, cur_id)
        if not node or node.type != "folder":
            break
        chain.append({"id": node.id, "name": node.name})
        cur_id = node.parentId
    chain.reverse()
    return chain


@router.get("/api/course/files", summary="列出当前目录的文件/文件夹")
def list_files(parentId: str = Query(None, description="父文件夹 id，空为根目录"),
               user: User = Depends(require_user), db: Session = Depends(get_db),
               term_id: str = Depends(get_term_id)):
    """返回当前层子项（文件夹在前）+ 从根到当前的面包屑祖先链。"""
    items = _list_children(db, parentId, term_id)
    return APIResponse.ok({
        "list": [f.to_dict() for f in items],
        "path": _build_breadcrumb(db, parentId),
    })


@router.post("/api/course/files/folder", summary="新建文件夹")
def create_folder(payload: dict = Body(...),
                  user: User = Depends(require_user), db: Session = Depends(get_db),
                  term_id: str = Depends(get_term_id)):
    err = _require_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    name = (payload.get("name") or "").strip()
    if not name:
        return APIResponse.fail("文件夹名称不能为空", code=4001)
    parent_id = payload.get("parentId")
    if parent_id:
        parent = db.get(CourseFile, parent_id)
        if not parent or parent.type != "folder" or parent.termId != term_id:
            return APIResponse.fail("父文件夹不存在", code=4004)
    folder = CourseFile(
        id=_next_id(db), name=name, type="folder",
        parentId=parent_id, fileType="", fileSize=0,
        uploadedBy=user.realName, termId=term_id,
    )
    db.add(folder)
    db.flush()
    return APIResponse.ok(folder.to_dict(), msg="文件夹创建成功")


@router.post("/api/course/files/upload", summary="上传文件")
def upload_file(file: UploadFile = File(..., description="待上传文件"),
                parentId: str = Form(None),
                title: str = Form(None),
                description: str = Form(None),
                user: User = Depends(require_user), db: Session = Depends(get_db),
                term_id: str = Depends(get_term_id)):
    err = _require_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    raw_name = file.filename or ""
    suffix = Path(raw_name).suffix.lower()
    if suffix not in _UPLOADABLE:
        return APIResponse.fail(
            f"不支持的文件类型：{suffix or '未知'}", code=4001,
        )

    if parentId:
        parent = db.get(CourseFile, parentId)
        if not parent or parent.type != "folder" or parent.termId != term_id:
            return APIResponse.fail("父文件夹不存在", code=4004)

    # 视频必填标题 + 介绍
    if suffix in _VIDEO:
        if not (title or "").strip() or not (description or "").strip():
            return APIResponse.fail("视频上传需提供标题和介绍", code=4001)

    # 流式写盘，累计大小校验上限
    # 路由为同步函数（跑在线程池里，避免大文件上传阻塞事件循环），
    # 故直接读 UploadFile 底层的 SpooledTemporaryFile，而非 await file.read()
    settings.ensure_dirs()
    saved_name = f"{uuid.uuid4().hex}{suffix}"
    saved_path = settings.UPLOAD_DIR / saved_name
    total = 0
    try:
        with saved_path.open("wb") as f:
            while True:
                chunk = file.file.read(1024 * 1024)  # 1MB 分块
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    f.close()
                    saved_path.unlink(missing_ok=True)
                    return APIResponse.fail(
                        f"文件超出上限 {MAX_UPLOAD_BYTES // (1024 * 1024)}MB", code=4001,
                    )
                f.write(chunk)
    except Exception as exc:
        saved_path.unlink(missing_ok=True)
        return APIResponse.fail(f"文件保存失败：{exc}", code=5001)

    file_type = suffix.lstrip(".")
    rec = CourseFile(
        id=_next_id(db), name=raw_name or saved_name, type="file",
        parentId=parentId, fileType=file_type, fileSize=total,
        filePath=f"uploads/{saved_name}", title=title, description=description,
        uploadedBy=user.realName, termId=term_id,
    )
    db.add(rec)
    db.flush()
    return APIResponse.ok(rec.to_dict(), msg="上传成功")


@router.delete("/api/course/files/{file_id}", summary="删除文件/文件夹")
def delete_file(file_id: str, user: User = Depends(require_user),
                db: Session = Depends(get_db), term_id: str = Depends(get_term_id)):
    err = _require_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    node = db.get(CourseFile, file_id)
    if not node or node.termId != term_id:
        return APIResponse.fail("文件不存在", code=4004)

    # 递归收集待删节点（含子孙）
    to_delete: list[CourseFile] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        to_delete.append(cur)
        if cur.type == "folder":
            children = db.query(CourseFile).filter(CourseFile.parentId == cur.id).all()
            stack.extend(children)

    for item in to_delete:
        # 删除文件实体
        if item.type == "file" and item.filePath:
            (settings.DATA_DIR / item.filePath).unlink(missing_ok=True)
        # 删除知识库向量（入库时 doc=文件 id）
        if item.ingested:
            try:
                vector_store.delete_by_doc(item.id)
            except Exception as exc:  # noqa: BLE001
                logger.warning("清理向量失败（%s）：%s", item.id, exc)
        db.delete(item)
    db.flush()
    return APIResponse.ok(None, msg="删除成功")


@router.put("/api/course/files/{file_id}/move", summary="移动文件/文件夹")
def move_file(file_id: str, payload: dict = Body(...),
              user: User = Depends(require_user), db: Session = Depends(get_db),
              term_id: str = Depends(get_term_id)):
    err = _require_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    node = db.get(CourseFile, file_id)
    if not node or node.termId != term_id:
        return APIResponse.fail("文件不存在", code=4004)

    parent_id = payload.get("parentId")  # None 表示移到根目录
    if parent_id:
        target = db.get(CourseFile, parent_id)
        # 跨学期移动会打乱学年归属，故目标必须同属本学期
        if not target or target.type != "folder" or target.termId != term_id:
            return APIResponse.fail("目标文件夹不存在", code=4004)
        # 防环：目标不能是自身或自身子孙
        if parent_id == file_id or _is_ancestor_of(db, file_id, parent_id):
            return APIResponse.fail("不能移动到自身或其子目录下", code=4001)

    node.parentId = parent_id
    db.flush()
    return APIResponse.ok(node.to_dict(), msg="移动成功")


@router.get("/api/course/files/{file_id}/download", summary="下载文件")
def download_file(file_id: str, user: User = Depends(require_user),
                  db: Session = Depends(get_db), term_id: str = Depends(get_term_id)):
    node = db.get(CourseFile, file_id)
    if not node or node.type != "file" or node.termId != term_id:
        return APIResponse.fail("文件不存在", code=4004)
    abs_path = settings.DATA_DIR / node.filePath if node.filePath else None
    if not abs_path or not abs_path.exists():
        return APIResponse.fail("文件实体不存在", code=4004)
    return FileResponse(
        path=str(abs_path),
        filename=node.name,
        media_type="application/octet-stream",
    )


@router.post("/api/course/files/{file_id}/ingest", summary="加入知识库（向量化入库）")
async def ingest_file(file_id: str, user: User = Depends(require_user),
                      db: Session = Depends(get_db), term_id: str = Depends(get_term_id)):
    """将文档型文件解析切片后入向量库，供课堂小助手 RAG 检索。

    真实格式由文件内容嗅探决定，扩展名只作兜底（教务系统导出的 .doc
    常是 HTML，同样能正常入库）。切片带本学期标记，检索时不会串到其他学年。
    """
    err = _require_leader(user)
    if err:
        return APIResponse.fail(err, code=4001)
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    node = db.get(CourseFile, file_id)
    if not node or node.type != "file" or node.termId != term_id:
        return APIResponse.fail("文件不存在", code=4004)

    suffix = Path(node.name).suffix.lower()
    if suffix not in _INGESTIBLE:
        supported = " / ".join(sorted(e.lstrip(".").upper() for e in _INGESTIBLE))
        return APIResponse.fail(
            f"仅支持 {supported} 加入知识库，当前类型 {suffix or '未知'}", code=4001,
        )
    if not node.filePath:
        return APIResponse.fail("文件实体不存在", code=4004)

    abs_path = settings.DATA_DIR / node.filePath
    if not abs_path.exists():
        return APIResponse.fail("文件实体不存在", code=4004)

    # 重复入库先清旧向量（doc=文件 id）
    try:
        vector_store.delete_by_doc(node.id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("清理旧向量失败（%s）：%s", node.id, exc)

    try:
        chunks = await asyncio.to_thread(process_document, abs_path)
        # chunk 的 doc 用文件 id，保证删除精确；page 透传
        for c in chunks:
            c["doc"] = node.id
        count = await vector_store.add_chunks(chunks, extra_meta={"term_id": term_id})
    except DocumentParseError as exc:
        return APIResponse.fail(str(exc), code=4002)
    except Exception as exc:
        logger.exception("入库失败")
        return APIResponse.fail(f"入库失败：{exc}", code=5000)

    node.ingested = True
    db.flush()
    return APIResponse.ok(
        {"doc": node.name, "chunks": count, "total_in_store": vector_store.count()},
        msg=f"加入知识库成功：切片 {count} 条",
    )
