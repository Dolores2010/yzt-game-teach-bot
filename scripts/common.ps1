<#
.SYNOPSIS
    元·智体项目脚本公共函数库。

.DESCRIPTION
    由 scripts/ 下其余脚本以 dot-source 方式引入，提供路径解析、端口探测、
    Python 解释器定位、依赖预检等共用能力。本文件不应被直接运行。
#>

$ErrorActionPreference = 'Stop'

# ---------------------------- 路径与常量 ----------------------------

# 脚本位于 <repo>/scripts/，上一级即仓库根目录
$RepoRoot    = Split-Path -Parent $PSScriptRoot
$BackendDir  = Join-Path $RepoRoot 'backend'
$FrontendDir = Join-Path $RepoRoot 'frontend'

# conda 环境名，与 README / CLAUDE.md 保持一致
$CondaEnvName = 'yzt-game-teach-bot'

# 前端 dev server 端口：vite.config.ts 未覆盖 server.port，取 Vite 默认值
$FrontendPort = 5173

# ---------------------------- 控制台输出 ----------------------------

function Write-Step { param([string]$Message) Write-Host ""; Write-Host "==> $Message" -ForegroundColor Cyan }
function Write-Ok   { param([string]$Message) Write-Host "    [OK]   $Message" -ForegroundColor Green }
function Write-Note { param([string]$Message) Write-Host "    [提示] $Message" -ForegroundColor Yellow }
function Write-Fail { param([string]$Message) Write-Host "    [错误] $Message" -ForegroundColor Red }
function Write-Info { param([string]$Message) Write-Host "    $Message" -ForegroundColor Gray }

# ---------------------------- 端口 ----------------------------

<#
.SYNOPSIS
    从 frontend/.env.development 的 VITE_PROXY_TARGET 解析后端端口。
.DESCRIPTION
    以前端代理目标为唯一事实来源，避免「后端起在 8001、前端仍代理 8000」
    这类端口不一致导致的整站 404。解析失败时回落 8000。
#>
function Get-BackendPort {
    $envFile = Join-Path $FrontendDir '.env.development'
    if (Test-Path $envFile) {
        $hit = Select-String -Path $envFile -Pattern '^\s*VITE_PROXY_TARGET\s*=\s*(\S+)' | Select-Object -First 1
        if ($hit -and $hit.Matches[0].Groups[1].Value -match ':(\d+)') {
            return [int]$Matches[1]
        }
    }
    return 8000
}

<# 端口是否已有进程监听 #>
function Test-PortInUse {
    param([Parameter(Mandatory)][int]$Port)
    $conn = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    return [bool]$conn
}

<# 返回占用端口的进程描述，用于报错时指名道姓 #>
function Get-PortOwnerText {
    param([Parameter(Mandatory)][int]$Port)
    $conn = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $conn) { return '（无）' }
    $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
    if ($proc) { return "pid=$($proc.Id) $($proc.ProcessName)" }
    return "pid=$($conn.OwningProcess)"
}

<#
.SYNOPSIS
    探测指定端口上是否是本项目的后端。
