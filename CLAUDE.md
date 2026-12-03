# CLAUDE.md — 元·智体 项目开发上下文

本文件为 Claude Code 工作时的核心上下文基准。所有代码生成、方案设计、需求拆解均须遵守以下约束。

---

## 项目概览

- **名称**：元·智体（Meta-Agent）
- **定位**：面向高校《智能体应用开发》课程的游戏化分级 AI 教学智能体，核心自指概念：**管理智能体开发的智能体**
- **风格调性**：学术沉稳、专业可信，游戏化元素克制内敛，整体观感适配高校教学场景
- **目标用户**：学生（高阶 / 零基础两层）、教师、课程组长
- **部署约束**：全本地离线部署，禁止学生数据外发至云端

## 当前阶段

> 前端通过 Vite proxy 指向本地后端（默认 `http://127.0.0.1:8001`）。首次启动只建表和固定徽章定义；须运行 `python -m scripts.bootstrap` 一次性创建组长与当前学期。

- **后端**：FastAPI + SQLAlchemy 2.0（SQLite 同步）+ ChromaDB 向量库，已落地认证、学期、关卡、RAG 答疑、求助广场、查重、批阅、每日巡检、学生管理、学情看板、课程配置、课程资料、游戏化等路由域（共 96 个 OpenAPI 路径）
- **前端**：Vue 3 全量页面已就绪，API 层（`src/api/modules/*`）为业务唯一数据入口，已对接真实后端
- **学期维度已全量落地**：业务数据按学期隔离；组长创建新学期后须显式切换。课程资料支持从旧学年选择性继承。
- **前端使用真实接口**：演示 mock 层及切换开关已移除。
- **评测与演示已就位**：三个智能体各有离线评测脚本（`scripts/eval_*`）与标注集（`backend/eval/`），汇总报告 [docs/eval-report.md](docs/eval-report.md)；`python -m scripts.seed_demo` 一键播入演示学情，配合 [docs/demo-guide.md](docs/demo-guide.md) 做 5 分钟答辩演示。
- **API 契约**：[docs/api-contract.md](docs/api-contract.md) 为前后端接口契约基准；后端实现以 [backend/app/api/routes/](backend/app/api/routes/) 为准，部分接口与契约存在差异（见「API 层设计规范 - 已知差异」）

## 技术栈

### 前端

| 层 | 选型 | 版本 |
|----|------|------|
| 框架 | Vue 3 (Composition API + `<script setup>`) | 3.5+ |
| 语言 | TypeScript (strict mode) | 6.x |
| 构建 | Vite | 8.x |
| UI | Element Plus | 2.14+ |
| 状态 | Pinia | 3.x |
| 路由 | Vue Router 4 | 4.6+ |
| HTTP | Axios | 1.x |
| Excel | xlsx（SheetJS，关卡/学生批量导入解析与模板生成） | 0.18+ |
| 样式 | SCSS + Element Plus 主题变量 | — |
| 图表 | ECharts | 6.x |
| 自动导入 | unplugin-auto-import + unplugin-vue-components | — |
| 代码规范 | ESLint + Prettier + Stylelint | — |
| 提交规范 | Commitlint + Husky | — |

### 后端

| 层 | 选型 | 版本 | 说明 |
|----|------|------|------|
| Web 框架 | FastAPI | 0.110+ | 异步，自带 OpenAPI 文档 `/docs` |
| ASGI | uvicorn[standard] | 0.27+ | `uvicorn app.main:app --reload --port 8000` |
| 语言 | Python | 3.10+（3.13 验证） | |
| ORM | SQLAlchemy | 2.0+ | 同步驱动，`Mapped` 声明式模型 |
| 数据库 | SQLite | — | `backend/data/yzt.db`，启动自动建表 |
| 向量库 | ChromaDB | 0.5+ | `backend/data/chroma`，课程资料 RAG 检索 |
| 认证 | bcrypt + PyJWT | 4.0+ / 2.8+ | bcrypt 密码哈希（不经 passlib）+ JWT HS256（7 天） |
| 大模型 | openai SDK（OpenAI 兼容 API） | 1.0+ | 默认东软 ai-gateway，可切本地 Ollama |
| 文档解析 | PyPDF2 / python-docx / python-pptx / openpyxl / xlrd / 标准库 `html.parser` | 3.0 / 1.1 / 1.0 / 3.1 / 2.0 / — | PDF / DOCX / PPTX / XLSX / XLS / HTML / 纯文本入库；**按内容嗅探真实格式**，扩展名只作兜底（见「课程资料入库链路」） |
| HTTP 客户端 | httpx | 0.27+ | 调用 LLM / Embedding 接口 |
| 数据校验 | Pydantic | 2.6+ | 请求/响应模型 |
| 文件上传 | python-multipart | 0.0.9+ | FastAPI `UploadFile` 依赖 |

> 不引入未经评估的第三方库。如需新增依赖，先说明理由。

## 视觉风格

> 高校教学场景，兼顾专业感与亲和力，避免娱乐化过度。

### 设计原则
1. **学术沉稳**：整体传达"可信的教学工具"感，而非游戏 APP
2. **游戏克制**：游戏化元素（徽章、排行、解锁）用轻量视觉提示，不堆砌动效和炫彩
3. **信息清晰**：学情数据、查重结果等教师端页面，信息层级优先于装饰
4. **一致性**：颜色、间距、圆角必须引用设计令牌，禁止硬编码

### 配色体系

| 令牌名 | 用途 | 色值 |
|--------|------|------|
| `--color-primary` | 主色，主要按钮/导航激活态 | `#409EFF` |
| `--color-success` | 完成/成功状态、关卡通过 | `#67C23A` |
| `--color-warning` | 预警（落后学生、即将截止） | `#E6A23C` |
| `--color-danger` | 查重警示、错误状态 | `#F56C6C` |
| `--color-challenge` | 隐藏挑战专属色 | `#7C3AED` |
| `--color-bg-page` | 页面底色 | `#F5F7FA` |
| `--color-bg-card` | 卡片底色 | `#FFFFFF` |
| `--color-text-primary` | 正文 | `#303133` |
| `--color-text-secondary` | 次要说明 | `#909399` |
| `--color-text-placeholder` | 占位/禁用 | `#C0C4CC` |
| `--color-border` | 边框 | `#DCDFE6` |
| `--color-divider` | 分割线 | `#E4E7ED` |

> 游戏化元素可在主色体系内用渐变做区分，禁止引入高饱和荧光色。排行榜前三名使用金银铜（`#FFD700` / `#C0C0C0` / `#CD7F32`）标记。

### 字体

| 用途 | 字体栈 |
|------|--------|
| 正文 | `"PingFang SC", "Microsoft YaHei", "Helvetica Neue", sans-serif` |
| 代码 | `"Fira Code", "Source Code Pro", "Consolas", monospace` |
| 标题 | 同正文，加粗区分 |

### 间距与圆角

| 令牌名 | 值 | 用途 |
|--------|----|------|
| `--spacing-xs` | 4px | 紧凑间距 |
| `--spacing-sm` | 8px | 元素内间距 |
| `--spacing-md` | 16px | 组件间距 |
| `--spacing-lg` | 24px | 区块间距 |
| `--spacing-xl` | 32px | 大区块间距 |
| `--spacing-2xl` | 48px | 页面级间距 |
| `--radius-sm` | 4px | 按钮 |
| `--radius-md` | 8px | 卡片 |
| `--radius-lg` | 12px | 弹窗 |

### 游戏化视觉规范
- **徽章**：48×48px 图标 + 底部文字标签，未解锁灰度，解锁后彩色
- **进度条**：主色渐变填充，不使用彩虹/多色分段
- **解锁动效**：≤0.3s 渐显，禁止弹跳/闪烁/粒子等重动效
- **图标**：Element Plus 内置为主，扩展用 SVG 内联，不放 CDN

## 角色体系

| 角色 | 标识 | 权限范围 |
|------|------|---------|
| **学生** | `student` | 浏览/完成关卡、查看个人进度与徽章、使用课堂小助手（RAG）答疑、求助广场提问/回答、查看排行榜 |
| **教师** | `teacher` | 查看班级学情看板、批阅代码题（选择/判断题由系统自动评分）、查看查重报告、处理课堂小助手流转问题、批量创建/管理学生名单 |
| **课程组长** | `leader` | 教师全部权限 **+** 上传/管理课程资料、配置关卡内容与评分标准、创建教师账号、管理教师团队 |

```
权限继承：student ⊂ teacher ⊂ leader
教师独有：学生账号批量创建（学号即用户名）、代码题批阅
组长独有：课程资料上传、关卡配置、创建教师账号、教师团队管理
注：跨班级统计模块已移除，看板仅展示本班/所辖班级学情
```

## 目录结构

