#!/usr/bin/env bash
# 启动元·智体后端（FastAPI + uvicorn），前台运行，Ctrl+C 停止。
#
# 自动定位 Python 解释器、预检依赖与配置、校验端口，然后启动 uvicorn。
#
# 用法：
#   ./scripts/start-backend.sh                 # 端口取自前端代理配置
#   ./scripts/start-backend.sh --port 8002     # 指定端口
#   ./scripts/start-backend.sh --no-reload     # 关闭热重载
#
# --no-reload：调试查重等 CPU 密集任务时建议加上，避免文件变动触发重启
# 把正在跑的后台任务打断。
#
# 注意：不要加 --workers。查重的全局串行锁是进程内 threading.Semaphore、
# ChromaDB 是嵌入式客户端、SQLite 有写锁，多 worker 会让三者同时失效。

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

PORT=''; RELOAD=1
while (( $# )); do
    case "$1" in
        --port)      PORT="${2:-}"; shift 2 ;;
        --no-reload) RELOAD=0; shift ;;
        -h|--help)   sed -n '2,16p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) write_fail "未知参数：$1"; exit 1 ;;
    esac
done
[[ -z "$PORT" ]] && PORT="$(get_backend_port)"

write_step "预检后端运行环境"

# --- 解释器 ---
if ! python_bin="$(resolve_project_python)"; then
    write_fail "未找到项目 Python 环境（conda '$CONDA_ENV_NAME' 或 backend/.venv）"
    write_info "先运行：./scripts/setup.sh   （会创建环境并安装依赖）"
    exit 1
fi
write_ok "解释器 $python_bin"

# --- 依赖 ---
missing="$(get_missing_py_packages "$python_bin")"
if [[ -n "$missing" ]]; then
    write_fail "后端依赖缺失：$(echo "$missing" | tr '\n' ' ')"
    write_info "运行：./scripts/setup.sh   或   $python_bin -m pip install -r backend/requirements.txt"
    exit 1
fi
write_ok "依赖齐备"

# --- 配置 ---
initialize_backend_env || true

# --- 端口 ---
if test_port_in_use "$PORT"; then
    if test_backend_health "$PORT"; then
        write_note "端口 $PORT 上已有本项目后端在运行，无需重复启动"
        write_info "文档 http://127.0.0.1:$PORT/docs"
        exit 0
    fi
    write_fail "端口 $PORT 被其他程序占用：$(get_port_owner_text "$PORT")"
    write_info "端口能连上但返回的不是本后端时，症状是前端所有 /api/* 请求 404。"
    write_info "换个端口启动，并同步修改 frontend/.env.development 的 VITE_PROXY_TARGET："
    write_info "    ./scripts/start-backend.sh --port 8002"
    exit 1
fi
write_ok "端口 $PORT 可用"

# --- 启动 ---
uvicorn_args=(-m uvicorn app.main:app --host 127.0.0.1 --port "$PORT")
(( RELOAD )) && uvicorn_args+=(--reload)

write_step "启动后端  http://127.0.0.1:$PORT"
write_info "OpenAPI 文档 : http://127.0.0.1:$PORT/docs"
write_info "健康检查     : http://127.0.0.1:$PORT/api/health"
write_info "首次启动只建表和固定徽章；首次使用请在 backend 目录运行 python -m scripts.bootstrap"
write_info "按 Ctrl+C 停止"

cd "$BACKEND_DIR"
exec "$python_bin" "${uvicorn_args[@]}"