.DESCRIPTION
    Docker Desktop / WSL 的端口转发常年占着 8000，端口能连上但返回的不是我们的
    服务，表现为前端所有 /api/* 请求 404。因此不能只看端口通不通，必须校验
    /api/health 的响应体。
#>
function Test-BackendHealth {
    param([Parameter(Mandatory)][int]$Port, [int]$TimeoutSec = 3)
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" `
                                  -TimeoutSec $TimeoutSec -UseBasicParsing
        return ($resp.StatusCode -eq 200 -and $resp.Content -match '"status"\s*:\s*"ok"')
    } catch {
        return $false
    }
}

<# 轮询等待后端就绪，返回是否在超时前起来 #>
function Wait-BackendReady {
    param([Parameter(Mandatory)][int]$Port, [int]$TimeoutSec = 90)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if (Test-BackendHealth -Port $Port -TimeoutSec 2) { return $true }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

<# 轮询等待任意端口开始监听（用于前端 dev server） #>
function Wait-PortListening {
    param([Parameter(Mandatory)][int]$Port, [int]$TimeoutSec = 120)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if (Test-PortInUse -Port $Port) { return $true }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

# ---------------------------- Python ----------------------------

<#
.SYNOPSIS
    定位 conda 环境 yzt-game-teach-bot 的 python.exe。
.DESCRIPTION
    直接拿解释器绝对路径调用，而非在脚本里 conda activate——后者要求当前 shell
    已执行过 conda init，在「右键运行脚本」「双击 cmd」等场景下并不成立。
    找不到时返回 $null，由调用方给出可操作的提示。
#>
function Resolve-ProjectPython {
    # 1) 当前 shell 已激活目标环境
    if ($env:CONDA_PREFIX -and (Split-Path $env:CONDA_PREFIX -Leaf) -eq $CondaEnvName) {
        $p = Join-Path $env:CONDA_PREFIX 'python.exe'
        if (Test-Path $p) { return $p }
    }
    # 2) 通过 conda 自报的 base 目录推算（走 cmd 重定向，规避 PS 对原生 stderr 的包装）
    if (Get-Command conda -ErrorAction SilentlyContinue) {
        $base = (cmd /c 'conda info --base 2>nul') | Where-Object { $_ } | Select-Object -Last 1
        if ($base) {
            $p = Join-Path $base.Trim() "envs\$CondaEnvName\python.exe"
            if (Test-Path $p) { return $p }
        }
    }
    # 3) 常见安装位置兜底
    $guesses = @("$env:USERPROFILE\anaconda3", "$env:USERPROFILE\miniconda3",
                 'C:\ProgramData\anaconda3', 'C:\ProgramData\miniconda3',
                 'D:\ProgramData\anaconda3', 'D:\ProgramData\miniconda3')
    foreach ($g in $guesses) {
        $p = Join-Path $g "envs\$CondaEnvName\python.exe"
        if (Test-Path $p) { return $p }
    }
    return $null
}

<# 校验后端依赖已装齐，缺失时返回缺失包名列表 #>
function Get-MissingPyPackages {
    param([Parameter(Mandatory)][string]$Python)
    # 探针内一律用单引号：PowerShell 向原生程序传参时会吞掉双引号，
    # 双引号写法会让 python 收到残缺的源码而报 SyntaxError。
    $probe = @'
import importlib.util
mods = ['fastapi', 'uvicorn', 'sqlalchemy', 'chromadb', 'jwt', 'bcrypt', 'openai', 'httpx']
for m in mods:
    if importlib.util.find_spec(m) is None:
        print(m)
'@
    $out = & $Python -c $probe
    if ($LASTEXITCODE -ne 0) { return @('<解释器调用失败>') }
    return @($out | Where-Object { $_ -and $_.Trim() } | ForEach-Object { $_.Trim() })
}

# ---------------------------- Node ----------------------------

<#
.SYNOPSIS
    校验 Node 版本满足 Vite 8 要求（^20.19 || >=22.12）。
.DESCRIPTION
    Windows 上装过 DevEco Studio 等 IDE 时，它们自带的 Node 18 会被写进系统级
    PATH 并盖过用户级，是本项目最常见的「npm run dev 直接报 CustomEvent
    is not defined」的成因，所以单独检查并给出定位方法。
#>
function Test-NodeVersion {
    $node = Get-Command node -ErrorAction SilentlyContinue
    if (-not $node) {
        return [pscustomobject]@{ Ok = $false; Version = '<未安装>'; Path = '' }
    }
    $raw = (& node -v).Trim()          # 形如 v22.13.0
    $ok = $false
    if ($raw -match '^v(\d+)\.(\d+)\.') {
        $major = [int]$Matches[1]; $minor = [int]$Matches[2]
        $ok = ($major -ge 23) -or ($major -eq 22 -and $minor -ge 12) -or ($major -eq 20 -and $minor -ge 19)
    }
    return [pscustomobject]@{ Ok = $ok; Version = $raw; Path = $node.Source }
}

# ---------------------------- 配置文件 ----------------------------

<#
.SYNOPSIS
    确保 backend/.env 存在；缺失时从 .env.example 生成。
.OUTPUTS
    $true = 文件已就绪；$false = 新建了模板，需要用户填密钥。
#>
function Initialize-BackendEnv {
    $envPath = Join-Path $BackendDir '.env'
    if (Test-Path $envPath) { return $true }

    $tpl = Join-Path $BackendDir '.env.example'
    if (-not (Test-Path $tpl)) {
        Write-Fail "backend/.env 与 backend/.env.example 均不存在，无法生成配置"
        return $false
    }
    Copy-Item $tpl $envPath
    Write-Note "已从 .env.example 生成 backend/.env"
    Write-Info "该文件已被 .gitignore 排除，不会入库。若要用远程大模型，"
    Write-Info "需填写 LLM_API_KEY 并把 CHAT_BACKEND / EMBEDDING_BACKEND 改为 remote；"
    Write-Info "保持默认的 local 则完全离线运行，无需密钥。"
    return $false
}