```
yzt-game-teach-bot/
├── frontend/                            # 前端项目
│   ├── build/                           # 构建相关配置
│   │   └── vite/                        # Vite 插件与构建工具配置
│   ├── public/
│   │   └── favicon.ico
│   ├── src/
│   │   ├── api/                         # API 请求层（对业务层唯一数据入口）
│   │   │   ├── index.ts                 # Axios 实例、拦截器、统一错误处理
│   │   │   ├── types.ts                 # 通用请求/响应类型（PageResult, ApiResponse 等）
│   │   │   └── modules/                 # 按业务域拆分 API 模块
│   │   │       ├── level.ts
│   │   │       ├── user.ts
│   │   │       ├── term.ts              # 学期切换 + 资料继承
│   │   │       ├── student.ts
│   │   │       ├── plagiarism.ts
│   │   │       ├── rag.ts
│   │   │       ├── dashboard.ts
│   │   │       ├── grading.ts
│   │   │       ├── course.ts
│   │   │       └── patrol.ts            # 巡检运行/详情/状态/通知
│   │   ├── assets/                      # 静态资源
│   │   ├── components/                  # 全局通用组件（AccountSwitcher / TermSwitcher / MaterialInheritDialog / NoticeBell / PatrolDecisionLog / PatrolStatusBar / PatrolPreviewDialog）
│   │   ├── composables/                 # 组合式函数
│   │   ├── constants/                   # 常量定义
│   │   ├── directives/                  # 自定义指令
│   │   ├── enums/                       # 业务枚举
│   │   ├── layouts/                     # 页面布局（Student/Teacher/Leader）
│   │   ├── router/                      # 路由
│   │   ├── stores/                      # Pinia 状态仓库（含 term.ts 学期状态）
│   │   ├── styles/                      # 全局样式
│   │   ├── types/                       # 全局 TypeScript 类型
│   │   ├── utils/                       # 工具函数
│   │   ├── views/                       # 页面视图（按角色分域）
│   │   ├── App.vue
│   │   └── main.ts
│   ├── tests/                           # 前端单元测试（node --test，巡检页纯逻辑，无第三方依赖）
│   ├── .env / .env.development / .env.production / .env.staging
│   ├── vite.config.ts                   # /api → 8001 代理
│   └── package.json
├── backend/                             # ★ 后端项目（FastAPI）
│   ├── app/
│   │   ├── main.py                      # FastAPI 入口：路由挂载、CORS、异常处理、lifespan 建表+固定徽章
│   │   ├── core/                        # 核心基础设施
│   │   │   ├── config.py                # Settings 单例（路径/LLM/JWT/RAG 参数，读 .env）
│   │   │   ├── security.py              # bcrypt 密码哈希 + JWT 签发/校验
│   │   │   ├── deps.py                  # 依赖注入：get_db / get_current_user / require_user
│   │   │   ├── llm.py                   # LLM 调用（chat / chat_stream，OpenAI 兼容）
│   │   │   └── embeddings.py            # Embedding 调用 + OllamaError
│   │   ├── api/routes/                  # 路由按业务域拆分（路由本身带 /api 前缀）
│   │   │   ├── user.py                  # 认证：login/logout/info
│   │   │   ├── term.py                  # 学期：列表/当前/切换/新建/统计
│   │   │   ├── level.py                 # 关卡挑战：levels/* + challenges/*
│   │   │   ├── qa.py                    # RAG 问答 + 知识库入库 + 求助广场
│   │   │   ├── dashboard.py             # 学情看板
│   │   │   ├── plagiarism.py            # 查重报告
│   │   │   ├── grading.py               # 代码题批阅
│   │   │   ├── teacher.py               # 学生账号批量管理
│   │   │   ├── material.py              # 课程资料（本地文件夹树 + 向量化 + 跨学年继承）
│   │   │   ├── file.py                  # 云盘式课程资料（无限嵌套 + 手动入库）
│   │   │   ├── course.py                # 关卡配置/教师团队/班级/课程信息
│   │   │   ├── gamification.py          # 徽章/排行榜
│   │   │   └── patrol.py                # 每日巡检：运行/详情/状态/站内通知
│   │   ├── db/
│   │   │   ├── base.py                  # SQLAlchemy Declarative Base
│   │   │   ├── session.py               # 引擎/会话工厂/init_db（含 SQLite 手写迁移）/session_scope
│   │   │   ├── badges.py                # 固定徽章定义（无演示授予记录）
│   │   │   ├── vector_store.py          # ChromaDB 向量库封装（add_chunks/similarity_search）
│   │   │   ├── term_store.py            # 学期读写 + resolve_term_id
│   │   │   ├── material_store.py        # 课程资料文件夹/文件读写
│   │   │   ├── assignment_store.py      # 作业文件读写
│   │   │   ├── plagiarism_store.py      # 查重任务/结果读写
│   │   │   └── models/                  # ORM 模型
│   │   │       ├── user.py              # User（学生/教师/组长统一表）
│   │   │       ├── term.py              # Term（学年+学期）/ TermEnrollment
│   │   │       ├── level.py             # Level（基础+挑战统一表）/ LevelProgress / LevelAttempt（闯关事件）
│   │   │       ├── course.py            # CourseMaterial / TeamMember / ClassInfo
│   │   │       ├── course_file.py       # CourseFile（云盘目录树）
│   │   │       ├── material.py          # MaterialFolder / MaterialFile
│   │   │       ├── assignment.py        # AssignmentFolder / AssignmentFile
│   │   │       ├── grading.py           # CodeSubmission（代码题提交与批阅）
│   │   │       ├── qa.py                # QaRecord / PlazaQuestion / PlazaAnswer
│   │   │       ├── gamification.py      # Badge / UserBadge
│   │   │       ├── plagiarism.py        # PlagiarismTask / PlagiarismPair
│   │   │       └── patrol.py            # PatrolRun / PatrolFinding / PatrolAction / PatrolNotice
│   │   ├── services/                    # 业务服务层
│   │   │   ├── rag_service.py           # RAG 链路：检索→Prompt→LLM（流式/非流式）
│   │   │   ├── material_rag.py          # 课程资料 ↔ 知识库桥接（入库/重建/清理）
│   │   │   ├── material_inherit.py      # 课程资料跨学年选择性继承
│   │   │   ├── document_processor.py    # 格式嗅探（按内容）+ 切片策略 + process_document 编排
│   │   │   ├── doc_parsers.py           # 各格式正文抽取：PDF/DOCX/PPTX/XLSX/XLS/HTML/TXT
│   │   │   ├── grading_agent.py         # 代码题批阅智能体主循环 + 安全闸 + 落库
│   │   │   ├── grading_judge.py         # 批阅 Prompt 组装 + 容错 JSON 解析
│   │   │   ├── grading_tools.py         # 批阅工具集（评分要点/静态检查/模板差异/同题雷同）
│   │   │   ├── patrol_agent.py          # 巡检智能体主循环（占位→扫描→检测→记忆→规划→安全闸→执行）
│   │   │   ├── patrol_planner.py        # 巡检规划：提示词/校验/规则兜底/确定性下限
│   │   │   ├── patrol_scan.py           # 学期快照加载（短会话 → 普通 dict）
│   │   │   ├── patrol_detect.py         # 五类检测器（纯函数，只吃快照 dict）
│   │   │   ├── patrol_tools.py          # 巡检工具：教师预警/知识入库/资料推送/仅观察
│   │   │   ├── patrol_store.py          # 运行/异常/动作读写 + 记忆与冷却
│   │   │   ├── patrol_notice_store.py   # 站内通知读写（按收件人冷却去重）
│   │   │   ├── patrol_scheduler.py      # 进程内每日调度 + 启动恢复
│   │   │   └── store.py                 # 求助广场等 DB 读写封装
│   │   └── models/schemas.py            # Pydantic 请求/响应模型 + APIResponse
│   ├── data/                            # 运行时数据（git 忽略）
│   │   ├── yzt.db                       # SQLite 数据库
│   │   ├── chroma/                      # ChromaDB 向量库
│   │   ├── uploads/                     # 上传的课件
│   │   └── sample_course_material.docx  # 示例课件
│   ├── scripts/                         # 初始化、迁移、自检与评测脚本
│   │   ├── bootstrap.py                 # 空库创建组长与当前学期
│   │   ├── seed_demo.py                 # 一键播种演示数据（两班 40 人 + 刻意构造的学情）
│   │   ├── demo_data.py                 # 演示关卡/题目/代码样本/批阅对照样本常量
│   │   ├── check_concurrency.py         # 多账号并发 / 双击提交 / 批量导入竞态自检
│   │   ├── check_grading_agent.py       # 批阅智能体离线自检
│   │   ├── check_grading_e2e.py         # 批阅智能体端到端自检
│   │   ├── check_patrol_agent.py        # 巡检智能体离线自检
│   │   ├── check_patrol_e2e.py          # 巡检智能体端到端自检
│   │   ├── check_document_parsers.py    # 文档格式嗅探与解析自检
│   │   ├── eval_grading.py              # 评测：批阅结论与教师复核的一致性
│   │   ├── eval_rag.py                  # 评测：检索命中率 / 无资料区分（临时向量库）
│   │   ├── eval_patrol.py               # 评测：检测器逐类精确率 / 召回率
│   │   ├── eval_report.py               # 汇总三份评测 → docs/eval-report.md
│   │   ├── reindex_all.py               # 重建向量索引
│   │   └── make_sample_doc.py           # 生成示例课件脚本
│   ├── eval/                            # 评测资产（随代码版本化）
│   │   ├── corpus/                      # 检索评测语料（4 篇课程文档）
│   │   └── rag_golden.json              # 检索标注集（16 可答 + 4 无答）
│   ├── tests/                           # 单元 / 端到端用例（python -m unittest discover）
│   ├── .env                             # ★ 本地配置（含 LLM_API_KEY，禁止提交）
│   ├── .gitignore
│   └── requirements.txt
├── docs/                                # 项目文档
│   ├── api-contract.md                  # API 契约（由 scripts.gen_api_contract 生成，勿手改）
│   ├── eval-report.md                   # 三个智能体的离线评测报告（eval_report 生成）
│   ├── demo-guide.md                    # 五分钟答辩演示脚本
│   └── usage-guide.md                   # 安装、初始化、启动停止、部署与数据重置
├── .github/                             # CI/CD
├── .gitignore
├── .editorconfig
├── CLAUDE.md                            # 本文件
└── README.md
```

## 常用命令

### 前端

```bash
cd frontend

# 开发
npm install
npm run dev                    # 启动开发服务器（默认走真实后端，proxy → 127.0.0.1:8000）

# 代码质量
npm run lint                   # ESLint 检查（--fix）
npm run lint:style             # Stylelint 检查（--fix）
npm run format                 # Prettier 格式化
npm run type-check             # TypeScript 类型检查（vue-tsc --noEmit）

# 构建与预览
npm run build                  # 生产构建（vue-tsc -b && vite build）
npm run build:staging          # 预发布构建
npm run preview                # 预览生产构建

# 测试
npm run test:unit              # 单元测试（Node 内置 --test + 类型擦除，跑 tests/*.test.ts，不引 vitest）
npm run test:e2e               # E2E 测试（当前占位，待完善）

# Git
npm run prepare                # 安装 Husky hooks（install 后自动执行）
```

