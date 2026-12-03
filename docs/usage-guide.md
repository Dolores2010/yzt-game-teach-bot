# 元·智体使用指南

本文说明本地安装、首次初始化、日常启动、三个角色的使用流程、数据管理和部署。项目功能概览见 [README](../README.md)。

## 一、运行前准备

- Node.js 20.19+ 或 22.12+；Python 3.10+。项目已在 Python 3.13 下验证。
- 在仓库根目录执行命令。macOS / Linux 使用 Bash 脚本；Windows 使用 PowerShell 脚本。
- 前端默认在 `http://localhost:5173`，后端默认在 `http://127.0.0.1:8001`。前端代理目标由 `frontend/.env.development` 的 `VITE_PROXY_TARGET` 指定，改后端端口时要同步修改它。
- `backend/.env` 保存本机配置，不应提交。只使用本地问答时，将 `CHAT_BACKEND` 和 `EMBEDDING_BACKEND` 均设为 `local`；需要真实网关时再配置 `LLM_API_KEY` 和相应模式。没有 Dolos 时，查重会使用项目的本地降级路径。

## 二、macOS / Linux 启动

### 已安装过依赖、有账号的日常启动

```bash
cd /path/to/yzt-game-teach-bot
bash scripts/start-all.sh
```

打开 `http://localhost:5173`，用已有账号登录。查看接口文档可访问 `http://127.0.0.1:8001/docs`。停止服务运行：

```bash
bash scripts/stop-all.sh
```

请使用 `bash scripts/start-all.sh` 或 `./scripts/start-all.sh`，不要用 `sh scripts/start-all.sh`。后台日志分别在 `.run/backend.log` 和 `.run/frontend.log`：

```bash
tail -f .run/backend.log
tail -f .run/frontend.log
```

### 首次安装与空数据库初始化

```bash
cd /path/to/yzt-game-teach-bot
bash scripts/setup.sh
```

`setup.sh` 在检测到 conda 时使用 `yzt-game-teach-bot` 环境；否则创建 `backend/.venv`。首次初始化只做一次，且须使用安装了后端依赖的 Python：

```bash
# 使用 backend/.venv 时
(cd backend && .venv/bin/python -m scripts.bootstrap)

# 使用 conda 时，改为先激活环境，再执行：
conda activate yzt-game-teach-bot
(cd backend && python -m scripts.bootstrap)
```

上述两种初始化方式只选一种。命令会交互式要求输入课程组长账号、姓名、学年（例如 `2026-2027`）及密码；密码为 8～72 字节。初始化会在一个事务中创建组长及该学年第二学期。完成后运行 `bash scripts/start-all.sh`。已有账号或学期的数据库会拒绝重复初始化。

后端启动时只创建表结构并补齐 12 个固定徽章定义，不自动创建演示账号、班级、关卡、进度或提交记录。

## 三、Windows 启动

在仓库根目录的 PowerShell 中运行：

```powershell
.\scripts\setup.ps1
conda activate yzt-game-teach-bot
Push-Location backend
python -m scripts.bootstrap   # 仅空数据库首次运行
Pop-Location
.\scripts\start-all.ps1
```

若当前 PowerShell 无法执行 `conda activate`，可使用 `setup.ps1` 输出的 Python 解释器绝对路径，在 `backend` 目录运行 `解释器路径 -m scripts.bootstrap`。日常启动只需要 `.\scripts\start-all.ps1`；停止运行 `.\scripts\stop-all.ps1`。也可双击仓库根目录的 `start.cmd` 启动。

## 四、登录后的使用顺序

1. **课程组长**：用初始化时设置的账号登录，在「教师团队」创建教师账号，在「关卡配置」创建关卡，并在「课程资料」上传课件。资料文件可加入知识库供课堂小助手检索。
2. **教师**：用组长创建的账号登录，在「学生管理」下载空白 Excel 模板并导入学生。填写班级名称时，系统会在当前学期创建或复用该班级，并分配给导入教师；班级留空仅在教师恰好负责一个班级时可用。教师可查看本班学情、批阅代码题、授予或撤销本班学生的徽章，并管理作业查重。
3. **学生**：用学号登录，完成基础关卡后解锁隐藏挑战；可查看进度、徽章、排行榜，并使用课堂小助手及求助广场。

