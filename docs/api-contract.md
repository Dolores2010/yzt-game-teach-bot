# 元·智体 API 契约

> 本文件由 `python -m scripts.gen_api_contract` 从后端 OpenAPI **自动生成**（2026-11-26）；覆盖 **96 条路径 / 116 个操作**，按 14 个业务域分组。**请勿手工编辑**，改了路由就重新生成。

契约的唯一来源是代码：路径、参数、请求体字段与 [backend/app/api/routes/](backend/app/api/routes/) 一致；响应统一为 `APIResponse` 信封，`data` 的具体结构以实现里的 `to_dict()` / [app/models/schemas.py](app/models/schemas.py) 为准。

---

## 一、通用约定

### 1.1 统一响应信封与错误码

所有接口（含异常）HTTP 状态码恒为 **200**，业务结果由 `code` 表达：

```ts
interface ApiResponse<T = unknown> {
  code: number      // 0 = 成功；非 0 见下表
  msg: string       // 状态/错误描述，成功时为 'success'
  data: T | null    // 业务数据
}
```

| code | 含义 |
| --- | --- |
| 0 | 成功 |
| 4000 | 参数缺失 / 格式错误 |
| 4001 | 业务校验失败（登录失败、无效角色、越权） |
| 4002 | 文档解析失败 |
| 4003 | 归档学期只读（写操作被拦截） |
| 4004 | 资源不存在 |
| 4009 | 资源重复（如学号已存在） |
| 4010 | 未登录 / token 失效 |
| 5000 | 服务器内部错误 |
| 5001 | 文件保存失败 |
| 5002 | LLM / Embedding 服务异常 |

### 1.2 认证

```
Authorization: Bearer <JWT>
```

- JWT 由 `POST /api/user/login` 签发，HS256，有效期 7 天，载荷含 `sub`(userId) / `role` / `exp`
- 由中间件统一校验：`GET /`、`GET /api/health`、`POST /api/user/login` 之外的所有 `/api/*` 接口均需登录
- 认证失败返回 `code=4010`；前端拦截器遇到 HTTP 401 或 `4010` 均清当前标签页账号并回登录页

### 1.3 学期维度

```
X-Term-Id: 2025-2026-2
```

- 业务数据按「学年 + 学期」隔离，前端请求拦截器统一注入该头
- 缺省或非法时后端回落到系统当前学期
- 写操作须通过 `term_write_guard`，非当前学期返回 `code=4003`（归档学期只读）
- 学生只能访问自己有 active 选课记录的学期，否则 `code=4001`

### 1.4 分页

列表接口统一返回 `PageResult<T>`，请求侧参数为 `page`（从 1 开始）/`pageSize`：

```ts
interface PageResult<T> { list: T[]; total: number; page: number; pageSize: number }
```

### 1.5 权限边界

权限继承 `student ⊂ teacher ⊂ leader`，由中间件与路由共同保证（越权返回 `code=4001`）：

| 范围 | 要求 |
| --- | --- |
| `/api/teacher/`、`/api/grading/`、`/api/dashboard/`、`/api/plagiarism/` | 教师、组长；学生被中间件拦截 |
| `/api/course/level-configs`、`/api/course/team` | 仅组长（含读取） |
| `/api/course/materials`、`/api/course/files`、`/api/knowledge/` 的**写**操作 | 仅组长 |
| `/api/patrol/*` | 路由内校验教师 / 组长；通知类接口仅本人 |
| `/api/plaza/*` | 登录用户（学生互助） |
| 其余业务接口 | 登录用户 |

---

## 二、接口明细

### 1. 系统与健康检查（2 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 服务信息 |
| `GET` | `/api/health` | 健康检查 |

### 2. 认证与账号（3 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/user/info` | 获取当前用户信息 |
| `POST` | `/api/user/login` | 登录 |
| `POST` | `/api/user/logout` | 登出 |

<details>
<summary>参数与请求体明细</summary>

#### `POST /api/user/login`

**请求体 `Body_login_api_user_login_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `username` | string | 是 |  |
| `password` | string | 是 |  |

</details>

### 3. 学期（5 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/terms` | 获取学期列表 |
| `POST` | `/api/terms` | 新建学期（组长） |
| `GET` | `/api/terms/current` | 获取当前学期 |
| `POST` | `/api/terms/current` | 切换当前学期（教师 / 组长） |
| `GET` | `/api/terms/{term_id}/summary` | 获取某学期的数据概况 |

