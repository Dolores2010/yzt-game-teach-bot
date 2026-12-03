# 元·智体（Meta-Agent）

> 面向高校《智能体应用开发》课程的游戏化分级教学系统——**一个管理智能体开发的智能体**。

系统把"智能体"从课本概念变成课程里真实运转的三个角色：**批阅智能体**看学生的代码并给出可解释的评分，**巡检智能体**每天自己巡一遍学情并决定要不要行动，**课堂小助手**基于课程资料作答且拒绝编造。它们的行为都可复盘、可评测、可离线重跑。

全部数据留在校内：SQLite + 本地 ChromaDB + 本地文件，学生代码与学情数据不出校。

---

## 三个智能体

### 1. 代码题批阅智能体

学生交代码 → 智能体取证 → 逐项评分 → 自评置信度 → 安全闸决策 → 落库。

- **会调工具取证**：读评分要点（`fetch_rubric`）、无要点时从课程资料检索兜底（`retrieve_rubric`）、静态检查（`static_check`）、与模板比对（`template_diff`）、查同题雷同（`peer_similarity`）
- **从不执行学生代码**：全链路无 `subprocess` / `exec` / `eval`，只有静态分析与模型审读
- **规则能否决模型**：与模板差异过小、同题高度雷同、语法解析失败却给高分、只有注释——命中任一即流转教师，AI 永不定分
- **降级不给分**：模型不可用或解析失败 → `failed`、分数留空，绝不静默给 0
- **决策可查**：教师端面板展示结论、置信度、红旗、逐项评分与完整决策轨迹

### 2. 每日巡检智能体

系统里唯一**不依赖任何点击就能行动**的 AI：每天自主巡学情 → 检测异常 → 规划动作 → 执行 → 留痕。

- **自主触发**：进程内调度器按日运行，`(学期, 日期)` 唯一约束保证当天不重复、漏跑可补
- **五类确定性检测**：提交率下滑、卡关、尝试尖峰 / 高错误率、代码题低分率、落后学生——阈值全部可配
- **动作目录**：教师预警、知识沉淀（写入向量库）、资料推送、仅观察；每个动作都要给理由
- **模型只提案**：LLM 只见聚合指标，姓名 / 学号 / 代码不进提示词；越界动作与空理由逐条拒绝并记录
- **确定性下限**：每个 `danger` 异常至少产生一条教师预警，模型漏掉则强制补齐
- **有记忆**：同一异常的同一动作 72 小时内只执行一次，跳过时写明理由
- **决策日志**：扫描 → 检测 → 规划 → 安全闸 → 执行，每一步的观察与耗时都会呈现给教师

### 3. 课堂小助手（RAG）

本地向量检索 → 构造严格的参考资料提示词 → 模型作答 → `[来源N]` 引用溯源。

- 资料不足时**明确拒答**并建议求助教师，禁止编造
- 双索引：网关 `bge-m3` 语义向量 + 本地字符 n-gram 哈希向量，断网自动降级仍可引用来源
- 支持 SSE 流式输出（先推来源，再推正文）
- 答案不满意可流转教师，教师解答后沉淀进知识库

---

## 评测结果

三类指标全部离线可复现（`python -m scripts.eval_report`），完整报告见 [docs/eval-report.md](docs/eval-report.md)：

| 维度 | 指标 | 当前值 |
| --- | --- | --- |
| 批阅一致性（教师复核对照） | 归一化 MAE / 误差 ≤ 10% 占比 | 0.108 / 62.5% |
| 批阅自动定分 | 自动定分错误率 | 15.4% |
| 检索（可答 16 / 无答 4） | Top-1 / Top-3 / MRR | 87.5% / 100% / 0.938 |
| 巡检检测器（9 个标注场景） | 整场判定一致 / 微平均精确率 | 9/9 / 100% |

> 报告里如实写清了每条数字的口径与局限：批阅对照天然偏向 AI 出错的样本（MAE 是上限）、检索用的是效果下限的本地向量、巡检标注集是合成快照。**不夸大。**

---

## 快速开始

```bash
# 后端
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # 填 LLM_API_KEY / JWT_SECRET；纯离线可全部留空
uvicorn app.main:app --reload --port 8000

# 首次初始化（空库）
python -m scripts.bootstrap   # 交互式创建课程组长与当前学期

# 前端
cd frontend
npm install && npm run dev
```

访问 `http://localhost:5173`，接口文档在 `http://127.0.0.1:8000/docs`。

### 想直接看智能体跑起来

```bash
cd backend
python -m scripts.seed_demo    # 播种两个班、40 名学生、5 个基础关 + 3 个隐藏挑战
```

播完会**直接打印巡检检测器在这批数据上的判定**（预期 4 条异常）。五分钟演示流程见 [docs/demo-guide.md](docs/demo-guide.md)。

---

## 角色与功能

| 角色 | 主要功能 |
| --- | --- |
| 学生 | 基础关卡与隐藏挑战（选择 / 判断 / 代码）、进度与徽章、排行榜、课堂小助手、求助广场 |
| 教师 | 本班学情看板、代码题批阅（含智能体结论与决策轨迹）、查重、学生批量导入、**每日巡检**、站内预警 |
| 课程组长 | 教师全部能力 + 课程资料与云盘、关卡与评分要点配置、教师团队、学期创建与切换、跨学年资料继承 |

