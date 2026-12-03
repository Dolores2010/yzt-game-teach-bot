<#
.SYNOPSIS
    启动元·智体后端（FastAPI + uvicorn）。

.DESCRIPTION
    自动定位 conda 环境的解释器、预检依赖与配置、校验端口，然后前台启动
    uvicorn。按 Ctrl+C 停止。

.PARAMETER Port
    监听端口。默认取 frontend/.env.development 中 VITE_PROXY_TARGET 的端口，
    保证前后端不会对不上。

.PARAMETER NoReload
    关闭 --reload 热重载。调试查重等 CPU 密集任务时建议加上，
    避免文件变动触发重启把正在跑的后台任务打断。

.EXAMPLE
    .\scripts\start-backend.ps1
.EXAMPLE
    .\scripts\start-backend.ps1 -Port 8002 -NoReload
#>
[CmdletBinding()]
param(
    [int]$Port,
    [switch]$NoReload
)

. (Join-Path $PSScriptRoot 'common.ps1')

if (-not $PSBoundParameters.ContainsKey('Port')) { $Port = Get-BackendPort }

Write-Step "预检后端运行环境"

# --- 解释器 ---
$python = Resolve-ProjectPython
if (-not $python) {
    Write-Fail "未找到 conda 环境 '$CondaEnvName'"
    Write-Info "先运行：.\scripts\setup.ps1   （会创建环境并安装依赖）"
    exit 1
}
Write-Ok "解释器 $python"

# --- 依赖 ---
$missing = Get-MissingPyPackages -Python $python
if ($missing.Count -gt 0) {
    Write-Fail "后端依赖缺失：$($missing -join ', ')"
    Write-Info "运行：.\scripts\setup.ps1   或   $python -m pip install -r backend\requirements.txt"
    exit 1
}
Write-Ok "依赖齐备"

# --- 配置 ---
Initialize-BackendEnv | Out-Null

# --- 端口 ---
if (Test-PortInUse -Port $Port) {
    if (Test-BackendHealth -Port $Port) {
        Write-Note "端口 $Port 上已有本项目后端在运行，无需重复启动"
        Write-Info "文档 http://127.0.0.1:$Port/docs"
        exit 0
    }
    Write-Fail "端口 $Port 被其他程序占用：$(Get-PortOwnerText -Port $Port)"
    Write-Info "Docker Desktop / WSL 的端口转发常年占着 8000，端口能连上但返回的不是本后端，"
    Write-Info "症状是前端所有 /api/* 请求 404。换个端口启动，并同步修改"
    Write-Info "frontend/.env.development 的 VITE_PROXY_TARGET，例如："
    Write-Info "    .\scripts\start-backend.ps1 -Port 8002"
    exit 1
}
Write-Ok "端口 $Port 可用"

# --- 启动 ---
# 注意：不要用 $args 作变量名，它是 PowerShell 的自动变量
$uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port")
if (-not $NoReload) { $uvicornArgs += '--reload' }

Write-Step "启动后端  http://127.0.0.1:$Port"
Write-Info "OpenAPI 文档 : http://127.0.0.1:$Port/docs"
Write-Info "健康检查     : http://127.0.0.1:$Port/api/health"
Write-Info "首次启动只建表和固定徽章；首次使用请在 backend 目录运行 python -m scripts.bootstrap"
Write-Info "按 Ctrl+C 停止"

Set-Location $BackendDir
& $python @uvicornArgs
exit $LASTEXITCODE