新建教师和学生账号的默认密码均为 `123456`。课程组长可管理全部班级，教师只能操作自己负责的班级。组长创建新学期后，须在页面中显式点击「设为当前学期」；此前的当前学期随即归档为只读。学生只能查看自己有选课记录的学期。

## 五、运行数据与重新初始化

默认运行数据目录为 `backend/data`：SQLite 数据库是 `backend/data/yzt.db`，上传文件和向量索引也在此目录。移除演示数据逻辑不会清理已存在的数据库；已有账号和记录会继续保留。

### 使用独立空库

在启动前选择一个未使用的目录，并让初始化命令与后端使用同一个 `YZT_DATA_DIR`：

```bash
export YZT_DATA_DIR="$PWD/.run/new-instance"
(cd backend && .venv/bin/python -m scripts.bootstrap)
bash scripts/start-all.sh
```

上例使用 `backend/.venv`；若使用 conda，先激活环境并将 `.venv/bin/python` 换为 `python`。以后重启该实例时，仍须在启动前设置相同的 `YZT_DATA_DIR`。独立目录不会改动默认的 `backend/data/yzt.db`。

### 重置默认数据

先停止服务。若希望保留备份并彻底从空库开始，可将整个数据目录移走，再初始化：

```bash
bash scripts/stop-all.sh
mv backend/data "backend/data.backup.$(date +%Y%m%d%H%M%S)"
(cd backend && .venv/bin/python -m scripts.bootstrap)
bash scripts/start-all.sh
```

只删除 `backend/data/yzt.db` 也能重建空数据库，但旧上传文件和 Chroma 索引仍会留下，因此完整重置建议处理整个数据目录。若设置了 `YZT_DATA_DIR`，应操作该变量指向的目录，而非默认目录。

## 六、分别启动与常用检查

需要单独运行前后端时，在仓库根目录分别打开两个终端：

```bash
bash scripts/start-backend.sh
bash scripts/start-frontend.sh
```

手工运行后端时，在 `backend` 目录用项目 Python 执行 `-m uvicorn app.main:app --host 127.0.0.1 --port 8001`；手工运行前端时，在 `frontend` 目录执行 `npm run dev`。两端通过 Vite `/api` 代理连接。

若页面打不开或登录失败，先检查 `.run/backend.log`、`.run/frontend.log`，再确认 `http://127.0.0.1:8001/api/health` 返回正常、`VITE_PROXY_TARGET` 指向同一端口。空库必须先运行初始化命令，才有账号可以登录。端口被占用时，调整后端端口并同步修改前端代理目标。

## 七、验收与部署

在本地复测后端及前端：

```bash
(cd backend && .venv/bin/python -m unittest discover -s tests -v)
(cd frontend && npm run type-check && npm run build)
```

后端集成测试使用独立临时数据目录，不修改 `backend/data/yzt.db`。使用 conda 时，将测试命令中的 `.venv/bin/python` 换为 `python`。真实大模型网关和真实 Dolos 服务链路不属于上述本地测试范围。

无界面服务器可用 `deploy/nginx.conf.example` 和 `deploy/yzt-backend.service.example` 部署：先在目标数据目录完成一次初始化、配置 `backend/.env`、执行 `npm --prefix frontend run build`，然后按示例文件修改用户、路径和端口，再安装 Nginx 与 systemd 配置。Nginx 的上传上限须覆盖文件大小，`/api/` 代理的 `proxy_pass` 末尾不可加 `/`，长任务需放宽读取超时。后端保持单进程运行，避免 SQLite、ChromaDB 与查重任务的并发冲突。
