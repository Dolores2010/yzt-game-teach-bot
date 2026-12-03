<#
.SYNOPSIS
    启动元·智体前端（Vite dev server）。

.DESCRIPTION
    校验 Node 版本与依赖，提示当前的代理配置，然后前台启动 Vite。
    按 Ctrl+C 停止。

.PARAMETER Install
    强制先执行 npm install（依赖有更新时用）。

.EXAMPLE
    .\scripts\start-frontend.ps1
#>
[CmdletBinding()]
param(
    [switch]$Install
)

. (Join-Path $PSScriptRoot 'common.ps1')

Write-Step "预检前端运行环境"

# --- Node 版本 ---
$node = Test-NodeVersion
if (-not $node.Ok) {
    Write-Fail "Node 版本不满足要求：$($node.Version)（需要 ^20.19 或 >=22.12）"
    if ($node.Path) { Write-Info "当前解析到：$($node.Path)" }
    Write-Info "Windows 上装过 DevEco Studio 等 IDE 时，它们自带的 Node 18 会写进"
    Write-Info "「系统级」PATH 并盖过用户级。把你的 Node 目录在系统环境变量 PATH 中"
    Write-Info "上移到那些 IDE 路径之前，然后重开终端（已开的终端继承旧环境，改了不生效）。"
    exit 1
}
Write-Ok "Node $($node.Version)"

# --- 依赖 ---
$needInstall = $Install -or -not (Test-Path (Join-Path $FrontendDir 'node_modules'))
if ($needInstall) {
    Write-Step "安装前端依赖（npm install）"
    Set-Location $FrontendDir
    npm install
    if ($LASTEXITCODE -ne 0) { Write-Fail "npm install 失败"; exit 1 }
}
Write-Ok "依赖齐备"

# --- 配置回显：把「连的是谁」说清楚，省去猜 ---
$proxy = "http://127.0.0.1:$(Get-BackendPort)"
Write-Ok "代理目标 $proxy"
$backendPort = Get-BackendPort
if (-not (Test-BackendHealth -Port $backendPort)) {
    Write-Note "后端 $proxy 暂未响应，页面上的接口会报错"
    Write-Info "另开一个终端运行：.\scripts\start-backend.ps1"
    Write-Info "或改用 .\scripts\start-all.ps1 一次拉起前后端"
}

Write-Step "启动前端  http://localhost:$FrontendPort"
Write-Info "按 Ctrl+C 停止"

Set-Location $FrontendDir
npm run dev
exit $LASTEXITCODE
