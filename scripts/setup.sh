#!/usr/bin/env bash
# 元·智体首次环境准备（Linux / macOS）：Python 环境 + 后端依赖 + 前端依赖 + 配置文件。
#
# 幂等，可反复执行：已存在的环境不会重建，已装的依赖走 pip / npm 自身的
# 增量逻辑。换机器、拉新分支或依赖有更新时重跑一遍即可。
#
# 用法：
#   ./scripts/setup.sh                 # 全量准备
#   ./scripts/setup.sh --recreate      # 先删除旧 Python 环境再重建
#   ./scripts/setup.sh --skip-frontend # 只准备后端
#   ./scripts/setup.sh --skip-backend  # 只准备前端
#
# Python 环境策略：装了 conda 就用同名 conda 环境（与 Windows 侧一致），
# 没装则在 backend/.venv 建 venv——Ubuntu 上后者更常见，不强求 conda。

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

# 与 CLAUDE.md 一致：Python 3.10+，本项目在 3.13 上验证
PYTHON_VERSION='3.13'

RECREATE=0; SKIP_FRONTEND=0; SKIP_BACKEND=0
for arg in "$@"; do
    case "$arg" in
        --recreate)      RECREATE=1 ;;
        --skip-frontend) SKIP_FRONTEND=1 ;;
        --skip-backend)  SKIP_BACKEND=1 ;;
        -h|--help)       sed -n '2,18p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) write_fail "未知参数：$arg"; exit 1 ;;
    esac
done

printf '\n  元·智体 Meta-Agent  —  环境准备\n'
printf '  %s仓库 %s%s\n' "$C_GRAY" "$REPO_ROOT" "$C_RESET"

# ============================ 后端 ============================
if (( ! SKIP_BACKEND )); then

    if command -v conda >/dev/null 2>&1; then
        write_step "conda 环境 '$CONDA_ENV_NAME'"
        if (( RECREATE )); then
            write_info "删除旧环境 ..."
            conda env remove -n "$CONDA_ENV_NAME" -y || true
        fi
        if python_bin="$(resolve_project_python)"; then
            write_ok "环境已存在"
        else
            write_info "创建环境（Python ${PYTHON_VERSION}），这一步比较慢 ..."
            conda create -n "$CONDA_ENV_NAME" "python=$PYTHON_VERSION" -y
            python_bin="$(resolve_project_python)" || {
                write_fail "环境已创建但仍定位不到 python"; exit 1; }
            write_ok "环境已创建"
        fi
    else
        write_step "venv 环境 backend/.venv"
        write_info "未检测到 conda，改用 venv（Ubuntu 上的默认方案）"
        if (( RECREATE )) && [[ -d "$VENV_DIR" ]]; then
            write_info "删除旧环境 ..."
            rm -rf "$VENV_DIR"
        fi
        if [[ ! -x "$VENV_DIR/bin/python" ]]; then
            # Ubuntu 的 python3 默认不带 venv 模块，缺失时给出准确的安装命令
            if ! python3 -c 'import venv' >/dev/null 2>&1; then
                write_fail "python3 缺少 venv 模块"
                write_info "Ubuntu/Debian 执行：sudo apt install -y python3-venv python3-dev build-essential"
                exit 1
            fi
            python3 -m venv "$VENV_DIR"
            write_ok "环境已创建"
        else
            write_ok "环境已存在"
        fi
        python_bin="$VENV_DIR/bin/python"
    fi
    write_info "$python_bin"

    write_step "后端依赖（pip）"
    req="$BACKEND_DIR/requirements.txt"
    "$python_bin" -m pip install --upgrade pip --disable-pip-version-check -q
    if ! "$python_bin" -m pip install -r "$req" --disable-pip-version-check; then
        write_fail "pip install 失败"
        write_info "国内网络慢可加镜像重试："
        write_info "    $python_bin -m pip install -r \"$req\" -i https://pypi.tuna.tsinghua.edu.cn/simple"
        exit 1
    fi

    missing="$(get_missing_py_packages "$python_bin")"
    if [[ -n "$missing" ]]; then
        write_fail "装完仍缺：$(echo "$missing" | tr '\n' ' ')"
        exit 1
    fi
    write_ok "后端依赖齐备"

    write_step "后端配置 backend/.env"
    if initialize_backend_env; then write_ok "已存在，保持不动"; fi

    # 查重依赖 Dolos，默认走 Docker 子进程；缺失不阻断安装，但必须讲清后果
    write_step "查重依赖（Dolos）"
    if command -v docker >/dev/null 2>&1; then
        write_ok "docker 可用（DOLOS_USE_DOCKER=true 时按需拉取镜像）"
        write_info "建议预拉镜像：docker pull ghcr.io/dodona-edu/dolos-cli:latest"
    elif command -v dolos >/dev/null 2>&1; then
        write_ok "原生 dolos CLI 可用，请在 backend/.env 设 DOLOS_USE_DOCKER=false"
    else
        write_note "未找到 docker 与 dolos，代码查重会降级为字符相似度"
        write_info "降级后检不出改名/调序的伪装，查重质量明显下降。二选一："
        write_info "    sudo apt install -y docker.io && sudo usermod -aG docker \$USER   # 需重新登录"
        write_info "    npm i -g @dodona/dolos  然后在 backend/.env 设 DOLOS_USE_DOCKER=false"
    fi
fi

# ============================ 前端 ============================
if (( ! SKIP_FRONTEND )); then

    write_step "Node 运行时"
    IFS='|' read -r node_ok node_ver node_path <<<"$(test_node_version)"
    if [[ "$node_ok" != 'ok' ]]; then
        write_fail "Node 版本不满足要求：${node_ver}（需要 ^20.19 或 >=22.12）"
        [[ -n "$node_path" ]] && write_info "当前解析到：$node_path"
        write_info "Ubuntu 仓库自带的 Node 通常过旧，建议用 nvm 或 NodeSource："
        write_info "    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs"
        exit 1
    fi
    write_ok "Node $node_ver"

    write_step "前端依赖（npm install）"
    (cd "$FRONTEND_DIR" && npm install)
    write_ok "前端依赖齐备"
fi

# ============================ 收尾 ============================
port="$(get_backend_port)"

write_step "准备完成"
write_info "一键启动      : ./scripts/start-all.sh"
write_info "只起后端      : ./scripts/start-backend.sh"
write_info "只起前端      : ./scripts/start-frontend.sh"
write_info "停止服务      : ./scripts/stop-all.sh"
write_info ""
write_info "后端端口 $port 取自 frontend/.env.development 的 VITE_PROXY_TARGET，"
write_info "改端口时只需改那一处，脚本会跟着走。"
printf '\n'