### 后端

```bash
cd backend

# 环境
python -m venv .venv && source .venv/bin/activate   # 创建虚拟环境（Windows: .venv\Scripts\activate）
pip install -r requirements.txt                      # 安装依赖

# 配置
# 编辑 .env 填写 LLM_API_KEY / JWT_SECRET（.env 不纳入版本控制，须自行创建或从模板拷贝）

# 启动开发服务器（默认 0.0.0.0:8000，前端 proxy 目标）
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 数据库
# 启动时只建表和固定徽章定义；空库须执行 python -m scripts.bootstrap
# YZT_DATA_DIR 可指定独立运行数据目录

# 测试与自检
python -m unittest discover -s tests -t .            # 单元 + 端到端用例
python -m scripts.check_patrol_agent                 # 巡检离线自检
python -m scripts.check_grading_agent                # 批阅离线自检
python -m scripts.check_document_parsers             # 文档格式嗅探与解析自检
python -m scripts.check_concurrency                  # 并发自检

# 评测（离线可复现）
python -m scripts.eval_patrol                        # 巡检检测器逐类精确率 / 召回率
python -m scripts.eval_rag                           # 检索命中率 / 无资料区分
python -m scripts.eval_grading                       # 批阅与教师复核的一致性
python -m scripts.eval_report                        # 汇总 → docs/eval-report.md

# 演示数据
python -m scripts.seed_demo                          # 播种两班 40 人 + 刻意构造的学情
python -m scripts.seed_demo --reset                  # 只清演示数据（按 demo- 前缀）

# 文档
# 启动后访问 http://127.0.0.1:8000/docs 查看 OpenAPI 交互文档
# 健康检查：GET http://127.0.0.1:8000/api/health
```

### 联调启动顺序

1. 先启后端：`cd backend && uvicorn app.main:app --reload --port 8000`
2. 再启前端：`cd frontend && npm run dev`
3. 前端 `/api/*` 请求由 Vite proxy 透传至后端 8000 端口（不做 rewrite，因后端路由本身带 `/api` 前缀）

## API 层设计规范

> API 层是前端与后端之间的契约边界。前端 `src/api/modules/*` 为业务层唯一数据入口，禁止在 API 层之外直接调用 Axios。

### 前端请求封装（`utils/request.ts`）

```
Axios 实例
├── 请求拦截器：自动注入 Token / 角色标识
├── 响应拦截器：统一错误码处理 / 401 跳转登录 / 网络异常提示
├── 请求取消：重复请求自动取消
└── 超时/重试：可配置
```

### 前端 API 模块编写规范

```typescript
// api/modules/level.ts
import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'

/** 获取关卡列表 */
export function getLevelList() {
  return request.get<ApiResponse<Level[]>>('/levels')
}

/** 获取关卡进度 */
export function getLevelProgress(id: string) {
  return request.get<ApiResponse<LevelProgress>>(`/levels/${id}/progress`)
}

/** 提交通关（一关一题：type/answer 或 code） */
export function submitLevel(payload: LevelSubmitPayload) {
  return request.post<ApiResponse<LevelSubmitResult>>('/levels/submit', payload)
}
```

> 一关一题（见 `types/level.d.ts`）：每关含一道 `Question`（choice / true-false / code），
> 难度 easy/medium/hard 对应 10/20/30 分。选择/判断题由系统自动评分，代码题由批阅智能体初评、教师复核。
> 提交参数 `LevelSubmitPayload = { levelId, type, answer?, code? }`，
> 返回 `LevelSubmitResult = { score, maxScore, correct, feedback }`。

### 统一响应格式

```typescript
// 后端实际返回（backend/app/models/schemas.py: APIResponse）
interface ApiResponse<T = unknown> {
  code: number        // 0=成功；非0=业务错误码
  data: T             // 业务数据（无数据时为 null）
  msg: string         // 状态/错误描述（成功时为 'success'）
}

interface PageResult<T> {
  list: T[]
  total: number
  page: number
  pageSize: number
}
```

> ✅ **契约文档由代码生成**：[docs/api-contract.md](docs/api-contract.md) 由 `python -m scripts.gen_api_contract`（`backend/scripts/gen_api_contract.py`）从 `app.openapi()` 生成，字段名与实现一致（`msg`，不是 `message`）。**禁止手工编辑该文件**——改了路由就重新生成。

后端业务错误码约定（`APIResponse.fail(msg, code=...)`）：

| code | 含义 |
|------|------|
| 0 | 成功 |
| 4000 | 参数缺失/格式错误 |
| 4001 | 业务校验错误（如登录失败、无效角色、越权） |
| 4002 | 文档解析失败 |
| 4003 | 归档学期只读（写操作被 `term_write_guard` 拦截） |
| 4004 | 资源不存在 |
| 4009 | 资源重复（如学号已存在） |
| 4010 | 未登录 / token 失效 |
| 5000 | 服务器内部错误 |
| 5001 | 文件保存失败 |
| 5002 | LLM / Embedding 服务异常 |

> 契约文档原约定的 `401/403/404` HTTP 语义码与后端实际自定义码（`4010/4004` 等）不一致，后续需统一。当前前端按 `code !== 0` 判失败、按 `4010` 跳登录、按 `4003` 弹「归档学期只读」警告。

### 学期请求头（`X-Term-Id`）

所有业务接口按学期隔离，前端 `utils/request.ts` 在请求拦截器中统一注入：

```
X-Term-Id: 2025-2026-2
```

- 后端 `Depends(get_term_id)` 解析该头，缺省 / 非法时回落到系统当前学期
- 写操作须先过 `term_write_guard(db, term_id)`，非当前学期返回 `code:4003`
- 前端学期选择存 `sessionStorage['yzt_term']`，由 `utils/storage.ts` 的 `getTermId()` 读取（**不经 Pinia**，避免 store → api → request → store 循环依赖）；存 sessionStorage 是为了让不同标签页可以看不同学期

### 多账号会话（前端）

同一浏览器可同时登录多个账号，演示 / 联调时不必反复退出登录：

- **账号池**：`localStorage['yzt_accounts']`，以 userId 为键存 `{token, user, updatedAt}`；读取时自动忽略已过期的 JWT
- **当前账号**：`sessionStorage['yzt_active_account']`，**每个标签页独立**——A 标签页登录教师、B 标签页登录学生，互不覆盖
- **当前学期**：同样在 sessionStorage，按标签页隔离
- **切换器**：`components/AccountSwitcher`（三端布局右上角）列出已登录账号，支持一键切换、移除账号、在新标签页登录、退出当前账号；切换后整页跳到该角色首页，避免把教师页面状态带进学生视图
- **旧数据迁移**：首次加载把旧版 localStorage 中的 `yzt_token` / `yzt_user` / `yzt_term` 迁入账号池并清理旧键
- **请求去重**：只对 GET/HEAD 去重且 key 含查询参数；POST/PUT/DELETE 一律不取消（双击提交是两次真实提交）
- **登录失效**：HTTP 401 与业务码 `4010` 都只清当前标签页账号并回登录页，账号池中其他账号保留

### 后端实现规范

- **统一响应**：所有接口通过 `APIResponse.ok(data, msg=...)` / `APIResponse.fail(msg, code=...)` 返回，HTTP 状态码恒为 200（含异常，由 `main.py` 全局异常处理器兜底转统一格式）
- **认证**：`Authorization: Bearer <JWT>`，`get_current_user` 解析 JWT 还原用户（`sub`=user_id, `role`, `exp`），`require_user` 强制登录（未登录抛 401）
- **学期**：`Depends(get_term_id)` 注入当前请求学期（读 `X-Term-Id`，回落系统当前学期）；所有写路由入口先 `blocked = term_write_guard(db, term_id)`，非空即 `return blocked`
- **权限**：路由内按 `user.role` 校验，越权返回 `code:4001`（待补 `403` 语义）
- **DB 会话**：`Depends(get_db)` 注入，请求结束自动关闭；事务场景用 `session_scope()` 上下文管理器
- **ORM**：SQLAlchemy 2.0 `Mapped` 声明式，模型 `to_dict()` 对外输出（剔除敏感字段如 `passwordHash`）
- **路由前缀**：路由本身带 `/api` 前缀（如 `@router.get("/api/levels")`），Vite proxy 透传时不做 rewrite
- **文件上传**：`UploadFile` 接收，保存至 `data/uploads/`，解析切片后入 ChromaDB

### 并发设计（后端）

所有功能按「多账号、多学生同时在线」设计，单进程多线程：

- **认证不阻塞事件循环**：`main.py` 的鉴权中间件把用户状态 / 学生选课查询放进独立线程池（`AUTH_THREADS`），既不阻塞事件循环，也不与路由共享线程配额
- **SQLite**：WAL + `busy_timeout` + 连接池（`DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_POOL_TIMEOUT`）+ `pool_use_lifo`；页缓存与临时表走内存
- **ChromaDB**：客户端 / 集合初始化加锁，写操作串行化；本地嵌入与 `add/query` 全部 `asyncio.to_thread`，不占事件循环
- **闯关提交**：`LevelProgress` 用 SAVEPOINT 做 get-or-create（唯一键竞态），尝试次数与最高分用 SQL 原子更新；晚到的错误提交不能把 `completed` 改回 `active`
- **代码提交 ID**：UUID 生成，不再「count + 1 探测」
- **批阅智能体**：按 `submission_id` 分段、非阻塞锁，同一份提交不会自动批阅与手动重跑互相覆盖
- **批量导入**：按学期 `KeyedLock` 串行（不同学期互不阻塞），批量预取用户 / 选课，默认密码的 bcrypt 哈希只算一次
- **查重**：并发数可配（`PLAGIARISM_MAX_CONCURRENCY`，默认 2），不再全局串行
- **看板**：班级名册一次查询、进度 / 得分 / 最近提交分组聚合，消除 N+1
- **自检**：`python -m scripts.check_concurrency`（临时数据目录起真实 HTTP 服务，验证并发登录、并发读取、双击提交、对错竞态、并发批量导入）