多账号与多学期：同一浏览器可同时登录多个账号（标签页级隔离），业务数据按 `X-Term-Id` 按学期隔离，归档学期只读。

---

## 技术架构

| 部分 | 技术 |
| --- | --- |
| 前端 | Vue 3 + TypeScript（strict）+ Vite + Element Plus + Pinia + Vue Router + ECharts |
| 后端 | FastAPI + SQLAlchemy 2.0（同步 ORM）+ Pydantic |
| 数据与检索 | SQLite（WAL）+ ChromaDB（本地持久化）+ 本地文件存储 |
| 模型 | OpenAI 兼容网关（东软 ai-gateway）或本地 Ollama；不可用时全链路降级 |
| 认证 | bcrypt 密码哈希 + JWT（7 天） |

**并发设计**：单进程多线程、为「多学生同时在线」设计——鉴权查询进独立线程池、SQLite WAL + 连接池、向量库读写统一串行、闯关进度用 SAVEPOINT 处理唯一键竞态、巡检在应用事件循环内 await 且限时。

### 目录

```
backend/app/
├── api/routes/       # 业务路由（96 个 OpenAPI 路径）
├── core/             # 配置 / 安全 / LLM / 向量化
├── db/               # ORM 模型、会话、ChromaDB 封装
├── services/         # 智能体与业务服务
│   ├── grading_*.py  # 批阅智能体
│   ├── patrol_*.py   # 巡检智能体
│   └── rag_service.py / document_processor.py / doc_parsers.py
└── models/schemas.py

backend/scripts/      # bootstrap / seed_demo / eval_* / check_* / reindex_all
backend/eval/         # 评测语料与标注集（随代码版本化）
frontend/src/         # api / components / views / stores / router
docs/                 # api-contract / eval-report / demo-guide / usage-guide
```

---

## 测试与自检

```bash
cd backend
python -m unittest discover -s tests -t .     # 单元 + 端到端用例（59 个）

python -m scripts.check_patrol_agent          # 巡检：检测器 / 规划器 / 安全下限 / 源码禁项
python -m scripts.check_patrol_e2e            # 巡检：完整链路 + 冷却记忆
python -m scripts.check_grading_agent         # 批阅：离线自检
python -m scripts.check_concurrency           # 并发：多账号 / 双击提交 / 批量导入
python -m scripts.check_document_parsers      # 文档格式嗅探与解析

python -m scripts.eval_patrol                 # 评测：巡检检测器
python -m scripts.eval_rag                    # 评测：检索命中
python -m scripts.eval_grading                # 评测：批阅一致性
python -m scripts.eval_report                 # 汇总为 docs/eval-report.md

cd ../frontend
npm run type-check                            # 前端类型检查
npm run test:unit                             # 巡检页纯逻辑单元测试（Node 内置 --test，无第三方依赖）
```

CI 配置见 [.github/workflows/ci.yml](.github/workflows/ci.yml)：编译检查 + 单元测试 + 两组离线评测 + 前端类型检查与单元测试。本仓库托管在 GitHub，推送即自动执行（Gitee 侧为镜像，需改用 Gitee Go）。

---

## 数据与隐私

- **零数据外发**：学生代码、作业、学情数据不上传任何外部服务；外发的只有答疑所需的课程上下文
- **巡检隐私边界**：送给模型的只有聚合指标（比例、计数、关卡名），姓名 / 学号 / 原始代码不进提示词
- **密钥不入库**：`backend/.env` 已在 `.gitignore`，模板见 `backend/.env.example`
- **可纯离线运行**：`CHAT_BACKEND=local` + `EMBEDDING_BACKEND=local` 时，答疑降级为检索直出、向量走本地哈希，评测与巡检检测器完全不需要联网

---

## 文档

- [评测报告](docs/eval-report.md) — 三类智能体指标、口径与局限
- [演示脚本](docs/demo-guide.md) — 五分钟现场演示流程
- [使用指南](docs/usage-guide.md) — 安装、首次初始化、启动停止、角色使用、数据重置与部署
- [API 契约](docs/api-contract.md) — 96 条路径的参数与请求体，由后端 OpenAPI 自动生成
- [开发说明](CLAUDE.md) — 项目约束、编码规范、业务规则

---

## WURI 2027 佐证材料

本仓库同时是 WURI 2027 申报（**Ethics and Integrity** 方向）的公开佐证包：

- [evidence/](evidence/) — 12 张佐证图（9 张界面截图 + 诚信治理图 / 架构图 / 流程图），图注与索引见 [evidence/README.md](evidence/README.md)
- [report/Integrity_and_Ethics_Report_v1.1.pdf](report/Integrity_and_Ethics_Report_v1.1.pdf) — 诚信与伦理评测报告，7 页
- 演示视频（4 分 30 秒，1080p）见 Releases

界面为中文，图注用英文标注关键区域；截图中的学生姓名与学号已做模糊处理，报告中写明"没有测什么"。
