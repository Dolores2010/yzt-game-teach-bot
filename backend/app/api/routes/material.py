"""课程资料文件夹树 / 文件 —— API 路由。

本地 material 体系：经 :mod:`app.db.material_store` 落库、
:mod:`app.services.material_rag` 同步知识库，支持上传自动入库、zip 打包下载，
以及 :mod:`app.services.material_inherit` 的跨学年选择性继承。

资料按学期隔离（请求头 ``X-Term-Id``）：列表只返回本学期资料，
写操作在归档学期被拒绝（``code=4003``）。
所有接口统一返回 ``{"code", "data", "msg"}``（文件/文件夹下载除外）。
"""
from __future__ import annotations

import asyncio
import io
import logging
import uuid
import zipfile
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, File, Path as PathParam, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, get_term_id, term_write_guard
from app.db import material_store as mdb
from app.models.schemas import APIResponse
from app.services import material_inherit, material_rag

logger = logging.getLogger("yzt")

router = APIRouter()

# 课程资料允许上传的文件类型。可入库类型恒为可上传类型的子集，
# 因此直接以入库白名单为基准再补「仅存储」类型，避免两处白名单各自漂移
# （历史上二者不一致，导致 .doc/.xls 上传成功却提示「不支持入库」）。
MATERIAL_ALLOWED_EXTENSIONS = settings.SUPPORTED_EXTENSIONS


# ============================= 文件夹 =============================
@router.get("/api/course/materials/folders", summary="获取课程资料文件夹列表（扁平，前端建树）")
def get_material_folders(term_id: str = Depends(get_term_id),
                         termId: str = Query(None, description="指定学期（继承选择器用）")):
    """默认返回本学期文件夹；``termId`` 显式指定时按该学期查（跨学年继承选源用）。"""
    return APIResponse.ok(mdb.list_material_folders(termId or term_id))


