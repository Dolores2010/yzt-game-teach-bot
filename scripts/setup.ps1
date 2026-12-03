<#
.SYNOPSIS
    元·智体首次环境准备：conda 环境 + 后端依赖 + 前端依赖 + 配置文件。

.DESCRIPTION
    幂等，可反复执行：已存在的环境不会重建，已装的依赖走 pip / npm 自身的
    增量逻辑。换机器、拉新分支或依赖有更新时重跑一遍即可。

.PARAMETER Recreate
    先删除同名 conda 环境再重建。依赖装坏了、Python 版本要换时用。

.PARAMETER SkipFrontend
    只准备后端。

.PARAMETER SkipBackend
    只准备前端。

.EXAMPLE
    .\scripts\setup.ps1
#>
[CmdletBinding()]
param(
    [switch]$Recreate,
    [switch]$SkipFrontend,
    [switch]$SkipBackend
)

. (Join-Path $PSScriptRoot 'common.ps1')

# 与 CLAUDE.md 一致：Python 3.10+，本项目在 3.13 上验证
$PythonVersion = '3.13'

Write-Host ""
Write-Host "  元·智体 Meta-Agent  —  环境准备" -ForegroundColor White
Write-Host "  仓库 $RepoRoot" -ForegroundColor DarkGray

# ============================ 后端 ============================
if (-not $SkipBackend) {

    Write-Step "conda 环境 '$CondaEnvName'"
    if (-not (Get-Command conda -ErrorAction SilentlyContinue)) {
        Write-Fail "未找到 conda 命令"
        Write-Info "请先安装 Anaconda / Miniconda，并确保 conda 在 PATH 中。"
        Write-Info "若不想用 conda，可手动建 venv 后跳过本步："
        Write-Info "    cd backend; python -m venv .venv; .venv\Scripts\activate; pip install -r requirements.txt"
        exit 1
    }

    if ($Recreate) {
        Write-Info "删除旧环境 ..."
        conda env remove -n $CondaEnvName -y
    }

    $python = Resolve-ProjectPython
    if ($python) {
        Write-Ok "环境已存在"
    } else {
        Write-Info "创建环境（Python $PythonVersion），这一步比较慢 ..."
        conda create -n $CondaEnvName "python=$PythonVersion" -y
        if ($LASTEXITCODE -ne 0) { Write-Fail "conda 环境创建失败"; exit 1 }
        $python = Resolve-ProjectPython
        if (-not $python) { Write-Fail "环境已创建但仍定位不到 python.exe"; exit 1 }
        Write-Ok "环境已创建"
    }
    Write-Info $python

    Write-Step "后端依赖（pip）"
    $req = Join-Path $BackendDir 'requirements.txt'
    & $python -m pip install -r $req --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) {
        Write-Fail "pip install 失败"
        Write-Info "国内网络慢可加镜像重试："
        Write-Info "    $python -m pip install -r `"$req`" -i https://pypi.tuna.tsinghua.edu.cn/simple"
        exit 1
    }

    $missing = Get-MissingPyPackages -Python $python
    if ($missing.Count -gt 0) {
        Write-Fail "装完仍缺：$($missing -join ', ')"
        exit 1
    }
    Write-Ok "后端依赖齐备"

    Write-Step "后端配置 backend/.env"
    if (Initialize-BackendEnv) { Write-Ok "已存在，保持不动" }
}

# ============================ 前端 ============================
if (-not $SkipFrontend) {

    Write-Step "Node 运行时"
    $node = Test-NodeVersion
    if (-not $node.Ok) {
        Write-Fail "Node 版本不满足要求：$($node.Version)（需要 ^20.19 或 >=22.12）"
        if ($node.Path) { Write-Info "当前解析到：$($node.Path)" }
        Write-Info "Windows 上装过 DevEco Studio 等 IDE 时，它们自带的 Node 18 会写进"
        Write-Info "「系统级」PATH 并盖过用户级。把你的 Node 目录在系统环境变量 PATH 中"
        Write-Info "上移到那些 IDE 路径之前，然后重开终端。"
        exit 1
    }
    Write-Ok "Node $($node.Version)"

    Write-Step "前端依赖（npm install）"
    Set-Location $FrontendDir
    npm install
    if ($LASTEXITCODE -ne 0) { Write-Fail "npm install 失败"; exit 1 }
    Write-Ok "前端依赖齐备"
}

# ============================ 收尾 ============================
Set-Location $RepoRoot
$port = Get-BackendPort

Write-Step "准备完成"
Write-Info "一键启动      : .\scripts\start-all.ps1     （或双击根目录的 start.cmd）"
Write-Info "只起后端      : .\scripts\start-backend.ps1"
Write-Info "只起前端      : .\scripts\start-frontend.ps1"
Write-Info "停止服务      : .\scripts\stop-all.ps1"
Write-Info ""
Write-Info "后端端口 $port 取自 frontend/.env.development 的 VITE_PROXY_TARGET，"
Write-Info "改端口时只需改那一处，脚本会跟着走。"
Write-Host ""
