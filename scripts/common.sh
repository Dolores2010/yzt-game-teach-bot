#!/usr/bin/env bash
# 元·智体项目脚本公共函数库（Linux / macOS）。
#
# 由 scripts/ 下其余 .sh 脚本以 source 方式引入，提供路径解析、端口探测、
# Python 解释器定位、依赖预检等共用能力。本文件不应被直接运行。
#
# Windows 下的等价实现见同目录 common.ps1，两者行为保持一致。

set -euo pipefail

# ---------------------------- 路径与常量 ----------------------------

# 脚本位于 <repo>/scripts/，上一级即仓库根目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend"

# conda 环境名，与 README / CLAUDE.md 保持一致
CONDA_ENV_NAME='yzt-game-teach-bot'

# 不用 conda 时的 venv 位置（setup.sh 会在此创建）
VENV_DIR="$BACKEND_DIR/.venv"

# 前端 dev server 端口：vite.config.ts 未覆盖 server.port，取 Vite 默认值
FRONTEND_PORT=5173

# 后台启动时的 PID 文件目录（git 忽略）
RUN_DIR="$REPO_ROOT/.run"

# ---------------------------- 控制台输出 ----------------------------

if [[ -t 1 ]]; then
    C_CYAN=$'\033[36m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'
    C_RED=$'\033[31m';  C_GRAY=$'\033[90m';  C_RESET=$'\033[0m'
else
    C_CYAN=''; C_GREEN=''; C_YELLOW=''; C_RED=''; C_GRAY=''; C_RESET=''
fi

write_step() { printf '\n%s==> %s%s\n' "$C_CYAN"   "$1" "$C_RESET"; }
write_ok()   { printf '    %s[OK]   %s%s\n' "$C_GREEN"  "$1" "$C_RESET"; }
write_note() { printf '    %s[提示] %s%s\n' "$C_YELLOW" "$1" "$C_RESET"; }
write_fail() { printf '    %s[错误] %s%s\n' "$C_RED"    "$1" "$C_RESET"; }
write_info() { printf '    %s%s%s\n'        "$C_GRAY"   "$1" "$C_RESET"; }

# ---------------------------- 端口 ----------------------------

# 从 frontend/.env.development 的 VITE_PROXY_TARGET 解析后端端口。
# 以前端代理目标为唯一事实来源，避免「后端起在 8001、前端仍代理 8000」
# 这类端口不一致导致的整站 404。解析失败时回落 8000。
get_backend_port() {
    local env_file="$FRONTEND_DIR/.env.development" line
    if [[ -f "$env_file" ]]; then
        line="$(grep -oE '^[[:space:]]*VITE_PROXY_TARGET[[:space:]]*=[[:space:]]*\S+' "$env_file" | head -n1 || true)"
        if [[ "$line" =~ :([0-9]+) ]]; then
            printf '%s' "${BASH_REMATCH[1]}"
            return
        fi
    fi
    printf '8000'
}

# 端口是否已有进程监听
test_port_in_use() {
    local port="$1"
    if command -v ss >/dev/null 2>&1; then
        ss -ltnH "sport = :$port" 2>/dev/null | grep -q . && return 0 || return 1
    fi
    # ss 缺失时用 bash 的 /dev/tcp 兜底
    (exec 3<>"/dev/tcp/127.0.0.1/$port") >/dev/null 2>&1 && return 0 || return 1
}

# 返回占用端口的进程描述，用于报错时指名道姓
get_port_owner_text() {
    local port="$1" out=''
    if command -v ss >/dev/null 2>&1; then
        out="$(ss -ltnpH "sport = :$port" 2>/dev/null | grep -oE 'pid=[0-9]+,?[^)]*' | head -n1 || true)"
    fi
    if [[ -z "$out" ]] && command -v lsof >/dev/null 2>&1; then
        out="$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -Fcp 2>/dev/null | tr '\n' ' ' || true)"
    fi
    printf '%s' "${out:-（无，可能需要 sudo 才能看到属主）}"
}

# 探测指定端口上是否是本项目的后端。
# 端口能连上不代表就是我们的服务（容器端口转发、别的开发服务都可能占着），
# 表现为前端所有 /api/* 请求 404。因此必须校验 /api/health 的响应体。
test_backend_health() {
    local port="$1" timeout="${2:-3}" body
    body="$(curl -fsS --max-time "$timeout" "http://127.0.0.1:$port/api/health" 2>/dev/null || true)"
    [[ "$body" == *'"status"'*'"ok"'* ]]
}

