#!/usr/bin/env bash
# 启动元·智体前端（Vite dev server），前台运行，Ctrl+C 停止。
#
# 预检 Node 版本与依赖，提示后端是否就绪，然后 npm run dev。
#
# 用法：
#   ./scripts/start-frontend.sh
#
# 前端 /api/* 请求由 Vite proxy 透传至 frontend/.env.development 中
# VITE_PROXY_TARGET 指向的后端（不做 rewrite，后端路由自带 /api 前缀）。

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

write_step "预检前端运行环境"

# --- Node ---
IFS='|' read -r node_ok node_ver node_path <<<"$(test_node_version)"
if [[ "$node_ok" != 'ok' ]]; then
    write_fail "Node 版本不满足要求：${node_ver}（需要 ^20.19 或 >=22.12）"
    [[ -n "$node_path" ]] && write_info "当前解析到：$node_path"
    write_info "Vite 8 在低版本 Node 上会直接报 ReferenceError: CustomEvent is not defined。"
    write_info "建议用 nvm 装 Node 22：nvm install 22 && nvm use 22"
    exit 1
fi
write_ok "Node $node_ver"

# --- 依赖 ---
if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
    write_fail "frontend/node_modules 不存在"
    write_info "先运行：./scripts/setup.sh   或   cd frontend && npm install"
    exit 1
fi
write_ok "前端依赖已安装"

# --- 端口 ---
if test_port_in_use "$FRONTEND_PORT"; then
    write_note "端口 $FRONTEND_PORT 已被占用：$(get_port_owner_text "$FRONTEND_PORT")"
    write_info "Vite 会自动改用下一个可用端口，注意看它实际输出的地址。"
fi

# --- 后端状态（不阻断启动，只提示）---
backend_port="$(get_backend_port)"
if test_backend_health "$backend_port"; then
    write_ok "后端已就绪（127.0.0.1:${backend_port}）"
else
    write_note "后端未就绪（127.0.0.1:${backend_port}），页面所有接口会失败"
    write_info "另开一个终端运行：./scripts/start-backend.sh"
    write_info "或用 ./scripts/start-all.sh 一次起两端。"
fi

write_step "启动前端  http://localhost:$FRONTEND_PORT"
write_info "按 Ctrl+C 停止"

cd "$FRONTEND_DIR"
exec npm run dev
