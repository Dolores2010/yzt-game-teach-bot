#!/usr/bin/env bash
# 一键启动元·智体前后端（后台运行，日志写入 .run/）。
#
# 按「后端先起、健康检查通过、再起前端」的顺序，避免前端起来时后端还没建完表
# 导致首屏接口全挂。两端均以 nohup 后台运行，PID 与日志写入仓库根的 .run/。
#
# 用法：
#   ./scripts/start-all.sh              # 起两端并等待就绪
#   ./scripts/start-all.sh --no-reload  # 后端关闭热重载
#   ./scripts/stop-all.sh               # 停止
#
# 查看日志：tail -f .run/backend.log   /   tail -f .run/frontend.log

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

no_reload=0
for arg in "$@"; do
    case "$arg" in
        --no-reload) no_reload=1 ;;
        -h|--help)   sed -n '2,14p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) write_fail "未知参数：$arg"; exit 1 ;;
    esac
done

set --
if (( no_reload )); then
    set -- --no-reload
fi

mkdir -p "$RUN_DIR"
backend_port="$(get_backend_port)"

printf '\n  元·智体 Meta-Agent  —  一键启动\n'

# ============================ 后端 ============================
write_step "后端 127.0.0.1:$backend_port"

if test_backend_health "$backend_port"; then
    write_ok "已在运行，跳过"
else
    nohup bash "$SCRIPT_DIR/start-backend.sh" "$@" \
        >"$RUN_DIR/backend.log" 2>&1 &
    backend_pid=$!
    echo "$backend_pid" >"$RUN_DIR/backend.pid"
    write_info "已后台启动（pid=$(cat "$RUN_DIR/backend.pid")），等待就绪 ..."

    if wait_backend_ready "$backend_port" 90 "$backend_pid"; then
        write_ok "后端就绪"
    else
        write_fail "后端未就绪，日志见 $RUN_DIR/backend.log"
        write_info "最后 20 行："
        tail -n 20 "$RUN_DIR/backend.log" 2>/dev/null | sed 's/^/      /'
        exit 1
    fi
fi

# ============================ 前端 ============================
write_step "前端 http://localhost:$FRONTEND_PORT"

if test_port_in_use "$FRONTEND_PORT"; then
    write_ok "端口已被监听，视为已在运行，跳过"
else
    nohup bash "$SCRIPT_DIR/start-frontend.sh" >"$RUN_DIR/frontend.log" 2>&1 &
    frontend_pid=$!
    echo "$frontend_pid" >"$RUN_DIR/frontend.pid"
    write_info "已后台启动（pid=$(cat "$RUN_DIR/frontend.pid")），等待就绪 ..."

    if wait_port_listening "$FRONTEND_PORT" 120 "$frontend_pid"; then
        write_ok "前端就绪"
    else
        write_fail "前端未就绪，日志见 $RUN_DIR/frontend.log"
        write_info "最后 20 行："
        tail -n 20 "$RUN_DIR/frontend.log" 2>/dev/null | sed 's/^/      /'
        exit 1
    fi
fi

# ============================ 收尾 ============================
write_step "已启动"
write_info "前端页面     : http://localhost:$FRONTEND_PORT"
write_info "OpenAPI 文档 : http://127.0.0.1:$backend_port/docs"
write_info "后端日志     : tail -f $RUN_DIR/backend.log"
write_info "前端日志     : tail -f $RUN_DIR/frontend.log"
write_info "停止服务     : ./scripts/stop-all.sh"
printf '\n'