### 前后端连接

Vite 将 `/api` 请求原样代理到 `VITE_PROXY_TARGET`（默认 `http://127.0.0.1:8001`）。

### 契约生成（替代原「已知差异」表）

> 历史上 [docs/api-contract.md](docs/api-contract.md) 是手工维护的，与实现长期偏离（学期维度、`/api/qa/*`、求助广场、巡检等一整批接口契约里都没有），且在 `0eecf8c`（2026-09-28）被误删后仍被多处引用。现改为**从代码生成**：

- 生成命令：`cd backend && python -m scripts.gen_api_contract` → 覆写 [docs/api-contract.md](docs/api-contract.md)
- 生成内容：统一响应信封与错误码、认证与权限边界、`X-Term-Id`、分页约定，然后按 14 个业务域列出全部路径、参数与请求体字段（字段名/类型/必填直接取自 Pydantic 模型）
- 手写补充：`gen_api_contract.py` 的 `NOTES` 字典维护 OpenAPI 表达不了的约定（SSE 事件序列、废弃接口等），**改代码时同步改这里**
- 响应侧不逐条列出：`data` 结构由 `to_dict()` / `app/models/schemas.py` 决定，避免同一份信息两处维护后漂移
- 纪律：**禁止手工编辑 `docs/api-contract.md`**；新增/改动路由后重新生成并随代码一起提交

> 仍待收敛的实现问题：本地资料树（`material_*`）与云盘（`CourseFile`）两套课程资料体系并存，见「课程资料管理」

## 编码规范

### 通用
- 中文注释，英文标识符
- 公共组件/函数必须有 JSDoc 注释
- 禁止 `any`，必须提供明确类型（前端 TS）；后端 Python 用类型注解（`from __future__ import annotations`）
- 单文件不超过 300 行，超出则拆分
- 禁止内联样式，统一使用 SCSS + 设计令牌

### Vue 组件
- `<script setup lang="ts">` + Composition API
- 组件文件名 PascalCase：`LevelCard.vue`
- Props：`defineProps<T>()` 泛型写法
- Emits：`defineEmits<T>()`
- 组件目录：`ComponentName/index.vue` + `ComponentName/types.ts`（如需）

### 后端 Python
- 模块级 docstring 说明职责，函数 docstring 说明用途
- 路由统一返回 `APIResponse`，禁止裸返回 dict
- ORM 模型统一继承 `Base`，对外输出走 `to_dict()`，禁止暴露 `passwordHash`
- 配置一律走 `app.core.config.settings`，禁止硬编码路径/密钥
- 路径用 `pathlib.Path`，禁止字符串拼接绝对路径

### 样式
- 设计令牌统一定义在 `styles/variables.scss`，组件通过 `@use` 引用（Vite 已全局注入）
- Element Plus 主题通过 CSS 变量覆盖，不修改源码
- `<style scoped lang="scss">`，避免全局污染
- BEM 命名或 `scope-` 前缀，禁止随意的单单词 class

### 命名

| 对象 | 规范 | 示例 |
|------|------|------|
| 变量/函数 | camelCase | `levelProgress` |
| 组件/类/类型/接口 | PascalCase | `LevelCard`, `LevelProgress` |
| 常量 | UPPER_SNAKE_CASE | `MAX_RETRY_COUNT` |
| 枚举值 | PascalCase | `Role.Student` |
| CSS class | kebab-case + BEM | `level-card__title--active` |
| 文件-组件 | PascalCase | `LevelCard.vue` |
| 文件-非组件 | kebab-case | `use-auth.ts` |
| 目录 | kebab-case | `level-progress/` |
| Python 模块/函数 | snake_case | `rag_service.py`, `answer_question` |
| Python 类 | PascalCase | `LevelProgress`, `APIResponse` |
| ORM 字段 | 与前端类型对齐用 camelCase（如 `realName`），原生字段 snake_case | `User.realName` |

### 状态管理
- 业务状态放 Pinia store，组件局部状态用 `ref`/`reactive`
- Store 按业务域拆分，单一职责
- 异步操作在 action 中完成，组件只调用 action
- Store 之间避免交叉引用，需要共享数据通过 composable 层协调

### 权限控制
- 路由级：`router/guards.ts` 统一拦截，未授权跳转 403
- 按钮级：`v-permission` 指令控制显隐
- 逻辑级：`usePermission()` composable 判断权限
- 三种方式优先级：路由级 > 按钮级 > 逻辑级

## 核心业务规则

### 学期体系
- **本课程在每学年第二学期授课**，学期实体粒度 =「学年 + 学期」，`termId` 形如 `2025-2026-2`
- 空库学期由一次性交互式初始化创建；新增学年走 `POST /api/terms`，再显式切换为当前学期
- **全量数据按学期隔离**：课程资料、云盘文件、作业、代码提交与批阅、查重任务、关卡与闯关进度、徽章、问答记录、求助广场、教师团队、班级——均带学期字段
- **学生跨学年保留**：学号全局唯一，选课关系存 `term_enrollments` 表，而非在 `users` 上打学期标记
- **单一当前学期**：系统全局仅一个 `isCurrent` 学期，只有它可写；其余学期自动归档为**只读**，写操作返回 `code:4003`
- 教师 / 组长可通过右上角学期切换器「设为当前学期」推进学年；学生只能浏览自己有选课记录的学期
- **课程资料跨学年继承**：新学年开课后，组长在「课程资料」页点「从旧学年继承」，勾选往届文件夹 / 文件复制到当前学期
  - 勾中文件夹 = 连同其整棵子树（子文件夹 + 全部文件）一并继承；`fileIds` 用于额外挑零散文件
  - **复制而非引用**：新学年资料可独立增删改，并在向量库中生成带新 `term_id` 的独立切片，检索不串学年
  - **幂等**：同名文件夹复用、同名文件跳过，可分批多次执行
  - 作业、查重、闯关进度、徽章**不继承**（属学生个人学习数据）
- **后端实现**：`terms` / `term_enrollments` 表；`term_store.resolve_term_id()` 解析请求学期；`deps.get_term_id` 注入、`deps.term_write_guard` 拦截归档写操作
- **前端实现**：`stores/term.ts`（学期状态）+ `components/TermSwitcher`（三端布局右上角）+ `components/MaterialInheritDialog`（继承弹窗）；切换学期后 `router-view` 换 key 强制重挂载以重拉本学期数据

### 关卡系统
- **一关一题**：每关包含一道题目，题型为选择（choice）/ 判断（true-false）/ 代码（code），题目内容为课程相关
- 难度与分值：easy=10 分、medium=20 分、hard=30 分（挑战含 extreme）
- 评分方式：选择题、判断题由系统自动评分；代码题先由**批阅智能体**逐项评分，高置信自动定分、低置信或命中安全闸流转教师（见「代码题批阅智能体」）
- 基础关卡：线性递进，必须按顺序完成，适配零基础学生
- 隐藏挑战：**仅**完成全部基础关卡后解锁，面向高阶学生；含 extreme 极限难度
- 每关包含：题干、分步提示、代码模板（代码题）、提交入口、自动评测反馈
- 闯关即作业，不再设独立作业提交模块
- **后端实现**：基础关卡与挑战统一存于 `levels` 表，以 `type` 字段区分（`basic` / `challenge`）；`question` 字段以 JSON 存储与前端 `types/level.d.ts` 对齐；进度存 `level_progress` 表，联合唯一 `(userId, levelId)`

### 代码题批阅智能体
- **定位**：项目「元·智体」自指概念的落点之一——一个会调工具取证、会自评把握、会主动求助的批阅智能体
- **主循环**：感知（题干/评分要点/学生代码）→ 行动（4 个工具取证）→ 评判（LLM 逐项给分）→ 自评（置信度）→ 决策（安全闸）→ 落库，每步写入决策轨迹
- **工具集**（`grading_tools.py`，全部本地计算，不外发）：`fetch_rubric` 读关卡配置的评分要点 · `retrieve_rubric` 无要点时走 RAG 从课程资料兜底 · `static_check` 静态检查（Python 走 `ast.parse`，其余查括号/引号平衡、空函数体、TODO 残留、是否只有注释）· `template_diff` 与代码模板的差异度 · `peer_similarity` 同题同学期他人提交的最大相似度
- **不执行学生代码**：全链路无 `subprocess` / `exec` / `eval` / `compile`，仅静态分析 + LLM 审读（`check_grading_agent.py` 有源码扫描断言兜底）
- **安全闸压过模型**：确定性规则可否决 LLM，反之不行。命中任一红旗一律 `needs_review`——与模板差异 < `GRADING_TEMPLATE_DIFF_MIN`、同题雷同 ≥ `GRADING_PEER_SIMILARITY_MAX`（涉学术诚信，AI 永不定分）、语法解析失败但模型给高分、只有注释、评分要点与 RAG 双空
- **降级不给分**：LLM 不可用或 JSON 解析失败 → `ai_action="failed"`、`status` 保持 `pending`、`score` 为 NULL，**绝不静默给分**
- **定分权**：无红旗且 `confidence >= GRADING_AUTO_CONFIDENCE`（默认 0.75）才 `auto_graded`（`gradedBy=ai`）；教师一经评分即覆盖 `gradedBy=teacher`，`ai_*` 字段保留便于比对
- **闯关链路**：代码题提交即判 `correct=True`（不卡后续关卡解锁），`score` 先记 0，智能体评完回写 `LevelProgress.score`；教师改分走同一 `sync_progress_score`
- **评分要点存储**：`Level.question.rubric`（自由 JSON，后端零 schema 改动），组长在关卡配置页录入；留空则走 RAG 兜底且置信度封顶、不自动定分
- **后端实现**：`grading_agent.py`（主循环 + 安全闸 + 落库）/ `grading_judge.py`（Prompt 组装 + 容错 JSON 解析）/ `grading_tools.py`（工具集）；`code_submissions` 新增 `ai_score` / `ai_confidence` / `ai_action` / `ai_comment` / `ai_trace` / `ai_graded_at` / `graded_by` 七列（守卫式 `ALTER TABLE`，存量记录为 NULL）；`POST /api/grading/submissions/{id}/ai-review` 供教师手动重跑
- **前端实现**：`components/AiGradingPanel`（结论 + 置信度 + 红旗 + 逐项评分 + 决策轨迹时间线 + 一键采纳）、`components/RubricEditor`（评分要点录入）；批阅列表加智能体状态列便于优先处理流转项
- **配置**：`GRADING_AI_ENABLED`（总开关，关掉退回纯人工）/ `GRADING_AUTO_CONFIDENCE` / `GRADING_AGENT_TIMEOUT` / `GRADING_PEER_SIMILARITY_MAX` / `GRADING_TEMPLATE_DIFF_MIN`

