<#
.SYNOPSIS
    一键拉起元·智体前后端（各开一个窗口），等后端就绪后打开浏览器。

.DESCRIPTION
    启动顺序遵循 CLAUDE.md：先后端、再前端。后端在新窗口启动后会轮询
    /api/health，确认真正就绪才拉前端，避免前端先起来打一串失败请求。

.PARAMETER Port
    后端端口。默认取 frontend/.env.development 的 VITE_PROXY_TARGET。

.PARAMETER NoBrowser
    就绪后不自动打开浏览器。

.PARAMETER NoReload
    后端关闭热重载，透传给 start-backend.ps1。

.EXAMPLE
    .\scripts\start-all.ps1
#>
[CmdletBinding()]
param(
    [int]$Port,
    [switch]$NoBrowser,
    [switch]$NoReload
)

. (Join-Path $PSScriptRoot 'common.ps1')

if (-not $PSBoundParameters.ContainsKey('Port')) { $Port = Get-BackendPort }

Write-Host ""
Write-Host "  元·智体 Meta-Agent  —  本地开发环境" -ForegroundColor White
Write-Host "  仓库 $RepoRoot" -ForegroundColor DarkGray

# ---------------------------- 后端 ----------------------------
Write-Step "后端"

if (Test-BackendHealth -Port $Port) {
    Write-Ok "端口 $Port 上已有本项目后端在运行，直接复用"
} else {
    if (Test-PortInUse -Port $Port) {
        Write-Fail "端口 $Port 被其他程序占用：$(Get-PortOwnerText -Port $Port)"
        Write-Info "换端口重来：.\scripts\start-all.ps1 -Port 8002"
        Write-Info "（同时把 frontend/.env.development 的 VITE_PROXY_TARGET 改成同一端口）"
        exit 1
    }

    $backendScript = Join-Path $PSScriptRoot 'start-backend.ps1'
    $inner = "& '$backendScript' -Port $Port"
    if ($NoReload) { $inner += ' -NoReload' }

    Write-Info "在新窗口启动 uvicorn ..."
    Start-Process -FilePath 'powershell.exe' `
                  -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', $inner) `
                  -WorkingDirectory $RepoRoot | Out-Null

    Write-Info "等待后端就绪（首次启动要建表 + 写种子数据，可能要十几秒）..."
    if (-not (Wait-BackendReady -Port $Port -TimeoutSec 90)) {
        Write-Fail "后端 90 秒内未就绪，请查看新开的后端窗口里的报错"
        exit 1
    }
    Write-Ok "后端已就绪 http://127.0.0.1:$Port"
}

# ---------------------------- 前端 ----------------------------
Write-Step "前端"

if (Test-PortInUse -Port $FrontendPort) {
    Write-Ok "端口 $FrontendPort 已在监听，视为 dev server 已启动"
} else {
    $frontendScript = Join-Path $PSScriptRoot 'start-frontend.ps1'
    Write-Info "在新窗口启动 Vite ..."
    Start-Process -FilePath 'powershell.exe' `
                  -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', "& '$frontendScript'") `
                  -WorkingDirectory $RepoRoot | Out-Null

    Write-Info "等待 dev server 起来（首次可能要装依赖，耐心等）..."
    if (-not (Wait-PortListening -Port $FrontendPort -TimeoutSec 180)) {
        Write-Fail "前端 180 秒内未监听 $FrontendPort，请查看新开的前端窗口里的报错"
        exit 1
    }
    Write-Ok "前端已就绪"
}

# ---------------------------- 收尾 ----------------------------
$appUrl = "http://localhost:$FrontendPort"

Write-Step "就绪"
Write-Info "应用      : $appUrl"
Write-Info "接口文档  : http://127.0.0.1:$Port/docs"
Write-Info "停止服务  : .\scripts\stop-all.ps1   （或直接关掉那两个窗口）"

if (-not $NoBrowser) { Start-Process $appUrl | Out-Null }
Write-Host ""