# 轮询等待后端就绪，返回是否在超时前起来
wait_backend_ready() {
    local port="$1" timeout="${2:-90}" pid="${3:-}" deadline
    deadline=$(( $(date +%s) + timeout ))
    while (( $(date +%s) < deadline )); do
        test_backend_health "$port" 2 && return 0
        [[ -n "$pid" ]] && ! kill -0 "$pid" 2>/dev/null && return 1
        sleep 0.8
    done
    return 1
}

# 轮询等待任意端口开始监听（用于前端 dev server）
wait_port_listening() {
    local port="$1" timeout="${2:-120}" pid="${3:-}" deadline
    deadline=$(( $(date +%s) + timeout ))
    while (( $(date +%s) < deadline )); do
        test_port_in_use "$port" && return 0
        [[ -n "$pid" ]] && ! kill -0 "$pid" 2>/dev/null && return 1
        sleep 0.8
    done
    return 1
}

# ---------------------------- Python ----------------------------

# 定位项目 Python 解释器，按 conda 环境 -> venv 的顺序查找。
# 直接拿解释器绝对路径调用，而非在脚本里 conda activate——后者要求当前 shell
# 已执行过 conda init，在非交互式脚本里并不成立。找不到时返回非零。
resolve_project_python() {
    local p base
    # 1) 当前 shell 已激活目标 conda 环境
    if [[ -n "${CONDA_PREFIX:-}" && "$(basename "$CONDA_PREFIX")" == "$CONDA_ENV_NAME" ]]; then
        p="$CONDA_PREFIX/bin/python"
        [[ -x "$p" ]] && { printf '%s' "$p"; return 0; }
    fi
    # 2) 通过 conda 自报的 base 目录推算
    if command -v conda >/dev/null 2>&1; then
        base="$(conda info --base 2>/dev/null || true)"
        if [[ -n "$base" ]]; then
            p="$base/envs/$CONDA_ENV_NAME/bin/python"
            [[ -x "$p" ]] && { printf '%s' "$p"; return 0; }
        fi
    fi
    # 3) 项目内 venv（Ubuntu 上不装 conda 时的默认方案）
    p="$VENV_DIR/bin/python"
    [[ -x "$p" ]] && { printf '%s' "$p"; return 0; }
    return 1
}

# 校验后端依赖已装齐，逐行输出缺失的包名
get_missing_py_packages() {
    local python="$1"
    "$python" - <<'PY'
import importlib.util
mods = ['fastapi', 'uvicorn', 'sqlalchemy', 'chromadb', 'jwt', 'bcrypt', 'openai', 'httpx']
for m in mods:
    if importlib.util.find_spec(m) is None:
        print(m)
PY
}

# ---------------------------- Node ----------------------------

# 校验 Node 版本满足 Vite 8 要求（^20.19 || >=22.12）。
# 输出 "ok|版本|路径" 或 "no|版本|路径"，由调用方解析。
test_node_version() {
    local raw major minor ok='no' path
    if ! command -v node >/dev/null 2>&1; then
        printf 'no|<未安装>|'
        return
    fi
    path="$(command -v node)"
    raw="$(node -v 2>/dev/null | tr -d '[:space:]')"   # 形如 v22.13.0
    if [[ "$raw" =~ ^v([0-9]+)\.([0-9]+)\. ]]; then
        major="${BASH_REMATCH[1]}"; minor="${BASH_REMATCH[2]}"
        if (( major >= 23 )) || (( major == 22 && minor >= 12 )) || (( major == 20 && minor >= 19 )); then
            ok='ok'
        fi
    fi
    printf '%s|%s|%s' "$ok" "$raw" "$path"
}

# ---------------------------- 配置文件 ----------------------------

# 确保 backend/.env 存在；缺失时从 .env.example 生成。
# 返回 0 = 文件本就存在；返回 1 = 新建了模板，需要用户填密钥。
initialize_backend_env() {
    local env_path="$BACKEND_DIR/.env" tpl="$BACKEND_DIR/.env.example"
    [[ -f "$env_path" ]] && return 0

    if [[ ! -f "$tpl" ]]; then
        write_fail "backend/.env 与 backend/.env.example 均不存在，无法生成配置"
        return 1
    fi
    cp "$tpl" "$env_path"
    write_note "已从 .env.example 生成 backend/.env"
    write_info "该文件已被 .gitignore 排除，不会入库。若要用远程大模型，"
    write_info "需填写 LLM_API_KEY 并把 CHAT_BACKEND / EMBEDDING_BACKEND 改为 remote；"
    write_info "保持默认的 local 则完全离线运行，无需密钥。"
    return 1
}
