#!/usr/bin/env bash
# 停止由 start-all.sh 启动的元·智体前后端。
#
# 优先按 .run/*.pid 停止进程组（uvicorn --reload 与 vite 都会派生子进程，
# 只杀父进程会留下孤儿继续占端口）；PID 文件缺失或已失效时，回落到按端口
# 查找属主进程。
#
# 用法：
#   ./scripts/stop-all.sh          # 停止前后端
#   ./scripts/stop-all.sh --force  # 直接 SIGKILL，不等待优雅退出

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

FORCE=0
for arg in "$@"; do
    case "$arg" in
        --force)   FORCE=1 ;;
        -h|--help) sed -n '2,12p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) write_fail "未知参数：$arg"; exit 1 ;;
    esac
done

# 停止一棵进程树：先给进程组发信号，失败再退回单进程
kill_tree() {
    local pid="$1" sig="$2"
    kill -"$sig" -- "-$pid" 2>/dev/null || kill -"$sig" "$pid" 2>/dev/null || return 1
    return 0
}

# 按 PID 文件停止
stop_by_pidfile() {
    local name="$1" pidfile pid
    pidfile="$RUN_DIR/$name.pid"
    [[ -f "$pidfile" ]] || return 1
    pid="$(cat "$pidfile" 2>/dev/null || true)"
    if [[ -z "$pid" ]] || ! kill -0 "$pid" 2>/dev/null; then
        rm -f "$pidfile"
        return 1
    fi

    if (( FORCE )); then
        kill_tree "$pid" KILL || true
    else
        kill_tree "$pid" TERM || true
        # 最多等 10 秒优雅退出，超时再强杀
        for _ in $(seq 1 20); do
            kill -0 "$pid" 2>/dev/null || break
            sleep 0.5
        done
        kill -0 "$pid" 2>/dev/null && kill_tree "$pid" KILL || true
    fi
    rm -f "$pidfile"
    write_ok "$name 已停止（pid=${pid}）"
    return 0
}

# 按端口停止（PID 文件不可用时的兜底）
stop_by_port() {
    local label="$1" port="$2" pids=''
    if command -v lsof >/dev/null 2>&1; then
        pids="$(lsof -t -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
    elif command -v fuser >/dev/null 2>&1; then
        pids="$(fuser -n tcp "$port" 2>/dev/null | tr -s ' ' '\n' | grep -E '^[0-9]+$' || true)"
    fi
    if [[ -z "$pids" ]]; then
        write_info "${label}：端口 $port 上没有可停止的进程"
        return 1
    fi
    for pid in $pids; do
        if (( FORCE )); then kill -KILL "$pid" 2>/dev/null || true
        else kill -TERM "$pid" 2>/dev/null || true; fi
        write_ok "$label 已停止（pid=${pid}，按端口 $port 定位）"
    done
    return 0
}

backend_port="$(get_backend_port)"

write_step "停止后端"
stop_by_pidfile backend || stop_by_port 后端 "$backend_port" || true

write_step "停止前端"
stop_by_pidfile frontend || stop_by_port 前端 "$FRONTEND_PORT" || true

write_step "复核"
if test_port_in_use "$backend_port"; then
    write_note "端口 $backend_port 仍被监听：$(get_port_owner_text "$backend_port")"
else
    write_ok "后端端口 $backend_port 已释放"
fi
if test_port_in_use "$FRONTEND_PORT"; then
    write_note "端口 $FRONTEND_PORT 仍被监听：$(get_port_owner_text "$FRONTEND_PORT")"
else
    write_ok "前端端口 $FRONTEND_PORT 已释放"
fi
printf '\n'