### 每日巡检智能体
- **定位**：系统里唯一**不依赖任何点击就能行动**的 AI——每天自主巡一遍学情，发现异常后自己规划并执行动作，全过程留痕
- **自主触发**：`main.py` lifespan 起进程内调度任务，每 `PATROL_TICK_SECONDS`（300 秒）检查一次；本地时间过 `PATROL_DAILY_HOUR`（默认 02:00）且当天未占位即运行。占位 = `PatrolRun.slot="YYYY-MM-DD"` + 唯一约束 `(termId, slot)`，重启不重复、当天漏跑可补。只对当前可写学期运行
- **不会卡死/不会重试风暴**：启动时 `recover_on_startup()` 回收遗留 `running`；**运行期每次 tick 也回收**超过 `PATROL_RUN_TIMEOUT_MINUTES` 的 `running` 记录（进程被杀留下的残留不会永久挡住当天与手动巡检）。单次运行由 `asyncio.wait_for` 限时，超时按 `failed` 收尾并释放槽位；定时运行失败后当天允许补跑，但受 `PATROL_MAX_DAILY_ATTEMPTS`（默认 2）封顶——否则「失败即释放槽位」会让调度器每 5 分钟重跑一整天
- **并发模型**：巡检**在应用事件循环里 await 执行**（`run_patrol_async`），不再丢进线程池后另起 `asyncio.run`——同进程嵌套两个事件循环在 uvloop（Linux 上 `uvicorn[standard]` 默认安装）下不稳定。所有阻塞调用（SQLAlchemy 会话、Chroma 增删查、Embedding）一律 `asyncio.to_thread`，不阻塞在线的其他请求；`run_patrol_sync()` 仅供离线自检脚本使用。进程内 `_RUN_LOCK` 串行化「定时 + 手动」；启动脚本禁止多 worker，因此不需要分布式锁
- **向量库读写串行**：`vector_store` 用单个 `_INDEX_LOCK` 同时保护读与写。Chroma 是单文件 SQLite + HNSW，「删除/新增切片的同时有检索在读同一集合」在原生索引层不安全，最坏情况整个进程直接消失——巡检的 `ingest_knowledge` 会删+写，因此读也必须进锁
- **闯关事件表**：`level_attempts`（append-only）在 `submit_level` / `submit_challenge` 内追加，记录题型、对错、学生选项。**仅用于统计，不改变评分、解锁与进度语义**；空答案/空代码/未配置正确答案不记录。存量学期无事件时，扫描器退回 `completedAt` 估算并在 `metrics.source="legacy"` 标注
- **五类检测器**（确定性，阈值全走 `settings`）：`submit_rate_drop`（前 7 天 ≥50% 且近 7 天 ≤ 前值−30% 且 ≤ 前值×0.5，danger，标题直接生成「第 3 关 提交率从 80% 掉到 30%」）· `low_submit_rate`（近 7 天 <30% 且为 ≥3 名学生的当前关卡，与下滑同班同关时抑制）· `attempt_spike`（参与 ≥3 人且人均尝试 ≥3.0，或已判分 ≥5 且错误率 ≥60%，带选项分布与正确答案）· `low_score_rate`（已判分代码提交 ≥5 份且 ≥50% 低于满分 60%，带共性评语）· `risk_students`（近 7 天零尝试且基础关完成率 <40%）
- **动作目录**：`alert_teacher`（按 `TeamMember.classIds` 找任课教师，找不到回落组长）· `ingest_knowledge`（**确定性模板**拼摘要入向量库，按 `file_id="patrol:{term}:{level}"` 覆盖写，幂等）· `push_material`（本地检索 Top-3 资料推给该班滞后学生，封顶 `PATROL_PUSH_MAX_STUDENTS`）· `observe`
- **模型只提案**：LLM 只看聚合指标，**姓名/学号/代码不进提示词**，异常以 `f1..fn` 合成引用；越界动作、未知引用、空理由、重复项、超 `PATROL_MAX_ACTIONS` 一律逐条拒绝并写入 trace
- **确定性下限**：每个 `danger` 异常至少产生一个 `alert_teacher`，模型漏掉则强制补齐（补齐项不占动作上限）；与批阅智能体同一哲学——规则能否决模型，反之不行
- **降级**：`PATROL_LLM_ENABLED=false` / 超时 / 解析失败 → `rule_plan()` 规则映射，`planner="rule"`；**巡检本身不因 LLM 失败而失败**
- **记忆**：最近 `PATROL_MEMORY_RUNS` 次运行压缩进规划上下文；同一 `(异常指纹, 动作类型)` 在 `PATROL_ACTION_COOLDOWN_HOURS`（72h）内只执行一次，重复标记 `skipped` 并写明理由；通知按 `(收件人, 指纹, 时间)` 查询去重
- **权限与隐私**：`/api/patrol/*` 路由内显式校验 teacher/leader；教师手动巡检只扫描所辖班级，跨班运行的 trace 对非触发者脱敏（`traceRedacted`）；通知仅本人可见
- **后端实现**：`patrol_agent.py`（主循环）/ `patrol_planner.py`（提示词 + 校验 + 规则兜底 + 下限）/ `patrol_scan.py`（快照加载）/ `patrol_detect.py`（五类检测器）/ `patrol_tools.py`（工具）/ `patrol_store.py`（运行与记忆）/ `patrol_notice_store.py`（通知读写）/ `patrol_scheduler.py`（调度 + 恢复）；表 `patrol_runs` / `patrol_findings` / `patrol_actions` / `patrol_notices`
- **前端实现**：`views/teacher/patrol/index.vue`（立即巡检 + 仅预览 + 运行列表 + 5 秒轮询）、`detail.vue`（异常 + 动作 + 决策日志 + 原始 trace）、`components/PatrolStatusBar`（状态条）、`components/PatrolPreviewDialog`（只读异常预览）、`components/PatrolDecisionLog`（时间线，**被拒绝与被冷却跳过的动作同样展示**）、`components/NoticeBell`（三端通知铃）
- **配置**：`PATROL_ENABLED` / `PATROL_DAILY_HOUR=2` / `PATROL_TICK_SECONDS=300` / `PATROL_LOOKBACK_DAYS=7` / `PATROL_DROP_ABS=0.30` / `PATROL_DROP_RATIO=0.50` / `PATROL_DROP_PREV_MIN=0.50` / `PATROL_ATTEMPT_SPIKE=3.0` / `PATROL_ERROR_RATE=0.60` / `PATROL_LOW_SCORE_RATE=0.60` / `PATROL_MIN_SAMPLES=5` / `PATROL_RISK_PROGRESS=0.40` / `PATROL_MAX_ACTIONS=6` / `PATROL_MAX_FINDINGS=20` / `PATROL_PUSH_MAX_STUDENTS=20` / `PATROL_ACTION_COOLDOWN_HOURS=72` / `PATROL_MEMORY_RUNS=5` / `PATROL_AGENT_TIMEOUT=60` / `PATROL_LLM_ENABLED=true` / `PATROL_RUN_TIMEOUT_MINUTES=30` / `PATROL_MAX_DAILY_ATTEMPTS=2`
- **自检**：`python -m scripts.check_patrol_agent`（离线：检测器/规划器/安全下限/源码禁项）· `python -m scripts.check_patrol_e2e`（临时数据目录跑完整链路 + 冷却记忆）

### 账号管理
- **学生账号**：由任课老师通过 Excel 批量创建，**学号即登录用户名**；可下载模板、预览校验、批量导入；初始密码默认 `123456`
- **教师账号**：由课程组长创建（姓名、账号、邮箱、负责班级、初始密码）
- 密码以 bcrypt 哈希存储，JWT 无状态认证（7 天有效期）
- **后端实现**：学生/教师/组长统一存于 `users` 表，以 `role` 字段区分；`to_dict()` 输出时剔除 `passwordHash`
- **学期关系**：学生账号跨学年保留，选课关系另存 `term_enrollments`；批量导入时自动为当前学期建立选课记录（`/api/teacher/students/batch`）

### 游戏化激励
- 徽章系统：完成特定成就解锁（首关通过、连续提交、挑战通关等）
- **自动点亮**：`services/badge_service.py` 按学期内的 `level_progress` / `level_attempts` / `qa_records` 实时判定 12 个成就条件，成立即幂等写入 `user_badges`。触发点：基础关卡/挑战提交成功、代码题批阅回写分数、课堂小助手提问落库、学生打开徽章中心（补发历史数据，归档学期只读不写）。判定失败只记日志，不影响提交主链路；提交响应额外返回 `unlockedBadges`，前端提示新解锁徽章
- 条件口径：b-11「10 分钟内完成」= 最早尝试到完成 ≤10 分钟（无事件记录时退化为首次即通过）；b-12「90 分以上」按 `score/maxScore ≥ 90%` 折算，覆盖本学期全部启用关卡
- 教师仍可通过 `POST/DELETE /api/gamification/students/{id}/badges/{badgeId}` 手动授予/撤销
- 排行榜：分基础/挑战双榜，保护弱基础学生自尊；后端实时聚合
- 特权奖励：高阶学生解锁专属功能（自定义主题、高级代码模板等）
- **后端实现**：`badges` / `user_badges` 表；排行榜 `GET /api/gamification/rankings` 实时聚合