@router.post("/api/course/materials/folders", summary="新建课程资料文件夹")
def create_material_folder(
    folder_name: str = Body(..., embed=True, description="文件夹名称"),
    parent_id: str = Body("", embed=True, description="父文件夹ID（空=根目录）"),
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    if parent_id and (not (parent := mdb.get_material_folder(parent_id))
                      or parent["term_id"] != term_id):
        return APIResponse.fail("父文件夹不存在", code=4004)
    folder_id = f"mf_{uuid.uuid4().hex[:8]}"
    result = mdb.create_material_folder(
        folder_id=folder_id,
        folder_name=folder_name,
        parent_id=parent_id or None,
        term_id=term_id,
    )
    if result is None:
        return APIResponse.fail("同层级下已存在同名文件夹", code=4009)
    return APIResponse.ok(result, msg="文件夹创建成功")


@router.put("/api/course/materials/folders/{folder_id}", summary="重命名课程资料文件夹")
def rename_material_folder(
    folder_id: str = PathParam(..., description="文件夹ID"),
    folder_name: str = Body(..., embed=True, description="新文件夹名称"),
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    folder = mdb.get_material_folder(folder_id)
    if not folder or folder["term_id"] != term_id:
        return APIResponse.fail("文件夹不存在", code=4004)
    result = mdb.update_material_folder(folder_id, folder_name=folder_name)
    if result is None:
        return APIResponse.fail("同层级下已存在同名文件夹", code=4009)
    return APIResponse.ok(result, msg="文件夹重命名成功")


@router.delete("/api/course/materials/folders/{folder_id}", summary="删除课程资料文件夹（递归，同步清理知识库）")
async def delete_material_folder(folder_id: str = PathParam(..., description="文件夹ID"),
                                 db: Session = Depends(get_db),
                                 term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    folder = mdb.get_material_folder(folder_id)
    if not folder or folder["term_id"] != term_id:
        return APIResponse.fail("文件夹不存在", code=4004)
    result = await material_rag.purge_subtree(folder_id)
    return APIResponse.ok(result, msg="文件夹已删除，知识库已同步")


# ============================= 文件 =============================
@router.get("/api/course/materials/files", summary="按文件夹获取课程资料文件列表")
def get_material_files(folder_id: str = Query(None, description="文件夹ID（空=根目录）"),
                       term_id: str = Depends(get_term_id),
                       termId: str = Query(None, description="指定学期（继承选择器用）")):
    return APIResponse.ok({
        "items": mdb.list_material_files_by_folder(folder_id or None, termId or term_id)
    })


def _material_index_message(action: str, result: dict) -> str:
    """把「文件落盘」与「知识库入库」两件事分别说清楚。"""
    status = result.get("status")
    if status == "indexed":
        verb = "成功" if action == "重新入库" else "并入库成功"
        return f"{action}{verb}：切片 {result.get('chunks', 0)} 条"
    if status == "skipped":
        if action == "重新入库":
            return "重新入库失败：该文件类型不支持知识库入库"
        return f"{action}成功；该文件类型不支持知识库入库"
    error = result.get("error") or "知识库服务暂时不可用"
    if action == "重新入库":
        return f"重新入库失败：{error}"
    return f"{action}成功，但知识库入库失败：{error}"


@router.post("/api/course/materials/files", summary="上传课程资料文件（自动入知识库）")
async def upload_material_file(
    file: UploadFile = File(..., description="课程资料：pdf/doc/docx/ppt/pptx/xls/xlsx"),
    folder_id: str = Body("", embed=True, description="所属文件夹ID（空=根目录）"),
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    raw_name = file.filename or ""
    suffix = Path(raw_name).suffix.lower()
    if suffix not in MATERIAL_ALLOWED_EXTENSIONS:
        return APIResponse.fail(
            f"不支持的文件类型：{suffix or '未知'}，"
            f"仅支持 {', '.join(sorted(MATERIAL_ALLOWED_EXTENSIONS))}",
            code=4001,
        )

    if folder_id and (not (folder := mdb.get_material_folder(folder_id))
                      or folder["term_id"] != term_id):
        return APIResponse.fail("文件夹不存在", code=4004)
    settings.ensure_dirs()
    folder_key = folder_id or None
    # 同名覆盖：同学期 + 同文件夹下已存在同名资料时复用原记录与原 file_id，
    # 使 material_rag.index_file 按 file_id 幂等重建切片，知识库不会残留旧版本内容。
    existing = mdb.find_material_file_by_name(Path(raw_name).name, folder_key, term_id)
    file_id = existing["file_id"] if existing else f"mfile_{uuid.uuid4().hex[:8]}"
    saved_path = settings.UPLOAD_DIR / f"{file_id}_{Path(raw_name).name}"
    try:
        content = await file.read()
        await asyncio.to_thread(saved_path.write_bytes, content)
    except Exception as exc:
        return APIResponse.fail(f"文件保存失败：{exc}", code=5000)

    if existing:
        old_path = existing.get("file_path")
        if old_path and Path(old_path) != saved_path:
            try:
                Path(old_path).unlink(missing_ok=True)
            except Exception:
                pass
        mdb.update_material_file(
            file_id,
            file_path=str(saved_path),
            file_size=len(content),
            suffix=suffix,
            status="pending",
        )
        row = mdb.get_material_file(file_id)
        index_result = await material_rag.index_file(row)
        return APIResponse.ok(
            mdb.get_material_file(file_id),
            msg=_material_index_message("同名文件覆盖", index_result),
        )

    row = mdb.create_material_file(
        file_id=file_id,
        file_name=Path(raw_name).name,
        file_path=str(saved_path),
        file_size=len(content),
        folder_id=folder_key,
        suffix=suffix,
        term_id=term_id,
    )
    # 同步入库，使返回行携带最终 status/chunk_count
    index_result = await material_rag.index_file(row)
    return APIResponse.ok(
        mdb.get_material_file(file_id),
        msg=_material_index_message("文件上传", index_result),
    )


@router.put("/api/course/materials/files/{file_id}/replace", summary="替换课程资料文件（自动重建知识库索引）")
async def replace_material_file(
    file_id: str = PathParam(..., description="文件ID"),
    file: UploadFile = File(..., description="新文件"),
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    row = mdb.get_material_file(file_id)
    if not row or row["term_id"] != term_id:
        return APIResponse.fail("文件不存在", code=4004)

    raw_name = file.filename or row["file_name"]
    suffix = Path(raw_name).suffix.lower()
    if suffix not in MATERIAL_ALLOWED_EXTENSIONS:
        return APIResponse.fail(
            f"不支持的文件类型：{suffix or '未知'}，"
            f"仅支持 {', '.join(sorted(MATERIAL_ALLOWED_EXTENSIONS))}",
            code=4001,
        )

    settings.ensure_dirs()
    new_path = settings.UPLOAD_DIR / f"{file_id}_{Path(raw_name).name}"
    try:
        content = await file.read()
        await asyncio.to_thread(new_path.write_bytes, content)
    except Exception as exc:
        return APIResponse.fail(f"文件保存失败：{exc}", code=5000)

    # 删除旧磁盘文件（路径若变化）
    old_path = row.get("file_path")
    if old_path and Path(old_path) != new_path:
        try:
            Path(old_path).unlink(missing_ok=True)
        except Exception:
            pass

    mdb.update_material_file(
        file_id,
        file_name=Path(raw_name).name,
        file_path=str(new_path),
        file_size=len(content),
        suffix=suffix,
    )
    index_result = await material_rag.index_file(mdb.get_material_file(file_id))
    return APIResponse.ok(
        mdb.get_material_file(file_id),
        msg=_material_index_message("文件替换", index_result),
    )


@router.put("/api/course/materials/files/{file_id}", summary="重命名课程资料文件")
async def rename_material_file(
    file_id: str = PathParam(..., description="文件ID"),
    file_name: str = Body(..., embed=True, description="新文件名（含后缀）"),
    db: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    row = mdb.get_material_file(file_id)
    if not row or row["term_id"] != term_id:
        return APIResponse.fail("文件不存在", code=4004)

    suffix = Path(file_name).suffix.lower() or row.get("suffix") or ""
    mdb.update_material_file(file_id, file_name=file_name, suffix=suffix)
    # 重新入库使 Chroma 引用名（doc）与新文件名一致
    index_result = await material_rag.index_file(mdb.get_material_file(file_id))
    return APIResponse.ok(
        mdb.get_material_file(file_id),
        msg=_material_index_message("重命名", index_result),
    )


@router.post("/api/course/materials/files/{file_id}/reindex", summary="重新加入知识库")
async def reindex_material_file(file_id: str = PathParam(..., description="文件ID"),
                                db: Session = Depends(get_db),
                                term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    row = mdb.get_material_file(file_id)
    if not row or row["term_id"] != term_id:
        return APIResponse.fail("文件不存在", code=4004)
    index_result = await material_rag.index_file(row)
    return APIResponse.ok(
        mdb.get_material_file(file_id),
        msg=_material_index_message("重新入库", index_result),
    )


@router.delete("/api/course/materials/files/{file_id}", summary="删除课程资料文件（同步清理知识库）")
async def delete_material_file(file_id: str = PathParam(..., description="文件ID"),
                               db: Session = Depends(get_db),
                               term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked
    row = mdb.get_material_file(file_id)
    if not row or row["term_id"] != term_id:
        return APIResponse.fail("文件不存在", code=4004)
    result = await material_rag.purge_file(file_id)
    return APIResponse.ok(result, msg="删除成功，知识库已同步")


# ============================= 跨学年继承 =============================
@router.post("/api/course/materials/inherit", summary="从旧学年继承课程资料")
async def inherit_course_materials(payload: dict = Body(...), db: Session = Depends(get_db),
                                   term_id: str = Depends(get_term_id)):
    """把源学期选中的文件夹 / 文件复制到当前学期（复制而非引用）。

    body：``{"fromTermId": str, "folderIds": [...], "fileIds": [...]}``
    """
    blocked = term_write_guard(db, term_id)
    if blocked:
        return blocked

    from_term = (payload.get("fromTermId") or "").strip()
    if not from_term:
        return APIResponse.fail("请选择来源学期", code=4001)
    if from_term == term_id:
        return APIResponse.fail("来源学期不能与当前学期相同", code=4001)

    folder_ids = payload.get("folderIds") or []
    file_ids = payload.get("fileIds") or []
    if not folder_ids and not file_ids:
        return APIResponse.fail("请至少选择一个文件夹或文件", code=4001)

    try:
        result = await material_inherit.inherit_materials(from_term, term_id, folder_ids, file_ids)
    except Exception as exc:
        logger.exception("资料继承失败")
        return APIResponse.fail(f"继承失败：{exc}", code=5000)
    return APIResponse.ok(
        result,
        msg=f"继承完成：新建文件夹 {result['folders']} 个，"
            f"复制文件 {result['files']} 个，跳过 {result['skipped']} 个",
    )


# ============================= 下载 =============================
def _content_disposition(filename: str) -> str:
    """构造兼容中文名的 Content-Disposition（RFC 5987）。"""
    return f"attachment; filename*=UTF-8''{quote(filename)}"


@router.get("/api/course/materials/files/{file_id}/download", summary="下载课程资料文件")
def download_material_file(file_id: str = PathParam(..., description="文件ID"),
                           term_id: str = Depends(get_term_id)):
    row = mdb.get_material_file(file_id)
    if not row or row["term_id"] != term_id or not row.get("file_path") or not Path(row["file_path"]).exists():
        # 下载接口无法用 APIResponse 承载错误（前端按 blob 处理），返回 JSON 由前端探测
        return JSONResponse(
            status_code=200,
            content={"code": 4004, "data": None, "msg": "文件不存在或已被删除"},
        )

    file_path = Path(row["file_path"])
    # 用 Response 整体下发而非 StreamingResponse(io.BytesIO(...))：
    # BytesIO 是按行迭代的，二进制内容平均每 257 字节就被切成一个 ASGI 分片，
    # 一个 10MB 课件要走 4 万次事件循环往返，事件循环稍有占用就慢到不可用。
    # 文件内容此处本就已整体读入内存，一次性返回不额外增加内存占用。
    return Response(
        content=file_path.read_bytes(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": _content_disposition(row["file_name"])},
    )


@router.get("/api/course/materials/folders/{folder_id}/download", summary="下载课程资料文件夹（递归打包 zip）")
def download_material_folder(folder_id: str = PathParam(..., description="文件夹ID"),
                             term_id: str = Depends(get_term_id)):
    root = mdb.get_material_folder(folder_id)
    if not root or root["term_id"] != term_id:
        return JSONResponse(
            status_code=200,
            content={"code": 4004, "data": None, "msg": "文件夹不存在"},
        )

    tree = mdb.get_material_folder_descendants(folder_id)
    # 构建 folder_id -> 相对根文件夹的路径，用于 zip 内的目录结构
    all_folders = {f["folder_id"]: f for f in mdb.list_material_folders()}
    rel_cache: dict[str, str] = {}

    def rel_path(fid: str) -> str:
        if fid == folder_id:
            return ""
        if fid in rel_cache:
            return rel_cache[fid]
        node = all_folders.get(fid)
        if not node:
            return ""
        parent = node.get("parent_id")
        prefix = rel_path(parent) if parent else ""
        path = f"{prefix}/{node['folder_name']}" if prefix else node["folder_name"]
        rel_cache[fid] = path
        return path

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in tree.get("files", []):
            disk = f.get("file_path")
            if not disk or not Path(disk).exists():
                continue
            sub = rel_path(f.get("folder_id") or folder_id)
            arcname = f"{sub}/{f['file_name']}" if sub else f["file_name"]
            zf.write(disk, arcname=arcname)

    zip_name = f"{root['folder_name']}.zip"
    # 同上：整包一次性下发，避免 BytesIO 按行迭代把 zip 切成十万级分片
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": _content_disposition(zip_name)},
    )
