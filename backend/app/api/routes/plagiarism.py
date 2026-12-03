"""查重系统 —— API 路由。

所有接口统一返回 ``{"code", "data", "msg"}``。数据访问经 ORM 版
:mod:`app.db.plagiarism_store`（含作业文件/文件夹操作再导出）。

作业文件、文件夹与查重任务均按学期隔离（请求头 ``X-Term-Id``），
归档学期只读（``code=4003``）；查重阈值配置与报告模板为全局共享，不分学期。
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import List

from fastapi import (
    APIRouter, BackgroundTasks, Body, Depends, File, Path as PathParam, Query, UploadFile,
)
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_db, get_term_id, term_write_guard
from app.db import plagiarism_store as db
from app.models.schemas import APIResponse
from app.services.plagiarism_service import (
    process_plagiarism_task,
    process_plagiarism_task_from_files,
)

router = APIRouter()


def _task_in_term(task_id: str, term_id: str):
    task = db.get_plagiarism_task(task_id)
    return task if task and task.get("term_id") == term_id else None


def _record_in_term(record_id: int, term_id: str):
    record = db.get_plagiarism_record(record_id)
    return record if record and _task_in_term(record["task_id"], term_id) else None


# ============================= 作业文件管理 =============================
@router.get("/api/plagiarism/files", summary="获取作业文件列表")
def get_assignment_files(
    assignment_id: str = Query(None, description="作业ID筛选"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1),
    term_id: str = Depends(get_term_id),
):
    files = db.list_assignment_files(assignment_id, page, page_size, term_id)
    return APIResponse.ok(files)


@router.post("/api/plagiarism/files", summary="上传作业文件")
def upload_assignment_file(
    file: UploadFile = File(..., description="学生作业压缩包（.zip）"),
    assignment_name: str = Body("", embed=True, description="作业名称"),
    folder_id: str = Body("", embed=True, description="文件夹ID"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    if not file.filename or not file.filename.endswith(".zip"):
        return APIResponse.fail("仅支持 .zip 格式的压缩包", code=4001)
    if folder_id:
        folder = db.get_folder(folder_id)
        if not folder or folder.get("term_id") != term_id:
            return APIResponse.fail("文件夹不存在", code=4004)

    settings.ensure_dirs()
    folder_key = folder_id if folder_id else None
    # 同名覆盖：同学期 + 同文件夹下已存在同名作业时复用原记录，不再堆积多份。
    # 沿用原 file_id，使引用该文件的查重任务（source_file_ids）仍指向同一份作业。
    existing = db.find_assignment_file_by_name(file.filename, folder_key, term_id)
    file_id = existing["file_id"] if existing else f"file_{uuid.uuid4().hex[:8]}"
    file_path = settings.UPLOAD_DIR / f"{file_id}_{file.filename}"

    try:
        content = file.file.read()
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as exc:
        return APIResponse.fail(f"文件保存失败：{exc}", code=5000)

    if existing:
        # 旧版本可能落在不同路径（历史命名），路径变化时清掉旧文件避免残留
        old_path = existing.get("file_path")
        if old_path and Path(old_path) != file_path:
            try:
                Path(old_path).unlink(missing_ok=True)
            except Exception:
                pass
        result = db.overwrite_assignment_file(
            file_id,
            file_path=str(file_path),
            file_size=len(content),
            assignment_name=assignment_name or existing.get("assignment_name")
            or file.filename.replace(".zip", ""),
        )
        return APIResponse.ok(result, msg="同名文件已覆盖")

    assignment_id = f"assn_{uuid.uuid4().hex[:8]}"
    result = db.create_assignment_file(
        file_id=file_id,
        file_name=file.filename,
        file_path=str(file_path),
        file_size=len(content),
        folder_id=folder_key,
        assignment_id=assignment_id,
        assignment_name=assignment_name or file.filename.replace(".zip", ""),
        term_id=term_id,
    )

    return APIResponse.ok(result, msg="文件上传成功")


@router.delete("/api/plagiarism/files/{file_id}", summary="删除作业文件")
def delete_assignment_file(file_id: str = PathParam(..., description="文件ID"),
                           session: Session = Depends(get_db),
                           term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    file = db.get_assignment_file(file_id)
    if not file or file.get("term_id") != term_id:
        return APIResponse.fail("文件不存在", code=4004)

    file_path = file.get("file_path")
    if file_path and Path(file_path).exists():
        try:
            Path(file_path).unlink()
        except Exception:
            pass

    db.delete_assignment_file(file_id)
    return APIResponse.ok(None, msg="删除成功")


# ============================= 查重任务 =============================
@router.get("/api/plagiarism/tasks", summary="获取查重任务列表")
def get_plagiarism_tasks(
    status: str = Query(None, description="状态筛选"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1),
    term_id: str = Depends(get_term_id),
):
    tasks = db.list_plagiarism_tasks(status, page, page_size, term_id)
    return APIResponse.ok(tasks)


@router.get("/api/plagiarism/tasks/{task_id}", summary="获取查重任务详情")
def get_plagiarism_task(task_id: str = PathParam(..., description="任务ID"),
                        term_id: str = Depends(get_term_id)):
    task = _task_in_term(task_id, term_id)
    if task:
        return APIResponse.ok(task)
    return APIResponse.fail("任务不存在", code=4004)


@router.post("/api/plagiarism/tasks", summary="创建查重任务（上传压缩包）")
def create_plagiarism_task(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="学生作业压缩包（.zip）"),
    assignment_id: str = Body("", embed=True, description="作业/关卡ID"),
    assignment_name: str = Body("", embed=True, description="作业名称"),
    threshold: float = Body(0.7, embed=True, description="综合重复率阈值（仅展示/风险分级）"),
    code_threshold: float = Body(settings.PLAGIARISM_CODE_THRESHOLD, embed=True, description="代码维度判定阈值"),
    report_threshold: float = Body(settings.PLAGIARISM_REPORT_THRESHOLD, embed=True, description="报告维度判定阈值"),
    code_weight: float = Body(0.4, embed=True, description="综合分-代码权重"),
    report_weight: float = Body(0.6, embed=True, description="综合分-报告权重"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    if not file.filename or not file.filename.endswith(".zip"):
        return APIResponse.fail("仅支持 .zip 格式的压缩包", code=4001)

    settings.ensure_dirs()
    task_id = f"task_{uuid.uuid4().hex[:8]}"
    file_path = settings.UPLOAD_DIR / f"{task_id}_{file.filename}"

    try:
        content = file.file.read()
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as exc:
        return APIResponse.fail(f"文件保存失败：{exc}", code=5000)

    if not assignment_id:
        assignment_id = f"assn_{uuid.uuid4().hex[:8]}"

    db.create_plagiarism_task(
        task_id=task_id,
        assignment_id=assignment_id,
        file_path=str(file_path),
        threshold=threshold,
        code_threshold=code_threshold,
        report_threshold=report_threshold,
        code_weight=code_weight,
        report_weight=report_weight,
        term_id=term_id,
    )

    background_tasks.add_task(
        process_plagiarism_task,
        task_id=task_id,
        file_path=str(file_path),
        assignment_id=assignment_id,
        code_threshold=code_threshold,
        report_threshold=report_threshold,
        code_weight=code_weight,
        report_weight=report_weight
    )

    return APIResponse.ok({"task_id": task_id}, msg="任务创建成功，正在处理中")


@router.post("/api/plagiarism/tasks/from-files", summary="创建查重任务（从已上传文件范围）")
def create_plagiarism_task_from_files(
    background_tasks: BackgroundTasks,
    file_ids: List[str] = Body(default=[], embed=True, description="选定的作业文件ID列表"),
    folder_id: str = Body("", embed=True, description="文件夹ID（按文件夹整体查重）"),
    assignment_name: str = Body("", embed=True, description="任务名称"),
    threshold: float = Body(0.7, embed=True, description="综合重复率阈值（仅展示/风险分级）"),
    code_threshold: float = Body(settings.PLAGIARISM_CODE_THRESHOLD, embed=True, description="代码维度判定阈值"),
    report_threshold: float = Body(settings.PLAGIARISM_REPORT_THRESHOLD, embed=True, description="报告维度判定阈值"),
    code_weight: float = Body(0.4, embed=True, description="综合分-代码权重"),
    report_weight: float = Body(0.6, embed=True, description="综合分-报告权重"),
    template_id: str = Body("", embed=True, description="报告模板ID（可选，用于剔除模板公共文字）"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    """从文件管理中选定的文件范围创建查重任务，对范围内作业进行两两查重。

    ``file_ids`` 优先；否则按 ``folder_id`` 取该文件夹**整棵子树**下的全部文件
    （「按文件夹整体」语义，子文件夹内的作业同样参与）。每份文件视为一名学生的
    一份作业，彼此比对。``template_id`` 可选，指定后报告将先剔除模板文字。
    """
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    if file_ids:
        files = db.get_assignment_files_by_ids(file_ids)
    elif folder_id:
        files = db.list_assignment_files_by_folder(folder_id, term_id, recursive=True)
    else:
        return APIResponse.fail("请至少选择一个文件或一个文件夹", code=4001)

    # 仅保留物理存在且属于本学期的文件
    valid_files = [f for f in files
                   if f.get("file_path") and Path(f["file_path"]).exists()
                   and (f.get("term_id") or term_id) == term_id]
    if len(valid_files) < 2:
        return APIResponse.fail("至少需要 2 份有效作业才能进行彼此查重", code=4001)

    # 解析可选模板
    template_path = None
    if template_id:
        tpl = db.get_template(template_id)
        if tpl and tpl.get("file_path") and Path(tpl["file_path"]).exists():
            template_path = tpl["file_path"]

    settings.ensure_dirs()
    task_id = f"task_{uuid.uuid4().hex[:8]}"
    assignment_id = f"assn_{uuid.uuid4().hex[:8]}"
    source_type = "folder" if (folder_id and not file_ids) else "files"

    db.create_plagiarism_task(
        task_id=task_id,
        assignment_id=assignment_id,
        file_path=None,
        threshold=threshold,
        code_threshold=code_threshold,
        report_threshold=report_threshold,
        code_weight=code_weight,
        report_weight=report_weight,
        assignment_name=assignment_name or "多文件查重",
        source_type=source_type,
        source_file_ids=json.dumps([f["file_id"] for f in valid_files]),
        template_id=template_id or "",
        term_id=term_id,
    )

    sources = [
        (f["file_id"], f.get("assignment_name") or f["file_name"], f["file_path"])
        for f in valid_files
    ]

    background_tasks.add_task(
        process_plagiarism_task_from_files,
        task_id=task_id,
        sources=sources,
        code_threshold=code_threshold,
        report_threshold=report_threshold,
        code_weight=code_weight,
        report_weight=report_weight,
        template_path=template_path,
    )

    return APIResponse.ok(
        {"task_id": task_id, "file_count": len(valid_files)},
        msg="任务创建成功，正在处理中",
    )


@router.delete("/api/plagiarism/tasks/{task_id}", summary="删除查重任务")
def delete_plagiarism_task(task_id: str = PathParam(..., description="任务ID"),
                           session: Session = Depends(get_db),
                           term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    task = db.get_plagiarism_task(task_id)
    if not task or task.get("term_id") != term_id:
        return APIResponse.fail("任务不存在", code=4004)

    if task.get("status") == "processing":
        return APIResponse.fail("任务正在处理中，无法删除", code=4002)

    file_path = task.get("file_path")
    if file_path and Path(file_path).exists():
        try:
            Path(file_path).unlink()
        except Exception:
            pass

    db.delete_plagiarism_task(task_id)
    return APIResponse.ok(None, msg="删除成功")


# ============================= 查重记录 =============================
@router.get("/api/plagiarism/records", summary="获取查重记录列表")
def get_plagiarism_records(
    task_id: str = Query(None, description="任务ID筛选"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1),
    term_id: str = Depends(get_term_id),
):
    if task_id:
        if not _task_in_term(task_id, term_id):
            return APIResponse.fail("任务不存在", code=4004)
        records = db.get_plagiarism_records(task_id)
        total = len(records)
    else:
        result = db.list_all_records(page, page_size, term_id)
        records = result["items"]
        total = result["total"]

    for record in records:
        review_result = record.get("review_result")
        reviewed = record.get("reviewed")
        if reviewed and review_result == "confirmed":
            record["status"] = "confirmed"
        elif reviewed and review_result == "rejected":
            record["status"] = "dismissed"
        else:
            record["status"] = "pending"
        record["student_a_id"] = record.get("student1_id")
        record["student_a_name"] = record.get("student1_name")
        record["student_b_id"] = record.get("student2_id")
        record["student_b_name"] = record.get("student2_name")
        record["updated_at"] = record.get("created_at")

    return APIResponse.ok({
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": records
    })


@router.get("/api/plagiarism/records/{record_id}", summary="获取单条查重记录")
def get_single_plagiarism_record(record_id: int = PathParam(..., description="记录ID"),
                                  term_id: str = Depends(get_term_id)):
    record = _record_in_term(record_id, term_id)
    if not record:
        return APIResponse.fail("记录不存在", code=4004)

    reviewed = record.get("reviewed")
    review_result = record.get("review_result")
    if reviewed and review_result == "confirmed":
        record["status"] = "confirmed"
    elif reviewed and review_result == "rejected":
        record["status"] = "dismissed"
    else:
        record["status"] = "pending"
    record["student_a_id"] = record.get("student1_id")
    record["student_a_name"] = record.get("student1_name")
    record["student_b_id"] = record.get("student2_id")
    record["student_b_name"] = record.get("student2_name")
    record["updated_at"] = record.get("created_at")
    return APIResponse.ok(record)


@router.get("/api/plagiarism/tasks/{task_id}/report", summary="获取查重报告")
def get_plagiarism_report(task_id: str = PathParam(..., description="任务ID"),
                           term_id: str = Depends(get_term_id)):
    if not _task_in_term(task_id, term_id):
        return APIResponse.fail("报告不存在", code=4004)
    report = db.get_plagiarism_report(task_id)
    if report:
        for record in report.get("pairs", []):
            review_result = record.get("review_result")
            reviewed = record.get("reviewed")
            if reviewed and review_result == "confirmed":
                record["status"] = "confirmed"
            elif reviewed and review_result == "rejected":
                record["status"] = "dismissed"
            else:
                record["status"] = "pending"
        return APIResponse.ok(report)
    return APIResponse.fail("报告不存在", code=4004)


# ============================= 查重记录操作 =============================
@router.put("/api/plagiarism/records/{record_id}/flag", summary="标记/取消标记查重记录")
def flag_plagiarism_record(
    record_id: int = PathParam(..., description="记录ID"),
    flagged: int = Body(..., embed=True, description="是否标记：1/0"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    if not _record_in_term(record_id, term_id):
        return APIResponse.fail("记录不存在", code=4004)
    db.update_plagiarism_record(record_id, flagged=flagged)
    return APIResponse.ok(None, msg="标记成功")


@router.put("/api/plagiarism/records/{record_id}/review", summary="审核查重记录")
def review_plagiarism_record(
    record_id: int = PathParam(..., description="记录ID"),
    status: str = Body(..., embed=True, description="审核结果：confirmed / dismissed"),
    review_note: str = Body("", embed=True, description="审核备注"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    if not _record_in_term(record_id, term_id):
        return APIResponse.fail("记录不存在", code=4004)
    if status not in ("confirmed", "dismissed"):
        return APIResponse.fail("无效的审核结果", code=4001)

    review_result = "confirmed" if status == "confirmed" else "rejected"

    db.update_plagiarism_record(
        record_id,
        reviewed=1,
        review_result=review_result,
        review_note=review_note
    )
    return APIResponse.ok(None, msg="审核成功")


# ============================= 查重配置 =============================
@router.get("/api/plagiarism/config", summary="获取查重配置")
def get_plagiarism_config():
    config_list = db.get_all_plagiarism_config()
    config = {}
    for item in config_list:
        try:
            config[item["key"]] = float(item["value"])
        except ValueError:
            config[item["key"]] = item["value"]
    return APIResponse.ok(config)


@router.get("/api/plagiarism/config/{key}", summary="获取单个查重配置")
def get_single_plagiarism_config(key: str = PathParam(..., description="配置键")):
    value = db.get_plagiarism_config(key)
    if value is not None:
        try:
            value = float(value)
        except ValueError:
            pass
        return APIResponse.ok({"key": key, "value": value})
    return APIResponse.fail("配置不存在", code=4004)


@router.put("/api/plagiarism/config/{key}", summary="更新查重配置")
def update_plagiarism_config(
    key: str = PathParam(..., description="配置键"),
    value: float = Body(..., embed=True, description="配置值"),
    description: str = Body("", embed=True, description="配置描述")
):
    db.set_plagiarism_config(key, str(value), description)
    return APIResponse.ok(None, msg="配置更新成功")


# ============================= 文件夹管理 =============================
@router.get("/api/plagiarism/folders", summary="获取文件夹列表")
def get_folders(
    parent_id: str = Query(None, description="父文件夹ID"),
    assignment_id: str = Query("default", description="作业ID"),
    all_levels: bool = Query(True, description="是否返回所有层级"),
    term_id: str = Depends(get_term_id),
):
    if all_levels:
        folders = db.list_all_folders(assignment_id, term_id)
    else:
        folders = db.list_folders(parent_id, assignment_id, term_id)
    return APIResponse.ok(folders)


@router.post("/api/plagiarism/folders", summary="创建文件夹")
def create_folder(
    folder_name: str = Body(..., embed=True, description="文件夹名称"),
    parent_id: str = Body("", embed=True, description="父文件夹ID"),
    assignment_id: str = Body("default", embed=True, description="作业ID"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    if parent_id:
        parent = db.get_folder(parent_id)
        if not parent or parent.get("term_id") != term_id:
            return APIResponse.fail("父文件夹不存在", code=4004)
    folder_id = f"folder_{uuid.uuid4().hex[:8]}"
    result = db.create_folder(
        folder_id=folder_id,
        folder_name=folder_name,
        parent_id=parent_id if parent_id else None,
        assignment_id=assignment_id,
        term_id=term_id,
    )
    if result is None:
        return APIResponse.fail("同层级下已存在同名文件夹", code=4009)
    return APIResponse.ok(result, msg="文件夹创建成功")


@router.put("/api/plagiarism/folders/{folder_id}", summary="更新文件夹")
def update_folder(
    folder_id: str = PathParam(..., description="文件夹ID"),
    folder_name: str = Body(..., embed=True, description="文件夹名称"),
    session: Session = Depends(get_db),
    term_id: str = Depends(get_term_id),
):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    folder = db.get_folder(folder_id)
    if not folder or folder.get("term_id") != term_id:
        return APIResponse.fail("文件夹不存在", code=4004)

    result = db.update_folder(folder_id, folder_name=folder_name)
    if result is None:
        return APIResponse.fail("同层级下已存在同名文件夹", code=4009)
    return APIResponse.ok(result, msg="文件夹更新成功")


@router.delete("/api/plagiarism/folders/{folder_id}", summary="删除文件夹")
def delete_folder(folder_id: str = PathParam(..., description="文件夹ID"),
                  session: Session = Depends(get_db),
                  term_id: str = Depends(get_term_id)):
    blocked = term_write_guard(session, term_id)
    if blocked:
        return blocked
    folder = db.get_folder(folder_id)
    if not folder or folder.get("term_id") != term_id:
        return APIResponse.fail("文件夹不存在", code=4004)

    db.delete_folder(folder_id)
    return APIResponse.ok(None, msg="文件夹删除成功")


@router.get("/api/plagiarism/files-by-folder", summary="按文件夹获取文件列表")
def get_files_by_folder(folder_id: str = Query(None, description="文件夹ID"),
                        recursive: bool = Query(False, description="是否递归包含子文件夹内的文件"),
                        term_id: str = Depends(get_term_id)):
    files = db.list_assignment_files_by_folder(folder_id, term_id, recursive=recursive)
    return APIResponse.ok({"items": files})


# ============================= 报告查重模板 =============================
@router.get("/api/plagiarism/templates", summary="获取报告模板列表")
def get_plagiarism_templates():
    return APIResponse.ok({"items": db.list_templates()})


@router.post("/api/plagiarism/templates", summary="上传报告模板")
def upload_plagiarism_template(
    file: UploadFile = File(..., description="报告模板（.docx/.doc）"),
    template_name: str = Body("", embed=True, description="模板名称")
):
    if not file.filename or not file.filename.lower().endswith((".docx", ".doc")):
        return APIResponse.fail("仅支持 .docx/.doc 格式的报告模板", code=4001)

    settings.ensure_dirs()
    template_id = f"tpl_{uuid.uuid4().hex[:8]}"
    file_path = settings.UPLOAD_DIR / f"{template_id}_{file.filename}"

    try:
        content = file.file.read()
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as exc:
        return APIResponse.fail(f"模板保存失败：{exc}", code=5000)

    result = db.create_template(
        template_id=template_id,
        template_name=template_name or file.filename.rsplit(".", 1)[0],
        file_path=str(file_path),
    )
    return APIResponse.ok(result, msg="模板上传成功")


@router.delete("/api/plagiarism/templates/{template_id}", summary="删除报告模板")
def delete_plagiarism_template(template_id: str = PathParam(..., description="模板ID")):
    tpl = db.get_template(template_id)
    if not tpl:
        return APIResponse.fail("模板不存在", code=4004)

    file_path = tpl.get("file_path")
    if file_path and Path(file_path).exists():
        try:
            Path(file_path).unlink()
        except Exception:
            pass

    db.delete_template(template_id)
    return APIResponse.ok(None, msg="删除成功")