### 查重模块
- 维度：按「学生 + 任务」展示，含与当前学生重复的对方学生列表及双方代码，支持代码对比
- 教师视角：查看相似度报告、确认（confirmed）/ 驳回（dismissed）标记
- 学生不可查看查重结果
- **后端实现**：`plagiarism_tasks`（按学生+任务）+ `plagiarism_pairs`（重复对）双表；`GET /api/plagiarism/records` 列表 / `:id` 详情 / `PUT :id/status` 状态更新

### 课堂小助手（RAG 答疑）
- 学生提问 → 本地向量检索匹配 → 自动回答 / 流转教师
- 基础重复问题自动拦截（目标 80%+）
- 教师处理流转问题（forwarded），解答后标记 resolved；组长可维护知识库内容
- **后端实现**（与契约路径不同，以代码为准）：
  - `POST /api/qa/ask` 非流式问答，返回 `{answer, sources}`（含引用溯源）
  - `POST /api/qa/ask/stream` SSE 流式问答，事件序列 `sources → token(多次) → done`
  - `POST /api/knowledge/ingest` 上传 PDF/DOCX/PPTX/XLSX/XLS/HTML/TXT 课件 → 解析切片 → 入 ChromaDB（支持同步/后台异步）
  - RAG 链路：`vector_store.similarity_search`(top_k=5) → 构造 Prompt（严格基于资料，禁止编造）→ 调 LLM
  - System Prompt 强制仅依据参考资料作答，资料不足时明确拒答，回答用 `[来源N]` 标注引用
  - 问答记录存 `qa_records` 表
  - 教师流转处理：`GET /api/qa/history`、`GET /api/qa/forwarded`、`PUT /api/qa/questions/{id}/resolve`
- 检索按学期过滤：切片元数据带 `term_id`，`term_id=""` 视为全局切片（对所有学期可见）

### 求助广场（学生互助）
- 学生发布问题 → 其他学生回答 → 提问者采纳，回答者互助积分 +1
- 问题状态：open / resolved
- **后端实现**：`plaza_questions` / `plaza_answers` 表；`/api/plaza/*` 提供 问题 CRUD、回答、采纳（积分）接口
- ⚠️ 此功能契约文档未定义，待补充

### 学情看板（教师/组长）
- 全班进度总览、落后学生风险预警、各关卡提交率统计
- 教师查看所辖班级；组长查看全部班级（跨班级统计模块已移除，不提供跨班横向对比页）
- **后端实现**：`/api/dashboard/{overview,class-progress,risk-students,submit-stats}`，均支持 `classId` 过滤
- **班级口径**：`GET /api/course/classes` 与看板只列出**本学期有在读学生**的班级（往届班级、清空后的历史班级、迁移遗留脏数据都不出现）；班级名按「文字 + 数字」自然序排列（`软件2班` 在 `软件10班` 前，见 `app/core/class_sort.py`）

### 课程资料管理（组长独有）
- 上传教材、课件、作业题库（PDF / DOCX / PPTX / XLSX / XLS / HTML / TXT），支持嵌套文件夹与整目录上传
- 配置关卡内容与评分标准（单个新建 + Excel 批量导入）
- 创建教师账号、管理教师团队（分配班级、启用/停用）
- 新学年可从往届**选择性继承**资料（见「学期体系」）
- **后端实现**：`/api/course/materials/*`（本地资料树 + 自动向量化 + `inherit` 继承）、`/api/course/files/*`（云盘式，手动入库）、`/api/course/level-configs`（关卡配置，含 `batch`）、`/api/course/team`（教师团队）、`/api/course/classes`（班级列表）、`/api/course/info`（课程信息）
- ⚠️ 本地资料树（`material_*` 表）与云盘（`CourseFile`）为两套并行体系，后续需收敛为一套

### 资料入库链路（格式嗅探）
- **按内容判格式，不看扩展名**：`document_processor.sniff_format()` 读文件头 4KB 判定真实格式，再派发给 `doc_parsers.py` 对应解析器。教务系统导出的 `.doc` / `.xls` 大量是 HTML 或改名文件，按扩展名派发必然解析失败
  - 判别依据：`%PDF` → pdf；`PK\x03\x04` → 读 zip 内条目区分 docx（`word/document.xml`）/ xlsx（`xl/workbook.xml`）/ pptx（`ppt/presentation.xml`）；OLE2 签名 → 按扩展名细分 `xls`/`doc`/`ppt`；头部出现 `<!doctype html` / `<html` / `<table` 等 → html；`{\rtf` → rtf；其余可解码为文本 → text
  - HTML 判定在 4KB 内**搜索**而非前缀匹配（部分导出文件前面多一个 `UTF-8` 字面量前缀）
  - 文本解码链 `utf-8-sig → gb18030 → latin-1(errors=ignore)`，教务系统的 GBK 文件不乱码
- **白名单唯一来源**：`settings.SUPPORTED_EXTENSIONS`（config.py）既是「可上传」也是「可入库」的基准，`material.py` 与 `file.py` 一律引用它。历史上两处各自维护导致 `.doc/.xls` 上传成功却提示「不支持入库」，**禁止再复制一份**
- **表格类**：每个工作表先发一条「【表名】」标题块，再逐行用 ` | ` 拼接非空单元格；单表最多索引 `settings.SHEET_MAX_ROWS`（默认 2000）行，超出时追加截断说明
- **真 OLE2 `.doc` / `.ppt` 不解析**：纯 Python 无可靠方案，LibreOffice 是 ~400MB 系统依赖，代价不成比例。改为抛出「请在 Word 中另存为 .docx 后重新上传」的可操作提示，**不静默跳过**
- **降级**：解析依赖在函数内延迟 import，缺装时报「缺少解析依赖：…请先 pip install -r requirements.txt」，文件仍可下载、接口不 500；解析失败只影响该文件的入库状态，不影响其他格式
- **自检**：`python -m scripts.check_document_parsers`（只读，不碰 DB）—— 校验依赖、各格式嗅探与解析、真 OLE2 报错文案，并扫描 `data/uploads/` 下真实文件
- **存量补齐**：已上传未入库的文件用课程资料页的「重新入库」按钮即可，**不必重新上传**

### 评测体系（三个智能体各一套离线评测）
> 评测不是「跑一遍看看」，而是有标注集、有指标定义、有复现命令、**写明局限**的资产。所有评测产物随代码版本化（`backend/eval/`），报告落 [docs/eval-report.md](docs/eval-report.md)。

- **`eval_patrol.py` —— 检测器混淆矩阵**：9 个**人工标注**的合成学期快照（含「健康数据应零异常」「提交率 0.8→0.6 不该报」这类反例），逐场景比对检出集合与标注集合，输出 5 类检测器各自的 TP/FP/FN 与微平均精确率/召回率。**整场判定与标注不一致即退出码 1**，可直接进 CI。阈值全部从 `settings` 读，报告里同时打印当次阈值
- **`eval_rag.py` —— 检索命中率**：语料 `backend/eval/corpus/`（4 篇课程文档 → 8 个切片），标注集 `backend/eval/rag_golden.json`（16 条可答 + 4 条无答）。指标：Top-1 / Top-3 / MRR / 关键词命中率，**并给出 Top-1 随机基线（1/文档数）**——没有基线的命中率无法说明检索有用；无答 4 条比对「检索最高分是否显著低于可答集」以验证拒答判据。为不污染生产库，评测在 `tempfile` 临时目录建独立 Chroma 集合，跑完即弃
- **`eval_grading.py` —— 与教师复核的一致性**：取库中**已同时具备 `aiScore` 与教师 `score`** 的提交，算归一化 MAE、完全一致率、误差 ≤10% 占比、自动定分被教师改动的比例（自动定分错误率）。`init_db()` 先建表并执行守卫式迁移，否则空库/旧库会因缺 `ai_*` 列报错
- **`eval_report.py` —— 汇总**：依次跑三者并写 `docs/eval-report.md`；**RAG 放最后**，因为它会改写 `settings.CHROMA_DIR` / 集合名。报告必须包含「这些数字不证明什么」与「如何让这些数字持续可信」两节，如实说明：批阅对照样本天然偏向 AI 出错的提交（MAE 是上限而非均值）、检索跑的是本地 n-gram 降级后端（效果下限）、巡检标注集是合成快照（不代表真实课堂分布）
- **数据来源标注**：若批阅样本全部来自 `scripts.seed_demo`（`demo-` 前缀），报告须显式标注来源，**不得把演示数据说成真实教学数据**
- **演示链路**：`scripts/seed_demo.py` 幂等播种两班 40 名学生与刻意构造的学情，播完直接打印巡检检测器在这批数据上的判定（预期 4 条：提交率下滑 / 尝试尖峰 / 代码低分率 / 落后学生），让「自主」在 5 分钟内看得见；`--reset` 只删 `demo-` 前缀数据，不碰真实数据。演示流程见 [docs/demo-guide.md](docs/demo-guide.md)
- **CI**：[.github/workflows/ci.yml](.github/workflows/ci.yml) 跑 `compileall` + `unittest discover` + `eval_patrol` + `eval_rag` + 前端 `type-check`（ESLint/Stylelint 因存量问题暂不设卡）。仓库主站为 Gitee，需 Gitee Go 或 GitHub 镜像才会自动执行——**本地命令通过即等同 CI 通过**
- **测试基线**：`backend/tests` 为可导入包（`__init__.py`），`python -m unittest discover -s tests -t .` 共 59 个用例；`tests/test_via_proxy.py` 是需人工设环境变量的联网脚本，**不含任何硬编码密钥**，缺变量时直接退出码 1 而不发请求

## Git 规范

### 分支策略
```
master                  # 主分支，稳定可发布
├── develop             # 开发集成分支
│   ├── feat/xxx        # 功能开发
│   ├── fix/xxx         # 缺陷修复
│   ├── refactor/xxx    # 重构
│   └── chore/xxx       # 杂项（配置、依赖更新等）
└── release/vX.Y.Z      # 发版分支
```