<details>
<summary>参数与请求体明细</summary>

#### `POST /api/terms`

新建学期，默认归档态，需显式切换后才可写入数据。

**请求体 `CreateTermPayload`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `academicYear` | string | 是 |  |
| `semester` | integer | 否 | 默认 `2` |
| `name` | string | 否 |  |

#### `POST /api/terms/current`

切换全局当前学期：原学期自动归档为只读，新学期置为进行中。

**请求体 `SwitchTermPayload`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `termId` | string | 是 |  |

#### `GET /api/terms/{term_id}/summary`

统计某学期各业务域的数据量。

用于「从旧学年继承」对话框的来源学期预览，以及归档学期的只读提示。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `term_id` | path | string | 是 |  |

</details>

### 4. 关卡与挑战（8 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/challenges` | 获取挑战列表 |
| `POST` | `/api/challenges/submit` | 提交挑战 |
| `GET` | `/api/challenges/{id}` | 获取挑战详情 |
| `GET` | `/api/levels` | 获取关卡列表 |
| `GET` | `/api/levels/sections` | 获取小节及其隐藏位置解锁状态 |
| `POST` | `/api/levels/submit` | 提交通关；一关一题；选择/判断题系统自动评分，代码题由批阅智能体初评、教师复核 |
| `GET` | `/api/levels/{id}` | 获取关卡详情 |
| `GET` | `/api/levels/{id}/progress` | 获取关卡进度 |

<details>
<summary>参数与请求体明细</summary>

#### `POST /api/challenges/submit`

