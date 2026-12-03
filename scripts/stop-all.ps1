<#
.SYNOPSIS
    停止本机上由本项目占用的前后端进程。

.DESCRIPTION
    只处理两个端口：后端端口（默认取 VITE_PROXY_TARGET）与前端 5173。
    对每个端口找到监听进程，连同其子进程一并结束——uvicorn --reload 与
    Vite 都会派生子进程，只杀父进程会留下占着端口的孤儿。

    安全阀：默认只结束进程名为 python / node 的进程。若端口被别的程序占用
    （例如 Docker 的 8000 转发），脚本会指名道姓地报出来并跳过，除非显式 -Force。

.PARAMETER Port
    后端端口。默认取 frontend/.env.development 的 VITE_PROXY_TARGET。

.PARAMETER Force
    连非 python / node 的占用进程一并结束。慎用。

.EXAMPLE
    .\scripts\stop-all.ps1
#>
[CmdletBinding()]
param(
    [int]$Port,
    [switch]$Force
)

. (Join-Path $PSScriptRoot 'common.ps1')

if (-not $PSBoundParameters.ContainsKey('Port')) { $Port = Get-BackendPort }

# 允许结束的进程名白名单
$SafeNames = @('python', 'pythonw', 'node')

<# 递归收集某进程的全部后代，先子后父地结束 #>
function Get-DescendantPids {
    param([Parameter(Mandatory)][int]$ParentId)
    $result = @()
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId=$ParentId" -ErrorAction SilentlyContinue
    foreach ($c in $children) {
        $result += Get-DescendantPids -ParentId $c.ProcessId
        $result += [int]$c.ProcessId
    }
    return $result
}

function Stop-PortListener {
    param([Parameter(Mandatory)][int]$TargetPort, [Parameter(Mandatory)][string]$Label)

    $conns = Get-NetTCPConnection -State Listen -LocalPort $TargetPort -ErrorAction SilentlyContinue
    if (-not $conns) {
        Write-Info "$Label（端口 $TargetPort）：未在运行"
        return
    }

    # 注意：不要用 $pid 作循环变量，它是 PowerShell 的自动变量（当前进程 ID）
    foreach ($ownerPid in ($conns.OwningProcess | Sort-Object -Unique)) {
        $proc = Get-Process -Id $ownerPid -ErrorAction SilentlyContinue
        if (-not $proc) { continue }

        if (($SafeNames -notcontains $proc.ProcessName) -and (-not $Force)) {
            Write-Note "$Label（端口 $TargetPort）被 pid=$ownerPid $($proc.ProcessName) 占用，不在白名单，已跳过"
            Write-Info "确认要结束它请加 -Force"
            continue
        }

        # 先后代、后本体，避免子进程被 reparent 后继续占着端口
        foreach ($childPid in (Get-DescendantPids -ParentId $ownerPid)) {
            $child = Get-Process -Id $childPid -ErrorAction SilentlyContinue
            if ($child) {
                Write-Info "结束子进程 pid=$childPid $($child.ProcessName)"
                Stop-Process -Id $childPid -Force -ErrorAction SilentlyContinue
            }
        }
        Write-Ok "$Label 已停止：pid=$ownerPid $($proc.ProcessName)"
        Stop-Process -Id $ownerPid -Force -ErrorAction SilentlyContinue
    }
}

Write-Step "停止本项目服务"
Stop-PortListener -TargetPort $Port          -Label '后端'
Stop-PortListener -TargetPort $FrontendPort  -Label '前端'

Start-Sleep -Milliseconds 500
Write-Step "端口状态"
foreach ($p in @($Port, $FrontendPort)) {
    if (Test-PortInUse -Port $p) {
        Write-Note "端口 $p 仍被占用：$(Get-PortOwnerText -Port $p)"
    } else {
        Write-Ok "端口 $p 已释放"
    }
}
Write-Host ""