### Commit Message
遵循 Conventional Commits，由 Commitlint + Husky 强制校验：
```
<type>(<scope>): <subject>

type: feat | fix | docs | style | refactor | perf | test | build | ci | chore | revert
scope: level | gamification | plagiarism | rag | dashboard | course | auth | mock | api | layout | style | ...

示例：
feat(level): 添加基础关卡进度展示组件
fix(plagiarism): 修复相似度排序逻辑错误
feat(leader): 添加课程资料上传页面
refactor(api): 统一响应类型定义抽离至 api/types.ts
```

### 分支保护
- `master` / `develop` 禁止直接 push，必须 PR + Review
- PR 须通过 CI（lint + type-check + test）方可合并

## 硬性约束（不可违反）

1. **零数据外发**：禁止将学生代码、作业、学情数据上传任何外部服务。LLM 调用仅限本地 Ollama 或受信任的网关（东软 ai-gateway），且仅传输课程答疑上下文，不传输学生隐私数据
2. **密钥不入库**：`backend/.env`（含 `LLM_API_KEY` / `JWT_SECRET`）禁止提交至 git，须加入 `.gitignore` 并提供 `.env.example` 模板
3. **角色分层**：所有功能须兼顾高阶/弱基础学生两端，不可只侧重单一群体
4. **自指概念**：顶层设计、文案、模块命名贴合「元·智体 = 管理智能体开发的智能体」
5. **P0 不可裁剪**：作业查重、基础关卡、隐藏挑战、课堂小助手（RAG）为 P0 强制交付
6. **契约由代码生成**：`docs/api-contract.md` 由 `python -m scripts.gen_api_contract` 从 OpenAPI 生成，改路由后必须重新生成并随代码提交；**禁止手工编辑**，也禁止让契约与实现长期偏离
7. **设计令牌唯一来源**：颜色、间距、圆角必须引用 `variables.scss`，禁止硬编码
8. **API 层唯一入口**：前端禁止在 `src/api/` 之外直接调用 Axios；后端路由统一返回 `APIResponse`

## 禁止输出

- ❌ 依赖云端上传学生数据的方案或代码
- ❌ 硬编码 LLM API Key / JWT 密钥 / 数据库路径到源码
- ❌ 提交 `.env` 文件至版本控制
- ❌ 无分层设计、仅适配单一水平学生的功能
- ❌ 裁剪 P0 模块或降低 Sprint 交付范围
- ❌ 脱离「元·智体自指」核心概念的设计
- ❌ 违反数据隐私红线的任何方案
- ❌ 引入未经评估的第三方依赖
- ❌ 硬编码颜色/间距值，不使用设计令牌
- ❌ 在前端 API 层之外直接调用 Axios
- ❌ 后端路由裸返回 dict（必须走 `APIResponse`）

## 变更记录