**请求体 `Body_submit_challenge_api_challenges_submit_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `levelId` | string | 是 |  |
| `type` | string | 是 |  |
| `answer` | string | 否 |  |
| `code` | string | 否 |  |

#### `GET /api/challenges/{id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | path | string | 是 | 挑战ID |

#### `POST /api/levels/submit`

**请求体 `Body_submit_level_api_levels_submit_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `levelId` | string | 是 |  |
| `type` | string | 是 |  |
| `answer` | string | 否 |  |
| `code` | string | 否 |  |

#### `GET /api/levels/{id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | path | string | 是 | 关卡ID |

#### `GET /api/levels/{id}/progress`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | path | string | 是 | 关卡ID |

</details>

### 5. 徽章与排行榜（5 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/gamification/badges` | 获取徽章列表 |
| `GET` | `/api/gamification/rankings` | 获取排行榜（基础/挑战双榜，实时聚合） |
| `GET` | `/api/gamification/students/{student_id}/badges` | 获取学生徽章 |
| `POST` | `/api/gamification/students/{student_id}/badges/{badge_id}` | 授予学生徽章 |
| `DELETE` | `/api/gamification/students/{student_id}/badges/{badge_id}` | 撤销学生徽章 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/gamification/rankings`

按用户聚合 level_progress，返回本学期的基础/挑战双榜（按累计得分降序）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `type` | query | string | 否 | 榜单类型: basic | challenge |

#### `GET /api/gamification/students/{student_id}/badges`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `student_id` | path | string | 是 |  |

#### `POST /api/gamification/students/{student_id}/badges/{badge_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `student_id` | path | string | 是 |  |
| `badge_id` | path | string | 是 |  |

#### `DELETE /api/gamification/students/{student_id}/badges/{badge_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `student_id` | path | string | 是 |  |
| `badge_id` | path | string | 是 |  |

</details>

### 6. 课堂小助手 / 求助广场 / 知识库（13 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/knowledge/documents` | 已入库文档列表 |
| `DELETE` | `/api/knowledge/documents/{doc}` | 删除已入库文档 |
| `POST` | `/api/knowledge/ingest` | 上传课程文件并向量化入库；支持同步入库与后台异步入库（`async` 参数） |
| `POST` | `/api/plaza/answers/{answer_id}/accept` | 采纳回答（回答者互助积分 +1） |
| `GET` | `/api/plaza/questions` | 获取问题列表（分页 + 状态筛选） |
| `POST` | `/api/plaza/questions` | 发布求助问题 |
| `GET` | `/api/plaza/questions/{question_id}` | 获取问题详情（含回答） |
| `POST` | `/api/plaza/questions/{question_id}/answers` | 回答某个问题 |
| `POST` | `/api/qa/ask` | RAG 智能问答（非流式） |
| `POST` | `/api/qa/ask/stream` | RAG 智能问答（SSE 流式）；SSE 流式：事件序列 `sources → token(多次) → done` |
| `GET` | `/api/qa/forwarded` | 获取流转给教师的问题列表 |
| `GET` | `/api/qa/history` | 获取当前学生提问历史 |
| `PUT` | `/api/qa/questions/{question_id}/resolve` | 教师解答流转问题 |

<details>
<summary>参数与请求体明细</summary>

#### `DELETE /api/knowledge/documents/{doc}`

按文档名删除其在向量库中的全部切片。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `doc` | path | string | 是 |  |

#### `POST /api/knowledge/ingest`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `background` | query | boolean | 否 | true=后台异步处理；false=同步处理并返回切片数 |

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 课程文件：PDF / DOCX / PPTX / XLSX / XLS / HTML / TXT |

#### `POST /api/plaza/answers/{answer_id}/accept`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `answer_id` | path | integer | 是 |  |

#### `GET /api/plaza/questions`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `status` | query | string? | 否 | 状态筛选：open / resolved |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `POST /api/plaza/questions`

**请求体 `PlazaQuestionCreate`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_id` | string | 否 | 提问者 ID（默认 `anonymous`） |
| `title` | string | 是 | 问题标题 |
| `content` | string | 否 | 问题详情 |

#### `GET /api/plaza/questions/{question_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `question_id` | path | integer | 是 |  |

#### `POST /api/plaza/questions/{question_id}/answers`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `question_id` | path | integer | 是 |  |

**请求体 `PlazaAnswerCreate`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_id` | string | 否 | 回答者 ID（默认 `anonymous`） |
| `content` | string | 是 | 回答内容 |

#### `POST /api/qa/ask`

仅检索本学期课程资料（含无学期归属的通用切片）作答。

**请求体 `AskRequest`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `question` | string | 是 | 学生提问 |
| `user_id` | string | 否 | 用户 ID（默认 `anonymous`） |

#### `POST /api/qa/ask/stream`

**请求体 `AskRequest`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `question` | string | 是 | 学生提问 |
| `user_id` | string | 否 | 用户 ID（默认 `anonymous`） |

#### `GET /api/qa/forwarded`

教师查看本学期流转问题（status=forwarded）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `GET /api/qa/history`

学生查看自己本学期的提问历史（含自动回答与流转记录）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `PUT /api/qa/questions/{question_id}/resolve`

教师解答流转问题，写 answer 并置 status=resolved。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `question_id` | path | integer | 是 |  |

**请求体 `Body_resolve_qa_question_api_qa_questions__question_id__resolve_put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `answer` | string | 是 |  |

</details>

### 7. 学情看板（4 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/dashboard/class-progress` | 获取班级进度 |
| `GET` | `/api/dashboard/overview` | 获取学情总览 |
| `GET` | `/api/dashboard/risk-students` | 获取风险学生列表 |
| `GET` | `/api/dashboard/submit-stats` | 获取提交统计 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/dashboard/class-progress`

各班级进度概览。classId 为空时返回全部班级。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `classId` | query | string | 否 | 班级ID |

#### `GET /api/dashboard/overview`

学情总览：聚合班级进度 + 风险学生 + 提交统计。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `classId` | query | string | 否 | 班级ID |

#### `GET /api/dashboard/risk-students`

风险学生预警（高/中风险）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `classId` | query | string | 否 | 班级ID |

#### `GET /api/dashboard/submit-stats`

各基础关卡提交率统计。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `classId` | query | string | 否 | 班级ID |

</details>

### 8. 代码题批阅（4 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/grading/submissions` | 获取代码题提交列表 |
| `GET` | `/api/grading/submissions/{submission_id}` | 获取提交详情 |
| `POST` | `/api/grading/submissions/{submission_id}/ai-review` | 重跑批阅智能体 |
| `POST` | `/api/grading/submissions/{submission_id}/grade` | 提交评分 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/grading/submissions/{submission_id}`

提交详情（含学生代码）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `submission_id` | path | string | 是 | 提交 id |

#### `POST /api/grading/submissions/{submission_id}/ai-review`

教师手动触发批阅智能体重跑（提交时已自动跑过一次）。

用于智能体当时不可用（``aiAction=failed``）、或组长补填评分要点后重评的场景。
同步路由由 FastAPI 放在线程池执行，批阅内部自持事务，不占用本请求的会话。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `submission_id` | path | string | 是 | 提交 id |

#### `POST /api/grading/submissions/{submission_id}/grade`

教师评分 + 评语，置 status=graded。

教师一经评分即覆盖 ``gradedBy=teacher``：无论此前是否由智能体自动定分，
最终分数的责任人都是教师。``ai*`` 字段保留不动，便于事后比对 AI 与人工的差异。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `submission_id` | path | string | 是 | 提交 id |

**请求体 `Body_grade_submission_api_grading_submissions__submission_id__grade_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `score` | integer | 是 |  |
| `comment` | string | 否 |  |

</details>

### 9. 查重（24 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/plagiarism/config` | 获取查重配置 |
| `GET` | `/api/plagiarism/config/{key}` | 获取单个查重配置 |
| `PUT` | `/api/plagiarism/config/{key}` | 更新查重配置 |
| `GET` | `/api/plagiarism/files` | 获取作业文件列表 |
| `POST` | `/api/plagiarism/files` | 上传作业文件 |
| `GET` | `/api/plagiarism/files-by-folder` | 按文件夹获取文件列表 |
| `DELETE` | `/api/plagiarism/files/{file_id}` | 删除作业文件 |
| `GET` | `/api/plagiarism/folders` | 获取文件夹列表 |
| `POST` | `/api/plagiarism/folders` | 创建文件夹 |
| `PUT` | `/api/plagiarism/folders/{folder_id}` | 更新文件夹 |
| `DELETE` | `/api/plagiarism/folders/{folder_id}` | 删除文件夹 |
| `GET` | `/api/plagiarism/records` | 获取查重记录列表 |
| `GET` | `/api/plagiarism/records/{record_id}` | 获取单条查重记录 |
| `PUT` | `/api/plagiarism/records/{record_id}/flag` | 标记/取消标记查重记录 |
| `PUT` | `/api/plagiarism/records/{record_id}/review` | 审核查重记录 |
| `GET` | `/api/plagiarism/tasks` | 获取查重任务列表 |
| `POST` | `/api/plagiarism/tasks` | 创建查重任务（上传压缩包） |
| `POST` | `/api/plagiarism/tasks/from-files` | 创建查重任务（从已上传文件范围） |
| `GET` | `/api/plagiarism/tasks/{task_id}` | 获取查重任务详情 |
| `DELETE` | `/api/plagiarism/tasks/{task_id}` | 删除查重任务 |
| `GET` | `/api/plagiarism/tasks/{task_id}/report` | 获取查重报告 |
| `GET` | `/api/plagiarism/templates` | 获取报告模板列表 |
| `POST` | `/api/plagiarism/templates` | 上传报告模板 |
| `DELETE` | `/api/plagiarism/templates/{template_id}` | 删除报告模板 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/plagiarism/config/{key}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `key` | path | string | 是 | 配置键 |

#### `PUT /api/plagiarism/config/{key}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `key` | path | string | 是 | 配置键 |

**请求体 `Body_update_plagiarism_config_api_plagiarism_config__key__put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `value` | number | 是 | 配置值 |
| `description` | string | 否 | 配置描述 |

#### `GET /api/plagiarism/files`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `assignment_id` | query | string | 否 | 作业ID筛选 |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `POST /api/plagiarism/files`

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 学生作业压缩包（.zip） |
| `assignment_name` | string | 否 | 作业名称 |
| `folder_id` | string | 否 | 文件夹ID |

#### `GET /api/plagiarism/files-by-folder`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | query | string | 否 | 文件夹ID |
| `recursive` | query | boolean | 否 | 是否递归包含子文件夹内的文件 |

#### `DELETE /api/plagiarism/files/{file_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 | 文件ID |

#### `GET /api/plagiarism/folders`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `parent_id` | query | string | 否 | 父文件夹ID |
| `assignment_id` | query | string | 否 | 作业ID |
| `all_levels` | query | boolean | 否 | 是否返回所有层级 |

#### `POST /api/plagiarism/folders`

**请求体 `Body_create_folder_api_plagiarism_folders_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `folder_name` | string | 是 | 文件夹名称 |
| `parent_id` | string | 否 | 父文件夹ID |
| `assignment_id` | string | 否 | 作业ID（默认 `default`） |

#### `PUT /api/plagiarism/folders/{folder_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | path | string | 是 | 文件夹ID |

**请求体 `Body_update_folder_api_plagiarism_folders__folder_id__put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `folder_name` | string | 是 | 文件夹名称 |

#### `DELETE /api/plagiarism/folders/{folder_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | path | string | 是 | 文件夹ID |

#### `GET /api/plagiarism/records`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | query | string | 否 | 任务ID筛选 |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `GET /api/plagiarism/records/{record_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `record_id` | path | integer | 是 | 记录ID |

#### `PUT /api/plagiarism/records/{record_id}/flag`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `record_id` | path | integer | 是 | 记录ID |

**请求体 `Body_flag_plagiarism_record_api_plagiarism_records__record_id__flag_put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `flagged` | integer | 是 | 是否标记：1/0 |

#### `PUT /api/plagiarism/records/{record_id}/review`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `record_id` | path | integer | 是 | 记录ID |

**请求体 `Body_review_plagiarism_record_api_plagiarism_records__record_id__review_put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `status` | string | 是 | 审核结果：confirmed / dismissed |
| `review_note` | string | 否 | 审核备注 |

#### `GET /api/plagiarism/tasks`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `status` | query | string | 否 | 状态筛选 |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `POST /api/plagiarism/tasks`

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 学生作业压缩包（.zip） |
| `assignment_id` | string | 否 | 作业/关卡ID |
| `assignment_name` | string | 否 | 作业名称 |
| `threshold` | number | 否 | 综合重复率阈值（仅展示/风险分级）（默认 `0.7`） |
| `code_threshold` | number | 否 | 代码维度判定阈值（默认 `0.75`） |
| `report_threshold` | number | 否 | 报告维度判定阈值（默认 `0.75`） |
| `code_weight` | number | 否 | 综合分-代码权重（默认 `0.4`） |
| `report_weight` | number | 否 | 综合分-报告权重（默认 `0.6`） |

#### `POST /api/plagiarism/tasks/from-files`

从文件管理中选定的文件范围创建查重任务，对范围内作业进行两两查重。

``file_ids`` 优先；否则按 ``folder_id`` 取该文件夹**整棵子树**下的全部文件
（「按文件夹整体」语义，子文件夹内的作业同样参与）。每份文件视为一名学生的
一份作业，彼此比对。``template_id`` 可选，指定后报告将先剔除模板文字。

**请求体 `Body_create_plagiarism_task_from_files_api_plagiarism_tasks_from_files_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file_ids` | string[] | 否 | 选定的作业文件ID列表 |
| `folder_id` | string | 否 | 文件夹ID（按文件夹整体查重） |
| `assignment_name` | string | 否 | 任务名称 |
| `threshold` | number | 否 | 综合重复率阈值（仅展示/风险分级）（默认 `0.7`） |
| `code_threshold` | number | 否 | 代码维度判定阈值（默认 `0.75`） |
| `report_threshold` | number | 否 | 报告维度判定阈值（默认 `0.75`） |
| `code_weight` | number | 否 | 综合分-代码权重（默认 `0.4`） |
| `report_weight` | number | 否 | 综合分-报告权重（默认 `0.6`） |
| `template_id` | string | 否 | 报告模板ID（可选，用于剔除模板公共文字） |

#### `GET /api/plagiarism/tasks/{task_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | path | string | 是 | 任务ID |

#### `DELETE /api/plagiarism/tasks/{task_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | path | string | 是 | 任务ID |

#### `GET /api/plagiarism/tasks/{task_id}/report`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `task_id` | path | string | 是 | 任务ID |

#### `POST /api/plagiarism/templates`

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 报告模板（.docx/.doc） |
| `template_name` | string | 否 | 模板名称 |

#### `DELETE /api/plagiarism/templates/{template_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `template_id` | path | string | 是 | 模板ID |

</details>

### 10. 学生管理（4 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/teacher/students` | 获取学生列表（含学情概览） |
| `POST` | `/api/teacher/students/batch` | 批量创建学生账号（Excel 导入） |
| `POST` | `/api/teacher/students/batch-delete` | 批量删除学生 |
| `DELETE` | `/api/teacher/students/{student_id}` | 删除学生账号 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/teacher/students`

学生列表，含进度 / 风险等级 / 最近提交时间（限本学期名册）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `classId` | query | string | 否 | 按班级过滤 |
| `keyword` | query | string | 否 | 按姓名/学号模糊搜索 |

#### `POST /api/teacher/students/batch`

Serialize imports per term so a retry sees accounts committed by the first request.

**请求体**

_无字段_

#### `POST /api/teacher/students/batch-delete`

批量将学生移出本学期名册。

逐条复用 ``_remove_student``，越权或无权限的条目跳过并计入 ``failed``，
不影响其余条目；返回成功数、保留账号数与失败明细。

**请求体**

_无字段_

#### `DELETE /api/teacher/students/{student_id}`

将学生移出本学期名册；无其他学期记录时一并删除账号。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `student_id` | path | string | 是 | 学生记录 id |

</details>

### 11. 课程资料（本地资料树）（13 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/course/materials/files` | 按文件夹获取课程资料文件列表 |
| `POST` | `/api/course/materials/files` | 上传课程资料文件（自动入知识库） |
| `PUT` | `/api/course/materials/files/{file_id}` | 重命名课程资料文件 |
| `DELETE` | `/api/course/materials/files/{file_id}` | 删除课程资料文件（同步清理知识库） |
| `GET` | `/api/course/materials/files/{file_id}/download` | 下载课程资料文件 |
| `POST` | `/api/course/materials/files/{file_id}/reindex` | 重新加入知识库 |
| `PUT` | `/api/course/materials/files/{file_id}/replace` | 替换课程资料文件（自动重建知识库索引） |
| `GET` | `/api/course/materials/folders` | 获取课程资料文件夹列表（扁平，前端建树） |
| `POST` | `/api/course/materials/folders` | 新建课程资料文件夹 |
| `PUT` | `/api/course/materials/folders/{folder_id}` | 重命名课程资料文件夹 |
| `DELETE` | `/api/course/materials/folders/{folder_id}` | 删除课程资料文件夹（递归，同步清理知识库） |
| `GET` | `/api/course/materials/folders/{folder_id}/download` | 下载课程资料文件夹（递归打包 zip） |
| `POST` | `/api/course/materials/inherit` | 从旧学年继承课程资料 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/course/materials/files`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | query | string | 否 | 文件夹ID（空=根目录） |
| `termId` | query | string | 否 | 指定学期（继承选择器用） |

#### `POST /api/course/materials/files`

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 课程资料：pdf/doc/docx/ppt/pptx/xls/xlsx |
| `folder_id` | string | 否 | 所属文件夹ID（空=根目录） |

#### `PUT /api/course/materials/files/{file_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 | 文件ID |

**请求体 `Body_rename_material_file_api_course_materials_files__file_id__put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file_name` | string | 是 | 新文件名（含后缀） |

#### `DELETE /api/course/materials/files/{file_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 | 文件ID |

#### `GET /api/course/materials/files/{file_id}/download`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 | 文件ID |

#### `POST /api/course/materials/files/{file_id}/reindex`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 | 文件ID |

#### `PUT /api/course/materials/files/{file_id}/replace`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 | 文件ID |

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 新文件 |

#### `GET /api/course/materials/folders`

默认返回本学期文件夹；``termId`` 显式指定时按该学期查（跨学年继承选源用）。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `termId` | query | string | 否 | 指定学期（继承选择器用） |

#### `POST /api/course/materials/folders`

**请求体 `Body_create_material_folder_api_course_materials_folders_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `folder_name` | string | 是 | 文件夹名称 |
| `parent_id` | string | 否 | 父文件夹ID（空=根目录） |

#### `PUT /api/course/materials/folders/{folder_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | path | string | 是 | 文件夹ID |

**请求体 `Body_rename_material_folder_api_course_materials_folders__folder_id__put`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `folder_name` | string | 是 | 新文件夹名称 |

#### `DELETE /api/course/materials/folders/{folder_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | path | string | 是 | 文件夹ID |

#### `GET /api/course/materials/folders/{folder_id}/download`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `folder_id` | path | string | 是 | 文件夹ID |

#### `POST /api/course/materials/inherit`

把源学期选中的文件夹 / 文件复制到当前学期（复制而非引用）。

body：``{"fromTermId": str, "folderIds": [...], "fileIds": [...]}``

**请求体**

_无字段_

</details>

### 12. 课程资料（云盘）（7 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/course/files` | 列出当前目录的文件/文件夹 |
| `POST` | `/api/course/files/folder` | 新建文件夹 |
| `POST` | `/api/course/files/upload` | 上传文件 |
| `DELETE` | `/api/course/files/{file_id}` | 删除文件/文件夹 |
| `GET` | `/api/course/files/{file_id}/download` | 下载文件 |
| `POST` | `/api/course/files/{file_id}/ingest` | 加入知识库（向量化入库） |
| `PUT` | `/api/course/files/{file_id}/move` | 移动文件/文件夹 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/course/files`

返回当前层子项（文件夹在前）+ 从根到当前的面包屑祖先链。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `parentId` | query | string | 否 | 父文件夹 id，空为根目录 |

#### `POST /api/course/files/folder`

**请求体**

_无字段_

#### `POST /api/course/files/upload`

**上传（multipart/form-data）**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | string | 是 | 待上传文件 |
| `parentId` | string | 否 |  |
| `title` | string | 否 |  |
| `description` | string | 否 |  |

#### `DELETE /api/course/files/{file_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 |  |

#### `GET /api/course/files/{file_id}/download`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 |  |

#### `POST /api/course/files/{file_id}/ingest`

将文档型文件解析切片后入向量库，供课堂小助手 RAG 检索。

真实格式由文件内容嗅探决定，扩展名只作兜底（教务系统导出的 .doc
常是 HTML，同样能正常入库）。切片带本学期标记，检索时不会串到其他学年。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 |  |

#### `PUT /api/course/files/{file_id}/move`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `file_id` | path | string | 是 |  |

**请求体**

_无字段_

</details>

### 13. 课程配置与教师团队（18 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/course/classes` | 获取班级列表 |
| `GET` | `/api/course/cross-class-stats` | 获取跨班级对比统计（已废弃，保留兼容）；已废弃（跨班级统计模块已移除），保留仅为兼容旧前端 |
| `GET` | `/api/course/info` | 获取课程信息 |
| `GET` | `/api/course/level-configs` | 获取关卡配置列表 |
| `POST` | `/api/course/level-configs` | 新建关卡配置 |
| `POST` | `/api/course/level-configs/batch` | Excel 批量导入关卡配置 |
| `PUT` | `/api/course/level-configs/{id}` | 更新关卡配置 |
| `DELETE` | `/api/course/level-configs/{id}` | 删除关卡配置 |
| `GET` | `/api/course/materials` | 获取课程资料列表 |
| `POST` | `/api/course/materials` | 上传课程资料（仅元数据） |
| `POST` | `/api/course/materials/batch` | 批量上传课程资料（元数据） |
| `DELETE` | `/api/course/materials/{id}` | 删除课程资料 |
| `GET` | `/api/course/sections` | 获取小节配置（组长视角） |
| `PUT` | `/api/course/sections` | 批量保存小节配置 |
| `GET` | `/api/course/team` | 获取教师团队成员 |
| `POST` | `/api/course/team` | 新增教师账号（课程组长创建） |
| `POST` | `/api/course/team/batch-status` | 批量启用/停用教师 |
| `PUT` | `/api/course/team/{userId}` | 更新教师团队成员 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/course/level-configs`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `POST /api/course/level-configs`

新建单个关卡配置，id 后端分配，score 由难度推算。

payload 可带 ``sectionTitle``（所属小节）与 ``type``（basic / challenge）：
普通题会加入该小节，隐藏题会绑定到该小节的隐藏位置。

**请求体**

_无字段_

#### `POST /api/course/level-configs/batch`

批量导入关卡配置（全部归属当前学期）。

``payload.onConflict`` 决定「同名关卡已存在」时的处理方式：

* ``create``（默认，兼容旧行为）：一律新建，同名也会生成新关卡；
* ``skip``：已存在则跳过，不新建也不改动；
* ``overwrite``：用 Excel 内容更新已存在的那条（保留原 id、小节归属与进度）。

「同名」按 ``(title, type)`` 判定，且只在本学期内比较。

payload 每项可带 ``sectionTitle``：按该名把普通题归入小节、并让隐藏题绑定到
同一小节的隐藏位置（``question.sectionKey``）。小节不存在时按首次出现顺序新建。

**请求体**

_无字段_

#### `PUT /api/course/level-configs/{id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | path | string | 是 | 关卡ID |

**请求体**

_无字段_

#### `DELETE /api/course/level-configs/{id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | path | string | 是 | 关卡ID |

#### `GET /api/course/materials`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `type` | query | string | 否 | 类型筛选 |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `POST /api/course/materials`

记录资料元数据。实际文件上传 + 向量化走 /api/course/materials/files。

**请求体**

_无字段_

#### `POST /api/course/materials/batch`

批量记录资料元数据；实际文件上传 + 向量化走 /api/course/materials/files。

**请求体**

_无字段_

#### `DELETE /api/course/materials/{id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | path | string | 是 | 资料ID |

#### `PUT /api/course/sections`

整体保存小节列表（组长独有）。

传 ``{"sections": [{id?, title, sortOrder?, levelIds, challengeKey?, enabled?}]}``；
未出现的既有小节会被删除。``id`` 缺省时自动生成 ``sec-<学期>-<序号>``。

**请求体**

_无字段_

#### `GET /api/course/team`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 |  |
| `page_size` | query | integer | 否 |  |

#### `POST /api/course/team`

新增教师账号，写入 users 表（可登录）与本学期 team_members 记录。

账号已存在（往年教师继续任教）时不重复建号，仅补建本学期团队记录。

**请求体**

_无字段_

#### `POST /api/course/team/batch-status`

批量启用或停用教师，同步 ``users.status`` 使登录立即生效。

组长账号受保护，批量操作跳过；不存在的成员计入 ``missing``。

**请求体**

_无字段_

#### `PUT /api/course/team/{userId}`

编辑教师资料：姓名 / 邮箱 / 负责班级 / 状态 / 重置密码。

负责班级以 ``ClassInfo`` 为准反查班名，避免前端传入过期或伪造的 ``classNames``；
学生数不接受前端写入，始终按选课记录实时聚合。

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `userId` | path | string | 是 | 用户ID |

**请求体**

_无字段_

</details>

### 14. 每日巡检（6 个）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/patrol/notices` | 我的站内通知 |
| `PUT` | `/api/patrol/notices/{notice_id}/read` | 标记通知已读 |
| `POST` | `/api/patrol/run` | 触发一次巡检（或仅预览异常） |
| `GET` | `/api/patrol/runs` | 巡检运行列表 |
| `GET` | `/api/patrol/runs/{run_id}` | 巡检运行详情（含决策日志） |
| `GET` | `/api/patrol/status` | 巡检状态 |

<details>
<summary>参数与请求体明细</summary>

#### `GET /api/patrol/notices`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `unread` | query | boolean | 否 |  |
| `page` | query | integer | 否 |  |
| `pageSize` | query | integer | 否 |  |

#### `PUT /api/patrol/notices/{notice_id}/read`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `notice_id` | path | string | 是 | 通知 id |

#### `POST /api/patrol/run`

手动触发。``dryRun`` 同步返回异常预览；真实运行后台执行并立即返回 runId。

**请求体 `Body_run_patrol_api_patrol_run_post`**

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `dryRun` | boolean | 否 | 仅预览异常，不写库（默认 `False`） |
| `force` | boolean | 否 | 忽略残留的运行中记录（默认 `False`） |

#### `GET /api/patrol/runs`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `page` | query | integer | 否 |  |
| `pageSize` | query | integer | 否 |  |
| `status` | query | string? | 否 | running/completed/failed |

#### `GET /api/patrol/runs/{run_id}`

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `run_id` | path | string | 是 | 运行 id |

</details>

---

## 三、已知约定与历史包袱

- **两套课程资料体系并存**：本地资料树（`/api/course/materials/*`，`material_*` 表）与云盘（`/api/course/files/*`，`CourseFile` 表），后续需收敛为一套
- **上传白名单**唯一来源是 `settings.SUPPORTED_EXTENSIONS`；入库按内容嗅探真实格式，不看扩展名
- **响应数据未逐条列出**：`data` 的结构由实现决定（`to_dict()`），本文件只保证路径、参数与请求体字段与代码同步，避免同一份信息两处维护后漂移

重新生成：

```bash
cd backend && python -m scripts.gen_api_contract
```
