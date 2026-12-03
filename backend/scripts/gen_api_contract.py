"""从后端 OpenAPI 生成前后端接口契约 ``docs/api-contract.md``。

**契约的唯一来源是代码**：本脚本读取 FastAPI 生成的 OpenAPI，按业务域重新排版，
并补上 OpenAPI 表达不了的三件事——统一响应信封与错误码、认证/权限边界、
以及若干约定（分页结构、SSE 事件序列、废弃接口）。

改动路由后重新执行即可；手工编辑生成的文档会丢失。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.main import app

OUT_PATH = Path(__file__).resolve().parents[2] / "docs" / "api-contract.md"

# 业务域顺序与中文标题：顺序即文档顺序，未列出的域排在最后
DOMAINS: list[tuple[str, str]] = [
    ("system", "系统与健康检查"),
    ("user", "认证与账号"),
    ("term", "学期"),
    ("level", "关卡与挑战"),
    ("gamification", "徽章与排行榜"),
    ("qa", "课堂小助手 / 求助广场 / 知识库"),
    ("dashboard", "学情看板"),
    ("grading", "代码题批阅"),
    ("plagiarism", "查重"),
    ("teacher", "学生管理"),
    ("material", "课程资料（本地资料树）"),
    ("file", "课程资料（云盘）"),
    ("course", "课程配置与教师团队"),
    ("patrol", "每日巡检"),
]

METHOD_ORDER = ["get", "post", "put", "patch", "delete"]

# 已知实现约定：OpenAPI 表达不了，手工维护（改代码时同步改这里）
NOTES: dict[str, str] = {
    "/api/course/cross-class-stats": "已废弃（跨班级统计模块已移除），保留仅为兼容旧前端",
    "/api/qa/ask/stream": "SSE 流式：事件序列 `sources → token(多次) → done`",
    "/api/knowledge/ingest": "支持同步入库与后台异步入库（`async` 参数）",
    "/api/levels/submit": "一关一题；选择/判断题系统自动评分，代码题由批阅智能体初评、教师复核",
}


# ----------------------------- 类型与字段 -----------------------------


def _schemas() -> dict[str, Any]:
    return app.openapi().get("components", {}).get("schemas", {})


def _type_name(node: Any) -> str:
    """把 JSON Schema 片段压成一行可读类型。"""
    if not isinstance(node, dict):
        return "any"
    if "$ref" in node:
        return node["$ref"].rsplit("/", 1)[-1]
    if "anyOf" in node:
        parts = [p for p in node["anyOf"] if p.get("type") != "null"]
        optional = any(p.get("type") == "null" for p in node["anyOf"])
        base = " | ".join(dict.fromkeys(_type_name(p) for p in parts)) or "any"
        return f"{base}?" if optional else base
    if "enum" in node:
        return " \\| ".join(f"`{v}`" for v in node["enum"])
    kind = node.get("type")
    if kind == "array":
        return f"{_type_name(node.get('items', {}))}[]"
    if kind == "object" and "properties" in node:
        return "object"
    return kind or "object"


def _field_rows(node: Any, required: set[str]) -> list[str]:
    """渲染一个对象 schema 的字段表行。"""
    props = (node or {}).get("properties") or {}
    rows: list[str] = []
    for name, spec in props.items():
        if not isinstance(spec, dict):
            spec = {}
        desc = (spec.get("description") or "").replace("|", "\\|").replace("\n", " ").strip()
        if spec.get("default") not in (None, "", [], {}):
            desc = f"{desc}（默认 `{spec['default']}`）" if desc else f"默认 `{spec['default']}`"
        rows.append(
            f"| `{name}` | {_type_name(spec)} | {'是' if name in required else '否'} | {desc} |"
        )
    return rows


def _param_rows(op: dict[str, Any]) -> list[str]:
    rows: list[str] = []
    for p in op.get("parameters") or []:
        if p.get("in") == "header":
            continue  # Authorization / X-Term-Id 在通用约定里统一说明
        spec = p.get("schema", {})
        desc = (p.get("description") or spec.get("description") or "").split("\n")[0]
        rows.append(
            f"| `{p['name']}` | {p['in']} | {_type_name(spec)} "
            f"| {'是' if p.get('required') else '否'} | {desc} |"
        )
    return rows


def _request_block(op: dict[str, Any], schemas: dict[str, Any]) -> list[str]:
    body = op.get("requestBody") or {}
    content = body.get("content") or {}
    if not content:
        return []
    if "multipart/form-data" in content:
        schema = content["multipart/form-data"].get("schema") or {}
        name = schema.get("$ref", "").rsplit("/", 1)[-1]
        target = schemas.get(name, schema)
        fields = _field_rows(target, set(target.get("required") or []))
        title = "**上传（multipart/form-data）**"
        if not fields:
            return ["", title, "", "_无表单字段_"]
        return ["", title, "", "| 字段 | 类型 | 必填 | 说明 |", "| --- | --- | --- | --- |", *fields]
    schema = (content.get("application/json") or {}).get("schema") or {}
    name = schema.get("$ref", "").rsplit("/", 1)[-1]
    target = schemas.get(name, schema)
    fields = _field_rows(target, set(target.get("required") or []))
    title = f"**请求体 `{name}`**" if name else "**请求体**"
    if not fields:
        return ["", title, "", "_无字段_" if not name else ""]
    return ["", title, "", "| 字段 | 类型 | 必填 | 说明 |", "| --- | --- | --- | --- |", *fields]


# ----------------------------- 渲染 -----------------------------


def _group_paths(paths: dict[str, Any]) -> dict[str, list[tuple[str, str, dict[str, Any]]]]:
    grouped: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for path, ops in paths.items():
        for method, op in ops.items():
            if method not in METHOD_ORDER:
                continue
            tag = (op.get("tags") or ["system"])[0]
            grouped.setdefault(tag, []).append((path, method, op))
    for items in grouped.values():
        items.sort(key=lambda x: (x[0], METHOD_ORDER.index(x[1])))
    return grouped


def _section(index: int, tag: str, title: str,
             items: list[tuple[str, str, dict[str, Any]]], schemas: dict[str, Any]) -> list[str]:
    lines = [f"### {index}. {title}（{len(items)} 个）", "",
             "| 方法 | 路径 | 说明 |", "| --- | --- | --- |"]
    for path, method, op in items:
        note = NOTES.get(path, "")
        summary = (op.get("summary") or "").replace("|", "\\|")
        lines.append(f"| `{method.upper()}` | `{path}` | {summary}{'；' + note if note else ''} |")
    lines.append("")

    detail: list[str] = []
    for path, method, op in items:
        param_rows = _param_rows(op)
        body_rows = _request_block(op, schemas)
        if not param_rows and not body_rows:
            continue
        detail.append(f"#### `{method.upper()} {path}`")
        if op.get("description"):
            detail.append("")
            detail.append(op["description"].strip())
        if param_rows:
            detail += ["", "| 参数 | 位置 | 类型 | 必填 | 说明 |",
                       "| --- | --- | --- | --- | --- |", *param_rows]
        detail += body_rows
        detail.append("")
    if detail:
        lines += ["<details>", "<summary>参数与请求体明细</summary>", "", *detail, "</details>", ""]
    return lines


def build() -> str:
    spec = app.openapi()
    schemas = _schemas()
    paths = spec.get("paths", {})
    grouped = _group_paths(paths)
    # 路径数与操作数不是一回事：一条路径挂 GET+POST 记两个操作。两个都写，免得读者对不上
    operations = sum(len(items) for items in grouped.values())

    lines: list[str] = [
        "# 元·智体 API 契约",
        "",
        f"> 本文件由 `python -m scripts.gen_api_contract` 从后端 OpenAPI **自动生成**"
        f"（{datetime.now():%Y-%m-%d}）；覆盖 **{len(paths)} 条路径 / {operations} 个操作**，"
        f"按 {len(grouped)} 个业务域分组。**请勿手工编辑**，改了路由就重新生成。",
        "",
        "契约的唯一来源是代码：路径、参数、请求体字段与 [backend/app/api/routes/](backend/app/api/routes/) "
        "一致；响应统一为 `APIResponse` 信封，`data` 的具体结构以实现里的 `to_dict()` / "
        "[app/models/schemas.py](app/models/schemas.py) 为准。",
        "",
        "---",
        "",
        "## 一、通用约定",
        "",
        "### 1.1 统一响应信封与错误码",
        "",
        "所有接口（含异常）HTTP 状态码恒为 **200**，业务结果由 `code` 表达：",
        "",
        "```ts",
        "interface ApiResponse<T = unknown> {",
        "  code: number      // 0 = 成功；非 0 见下表",
        "  msg: string       // 状态/错误描述，成功时为 'success'",
        "  data: T | null    // 业务数据",
        "}",
        "```",
        "",
        "| code | 含义 |",
        "| --- | --- |",
        "| 0 | 成功 |",
        "| 4000 | 参数缺失 / 格式错误 |",
        "| 4001 | 业务校验失败（登录失败、无效角色、越权） |",
        "| 4002 | 文档解析失败 |",
        "| 4003 | 归档学期只读（写操作被拦截） |",
        "| 4004 | 资源不存在 |",
        "| 4009 | 资源重复（如学号已存在） |",
        "| 4010 | 未登录 / token 失效 |",
        "| 5000 | 服务器内部错误 |",
        "| 5001 | 文件保存失败 |",
        "| 5002 | LLM / Embedding 服务异常 |",
        "",
        "### 1.2 认证",
        "",
        "```",
        "Authorization: Bearer <JWT>",
        "```",
        "",
        "- JWT 由 `POST /api/user/login` 签发，HS256，有效期 7 天，载荷含 `sub`(userId) / `role` / `exp`",
        "- 由中间件统一校验：`GET /`、`GET /api/health`、`POST /api/user/login` 之外的所有 "
        "`/api/*` 接口均需登录",
        "- 认证失败返回 `code=4010`；前端拦截器遇到 HTTP 401 或 `4010` 均清当前标签页账号并回登录页",
        "",
        "### 1.3 学期维度",
        "",
        "```",
        "X-Term-Id: 2025-2026-2",
        "```",
        "",
        "- 业务数据按「学年 + 学期」隔离，前端请求拦截器统一注入该头",
        "- 缺省或非法时后端回落到系统当前学期",
        "- 写操作须通过 `term_write_guard`，非当前学期返回 `code=4003`（归档学期只读）",
        "- 学生只能访问自己有 active 选课记录的学期，否则 `code=4001`",
        "",
        "### 1.4 分页",
        "",
        "列表接口统一返回 `PageResult<T>`，请求侧参数为 `page`（从 1 开始）/`pageSize`：",
        "",
        "```ts",
        "interface PageResult<T> { list: T[]; total: number; page: number; pageSize: number }",
        "```",
        "",
        "### 1.5 权限边界",
        "",
        "权限继承 `student ⊂ teacher ⊂ leader`，由中间件与路由共同保证（越权返回 `code=4001`）：",
        "",
        "| 范围 | 要求 |",
        "| --- | --- |",
        "| `/api/teacher/`、`/api/grading/`、`/api/dashboard/`、`/api/plagiarism/` | 教师、组长；学生被中间件拦截 |",
        "| `/api/course/level-configs`、`/api/course/team` | 仅组长（含读取） |",
        "| `/api/course/materials`、`/api/course/files`、`/api/knowledge/` 的**写**操作 | 仅组长 |",
        "| `/api/patrol/*` | 路由内校验教师 / 组长；通知类接口仅本人 |",
        "| `/api/plaza/*` | 登录用户（学生互助） |",
        "| 其余业务接口 | 登录用户 |",
        "",
        "---",
        "",
        "## 二、接口明细",
        "",
    ]

    order = [t for t, _ in DOMAINS]
    titles = dict(DOMAINS)
    extra = [t for t in grouped if t not in titles]
    for idx, tag in enumerate(order + extra, start=1):
        items = grouped.get(tag)
        if not items:
            continue
        lines += _section(idx, tag, titles.get(tag, tag), items, schemas)

    lines += [
        "---",
        "",
        "## 三、已知约定与历史包袱",
        "",
        "- **两套课程资料体系并存**：本地资料树（`/api/course/materials/*`，`material_*` 表）与"
        "云盘（`/api/course/files/*`，`CourseFile` 表），后续需收敛为一套",
        "- **上传白名单**唯一来源是 `settings.SUPPORTED_EXTENSIONS`；入库按内容嗅探真实格式，"
        "不看扩展名",
        "- **响应数据未逐条列出**：`data` 的结构由实现决定（`to_dict()`），"
        "本文件只保证路径、参数与请求体字段与代码同步，避免同一份信息两处维护后漂移",
        "",
        "重新生成：",
        "",
        "```bash",
        "cd backend && python -m scripts.gen_api_contract",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    text = build()
    OUT_PATH.write_text(text, encoding="utf-8")
    print(f"已生成 {OUT_PATH}（{len(text.splitlines())} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