| 日期 | 变更说明 |
|------|---------|
| 2026-11-30 | 修复**学生完成关卡后徽章不点亮**：原实现只有教师手动「授予」会写 `user_badges`，12 个成就条件从未被判定。新增 `services/badge_service.py`（`evaluate_badges`）：按学期内 `level_progress` / `level_attempts` / `qa_records` 实时判定，幂等写入并返回本次新解锁徽章；接入四个触发点——基础关卡与隐藏挑战提交成功（响应新增 `unlockedBadges`，前端提交后提示）、代码题批阅回写分数（`sync_progress_score`，覆盖「满分」等异步成就）、课堂小助手提问落库（「勤学好问」）、读取徽章中心时补判（补发存量学生成就，归档学期只读不写）。判定异常只记日志、不阻断闯关提交。b-11 以「最早尝试→完成 ≤10 分钟」为准（无事件记录时退化为首次即通过），b-12 的「90 分」按得分率折算。新增 `tests/test_badges.py` 5 个用例，`unittest discover` 共 64 个用例全通过 |
| 2026-10-28 | 竞赛材料收尾（同日续）：① **契约改由代码生成**——新增 `backend/scripts/gen_api_contract.py`，从 `app.openapi()` 生成 [docs/api-contract.md](docs/api-contract.md)（统一响应信封与错误码、认证与权限边界、`X-Term-Id`、分页约定，再按 14 个业务域列出 96 条路径的参数与请求体），OpenAPI 表达不了的约定走 `NOTES` 字典补充；CLAUDE.md 的「已知差异」表与硬性约束第 6 条同步改为「契约由代码生成、禁止手改」；② **检索评测不再冒充远程结果**——`eval_rag --remote` 原先在网关连不上时由 `vector_store` 静默降级到本地哈希向量，数字与本地跑一模一样；现加连通性探针，降级时打印 `!!` 警告与原因、表头注明「实跑=本地哈希」并以退出码 1 结束（本机实测网关不可达，故网关侧数字仍待在有网环境补跑）；③ **方案 docx 补离线评测一节**——第 4 章新增 4.7（三个智能体各一套标注集与指标，写明「MAE 是上限」「检索跑本地向量属效果下限」「巡检标注集是合成快照」三条口径），4.8 小结顺延，目录/封面/图 3-1 同步 96 路径 / 22 服务模块 / 29 张表；页数从 21 页压回 20 页内（413cm → 401cm），builder 另修一处渲染缺陷——正文、表题与单元格里的反引号原样落盘，Word 中露出 81 处 Markdown 记号，现统一转成等宽小一号字体；④ **巡检页补前端单元测试**——决策日志与轮询的硬规则抽成 `PatrolDecisionLog/logic.ts` 与 `views/teacher/patrol/logic.ts` 两个纯函数模块，用 Node 内置 `--test` + 类型擦除直接跑 TypeScript（**不引 vitest / jsdom**），3 个用例覆盖「三种运行中来源」「被拒绝与被冷却跳过的动作必须展示」「跳过 ≠ 失败、规则兜底 ≠ 大模型」，CI 前端任务因此升到 Node 24 并加跑 `npm run test:unit` |
| 2026-10-28 | 补齐竞赛评审最看重的三件事：① **离线评测体系**——新增 `scripts/eval_patrol.py`（9 个人工标注场景，逐检测器 TP/FP/FN + 微平均 P/R，判定不一致即退出码 1）· `eval_rag.py`（4 篇语料 → 8 切片、16 可答 + 4 无答标注集，Top-1/Top-3/MRR/关键词命中率并给出随机基线，在临时 Chroma 目录跑完即弃）· `eval_grading.py`（AI 分与教师分对照的归一化 MAE / 完全一致率 / 误差 ≤10% 占比 / 自动定分错误率，入口先 `init_db()` 补守卫式迁移）· `eval_report.py`（汇总为 [docs/eval-report.md](docs/eval-report.md)，含「这些数字不证明什么」与「如何持续可信」两节）；当前值：批阅 MAE 0.108 / 误差≤10% 62.5% / 自动定分错误率 15.4%，检索 Top-1 87.5%（基线 25%）/ Top-3 100% / MRR 0.938，巡检 9/9 整场一致、微平均 P=R=100%；② **一键演示链路**——`scripts/seed_demo.py` + `scripts/demo_data.py` 幂等播入两班 40 人、5 个基础关 + 3 个隐藏挑战，学情刻意构造为「提交率 0.8→0.3、6 人卡第 4 关人均 3.0 次尝试、6/7 份代码题低分、2 人落后」，播完直接打印检测器判定（预期 4 条异常），`--reset` 只清 `demo-` 前缀数据；配套 [docs/demo-guide.md](docs/demo-guide.md) 五分钟答辩演示脚本；③ **工程基础设施**——`README.md` 重写（三个智能体 / 评测结果 / 五分钟演示 / 隐私边界），新增 [.github/workflows/ci.yml](.github/workflows/ci.yml)（编译 + 单元测试 + 两组离线评测 + 前端 type-check），修 4 处测试基础设施缺陷：`tests/__init__.py` 使 `unittest discover` 可用、`test_via_proxy.py` 由「导入即发真实请求且硬编码网关 token」改为需显式设置 `AI_TOKEN` 的手动脚本、`test_api_integration.py` 子进程输出强制 UTF-8 修 Windows GBK 解码失败、`acceptance_scenario.py` 临时目录 `ignore_cleanup_errors` 修 WinError 32 并把「组长入库应成功、教师应被拒」的陈旧断言纠正。**OpenAPI 路径共 96 条；`unittest discover` 59 个用例全通过** |
| 2026-10-26 | 修复**加入巡检后服务会自行崩溃/卡死**（重启即恢复）。四处根因与改动：① **嵌套事件循环**——原调度器把 `run_if_due` 丢进线程池，内部再 `asyncio.run(_run(...))`；Linux 上 `uvicorn[standard]` 装的是 uvloop，同进程两套事件循环不稳定。改为 `run_patrol_async` **在应用事件循环内 await**，阻塞调用（DB 会话 / Chroma 增删查 / Embedding）统一 `asyncio.to_thread`，`asyncio.run` 只留给离线自检脚本；② **向量库读未加锁**——`ingest_knowledge` 在事件循环线程上同步删+写 Chroma，同时 RAG 检索在无锁读取同一集合；Chroma 是单文件 SQLite + HNSW，读写交错最坏会让进程直接消失（无需 Python 异常、无 traceback）。改为单个 `_INDEX_LOCK` **读写统一串行**，删除/新增移出事件循环；③ **卡死无法自愈**——原设计只在启动时回收 `running`，一条被杀进程留下的记录会永久挡住当天调度与手动巡检。改为每次 tick 也回收超 `PATROL_RUN_TIMEOUT_MINUTES` 的记录，单次运行 `asyncio.wait_for` 限时并在超时后按失败收尾；④ **重试风暴**——失败路径释放当天槽位后调度器每 5 分钟重跑一次直到当天结束。新增 `PATROL_MAX_DAILY_ATTEMPTS=2` 封顶。新增配置 `PATROL_RUN_TIMEOUT_MINUTES` / `PATROL_MAX_DAILY_ATTEMPTS`，同步补 `.env.example`
| 2026-10-22 | 班级列表口径与排序：① `GET /api/course/classes` 只返回**本学期有在读学生**的班级（按 `term_enrollments` 关联 `users` 过滤），往届授课班级、清空后的历史班级与跨学期脏数据不再出现在任何班级选择器；② 班级名改为「文字 + 数字」自然序（`app/core/class_sort.py`，`软件2班` 在 `软件10班` 前），教师团队、学生管理、学情看板的班级顺序一致；③ 编辑教师时只回填本学期可选班级，避免提交往届 `classId` 被 `4004` 拒绝 |
| 2026-10-21 | 全量并发与多账号优化：① **多账号同时登录**——`utils/storage.ts` 改为账号池（localStorage，按 userId 存 token/user）+ 标签页级当前账号与学期（sessionStorage），新增 `components/AccountSwitcher`（三端右上角，一键切换 / 新标签页登录 / 退出当前账号），旧单账号数据自动迁移；请求拦截器只对 GET/HEAD 去重且 key 含查询参数，业务码 `4010` 与 HTTP 401 统一只清当前标签页账号；② **后端并发**——鉴权查询移入独立线程池（`AUTH_THREADS`），SQLite 增加可配 busy_timeout / 页缓存 / 连接池（`SQLITE_*` / `DB_*`）与 LIFO 复用，ChromaDB 初始化与写操作加锁、向量计算与 `add/query` 走 `asyncio.to_thread`，闯关进度改为 SAVEPOINT get-or-create + SQL 原子自增/取最大分（答错不能回退 completed），代码提交 ID 改 UUID，批阅按 submission 分段非阻塞锁，批量导入按学期 `KeyedLock` + 批量预取 + 默认密码哈希复用，查重并发数可配（`PLAGIARISM_MAX_CONCURRENCY`），看板消除 N+1；③ 新增 `scripts/check_concurrency.py`（并发登录 / 并发读取 / 双击提交 / 对错竞态 / 并发批量导入）。**OpenAPI 路径仍为 94 条** |
| 2026-10-20 | 修复教师团队与学生管理遗留问题：① 教师团队支持**编辑**（姓名 / 邮箱 / 负责班级 / 状态 / 重置密码），`PUT /api/course/team/{userId}` 以 `ClassInfo` 反查班名、同步 `users` 表的姓名 / 状态 / 主班级 / 密码，组长账号禁止停用；② 团队卡片**学生数改为实时聚合**（按 `TermEnrollment` 分班统计，教师取所负责班级去重求和、组长取全学期），不再显示建号时的 0；③ 学生列表新增**班级 / 风险等级筛选**（班级走接口并受教师所辖班级约束，风险等级前端过滤）；④ 学生管理、教师团队、关卡配置、查重结果新增**多选批量操作**（批量移除学生 / 批量启停教师 / 批量启停删关卡 / 批量确认或驳回查重），新增 `POST /api/teacher/students/batch-delete`、`POST /api/course/team/batch-status`，逐条执行并汇总成功与失败数。**OpenAPI 路径共 94 条** |
| 2026-10-19 | 新增**每日巡检智能体**：`patrol_agent.py` / `patrol_planner.py` / `patrol_scan.py` / `patrol_tools.py` / `patrol_store.py` / `patrol_scheduler.py` 六模块实现「自主触发 → 只读扫描 → 五类确定性检测 → 记忆 → LLM 规划（规则兜底）→ 确定性下限 → 工具执行 → 决策日志落库」闭环；`main.py` lifespan 起进程内每日调度（默认 02:00，`slot` 唯一约束保证当天幂等，启动时恢复中断运行）；新增 append-only 的 `level_attempts` 事件表（**仅统计用，不改评分/解锁语义**），使「提交率从 80% 掉到 30%」与「高频错误选项」可被检出；新增 `patrol_runs` / `patrol_findings` / `patrol_actions` / `patrol_notices` 四表与 `POST /api/patrol/run`、`GET /api/patrol/{runs,runs/{id},status,notices}`、`PUT /api/patrol/notices/{id}/read`；动作目录 `alert_teacher` / `ingest_knowledge` / `push_material` / `observe`，72 小时冷却记忆与通知去重；LLM 只见聚合指标（姓名/学号/代码不外发），`danger` 异常强制补教师预警；前端新增 `/teacher/patrol` 列表与详情页、`PatrolDecisionLog` 决策日志时间线、三端 `NoticeBell` 通知铃；新增 19 项 `PATROL_*` 配置与自检脚本 `check_patrol_agent.py` / `check_patrol_e2e.py`。**OpenAPI 路径共 92 条** |
| 2026-09-30 | 修复**课程资料 `.doc` / `.xls` 上传成功却不入库**。根因两层：① 上传白名单（`MATERIAL_ALLOWED_EXTENSIONS`）含 `.doc/.xls`，入库白名单（`SUPPORTED_EXTENSIONS`）只有 `{pdf,docx,pptx}`，文件在 `material_rag.index_file` 即被判 `skipped`；② 按扩展名派发解析器本身不成立——实测教务系统导出的那份 `.doc` 字节头是 `UTF-8<!doctype html>`（实为 HTML），真 OLE2 的是那份 `.xls`。改动：新增 `services/doc_parsers.py`（PDF/DOCX/PPTX/XLSX/XLS/HTML/TXT 全部解析，统一返回 `[{text,page}]`；DOCX 补读表格；HTML 用标准库 `html.parser`，表格转 ` \| `；XLSX/XLS 逐表出「【表名】」标题块 + 逐行拼接，单表封顶 `SHEET_MAX_ROWS`）；`document_processor` 新增 `sniff_format()` **按文件头 4KB 嗅探真实格式**再派发（不再看扩展名），解码链 `utf-8-sig → gb18030 → latin-1`；`SUPPORTED_EXTENSIONS` 扩为 12 类并成为**唯一白名单来源**（`material.py` / `file.py` 直接引用，删掉各自的副本）；真 OLE2 `.doc/.ppt` 不引 LibreOffice，改为抛「请另存为 .docx 后重新上传」的可操作提示而非静默跳过；新增依赖 `openpyxl` / `xlrd`（纯 Python、无本地编译、本地计算不外发）；前端「重新入库」结果改展示后端真实 `msg`（原先统一成「请检查知识库服务」会把格式问题误报为服务问题）。**存量文件用「重新入库」按钮补齐即可，无需重新上传。** 新增自检脚本 `scripts/check_document_parsers.py` |
| 2026-09-29 | 新增**代码题批阅智能体**：`grading_agent.py` / `grading_judge.py` / `grading_tools.py` 三模块实现「感知→工具取证→LLM 逐项评判→自评置信度→安全闸决策→落库」闭环；确定性安全闸可否决模型（模板未改动、同题雷同、语法矛盾、只有注释、评分要点缺失一律流转教师），LLM 不可用时 `ai_action=failed` 且不给分；`code_submissions` 加 7 个 `ai_*` / `graded_by` 列（守卫式迁移）；新增 `POST /api/grading/submissions/{id}/ai-review`、`AiGradingPanel` 决策轨迹面板、`RubricEditor` 评分要点录入、5 项 `GRADING_*` 配置。**行为变更**：代码题提交不再按「长度 > 20 即满分」假评分，改为先记 0 分并由智能体回写 `LevelProgress.score`；`submit_challenge` 同步修复（原为 `len(code) > 50` 满分，且选择/判断挑战恒判错） |
| 2026-09-17 | 新增**学期体系**：预置 `2025-2026-2` / `2026-2027-2` 两个学期，全部业务数据按「学年+学期」隔离（`X-Term-Id` 请求头 + `terms`/`term_enrollments` 表）；新增学期管理路由 `term.py` 与错误码 `4003`（归档学期只读）；课程资料支持跨学年**选择性继承**（`POST /api/course/materials/inherit`，复制而非引用、幂等可分批）+ 前端 `stores/term.ts` / `TermSwitcher` / `MaterialInheritDialog`；订正「已知差异」表——学生批量管理、代码题批阅、关卡配置新建/批量、教师团队新增等接口均已实现 |
| 2026-07-06 | 同步后端实现现状：阶段改为「前后端联调」（`VITE_USE_MOCK=false`，前端 proxy → 后端 8000）；新增后端技术栈表（FastAPI/SQLAlchemy2.0/SQLite/ChromaDB/bcrypt/JWT/openai SDK/文档解析）、后端目录结构、后端命令、联调启动顺序、后端编码规范；统一响应字段订正为 `{code,data,msg}` 并列出业务错误码；新增「已知差异」表（课堂小助手路径/student 管理/grading 批阅待补全等）；补充求助广场、知识库入库、SSE 流式问答业务规则；硬性约束新增「密钥不入库」「契约对齐」 |
| 2026-07-03 | ESLint 迁移至 flat config（`eslint.config.js`，ESLint 9+ 弃用 `.eslintrc`）：组合 `@eslint/js` + `typescript-eslint` + `eslint-plugin-vue`(flat/essential) + `eslint-plugin-prettier/recommended`；TS/Vue 关闭 `no-undef`（TS 已覆盖）；`npm run lint` 去除 `--ext` |
| 2026-06-26 | 同步现状：技术栈版本（Vue3.5/TS6/Vite8/EP2.14/Pinia3/Router4.6/ECharts6）、Mock 改为 vite-plugin-mock + Mock.js、新增 xlsx；关卡改为一关一题（选择/判断/代码，10/20/30 分）；新增代码题批阅(grading)与学生管理(student)模块；学生账号由任课老师 Excel 批量创建（学号即用户名）、教师账号由组长创建；查重改为仅代码题>60%；RAG 改名课堂小助手；移除作业提交模块与跨班级统计；目录结构与 types/mock/api 同步 |
| 2026-06-24 | 初始版本：企业级项目上下文、前端先行规范、三角色体系、视觉风格、API 层设计、编码规范、业务规则 |
