#requires -Version 5.1
<#
    Day 29 干净安装验收编排。

    在主栈继续运行的前提下，生成一个完全隔离的临时 Compose 项目（默认名 farchclean）：
      - 独立容器名/数据卷/网络（farchclean-*）
      - 独立端口：Traefik 8088、后端 18000、前端 13000、应用 9200-9299
      - 空数据库（首次启动由 entrypoint 执行 alembic upgrade head）
    然后运行 check-day29.ps1 做真实业务验收，最后 down -v 清空临时栈，主栈不受影响。

    用法：
      powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\clean-deploy-acceptance.ps1
      powershell ... -KeepStack     # 失败时保留临时栈便于排查
#>
param(
    [switch]$KeepStack,
    [int]$HealthTimeoutSeconds = 240
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$root = Split-Path $PSScriptRoot -Parent
$work = Join-Path $root '.clean'
$project = 'farchclean'
New-Item -ItemType Directory -Path $work -Force | Out-Null

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Fail($msg) { Write-Host "FAILED: $msg" -ForegroundColor Red; exit 1 }
function DockerInspect([string]$Format, [string]$Name) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $value = (& docker inspect -f $Format $Name 2>$null)
    $ErrorActionPreference = $previous
    return ([string]$value).Trim()
}

# ---------- 端口占用检查 ----------
foreach ($port in 8088, 18000, 13000) {
    $busy = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
    if ($busy.Count -gt 0) { Fail "端口 $port 已被占用，无法启动独立验收栈" }
}

# ---------- 生成隔离 compose / env ----------
Step "生成隔离 Compose 项目：$project"
$source = Get-Content (Join-Path $root 'docker-compose.yml') -Raw -Encoding UTF8
$clean = $source.Replace('aif-', 'farchclean-')
$clean = $clean -replace '(?m)^name: farchclean$', "name: $project"
$contextRoot = ($root -replace '\\', '/').TrimEnd('/')
$clean = $clean.Replace('context: ./', "context: $contextRoot/")
if ($clean -notmatch 'name: farchclean-pgdata') { Fail 'compose 替换失败：卷名未隔离' }
if ($clean -match 'name: aif-pgdata') { Fail 'compose 替换失败：仍引用主栈卷' }
[System.IO.File]::WriteAllText((Join-Path $work 'docker-compose.yml'), $clean, (New-Object System.Text.UTF8Encoding($false)))

$envLines = [System.IO.File]::ReadAllLines((Join-Path $root '.env'), [System.Text.Encoding]::UTF8)
$overrides = [ordered]@{
    APP_VERSION = '1.0.0'
    TRAEFIK_HTTP_PORT = '8088'
    BACKEND_PORT = '18000'
    FRONTEND_PORT = '13000'
    DEPLOY_PORT_START = '9200'
    DEPLOY_PORT_END = '9299'
    DEPLOY_NETWORK = 'farchclean-edge'
    # Never copy the real platform administrator into a disposable stack.
    SUPERADMIN_EMAIL = ''
    SUPERADMIN_PASSWORD = ''
    SUPERADMIN_DISPLAY_NAME = ''
}
$kept = New-Object System.Collections.Generic.List[string]
foreach ($line in $envLines) {
    $key = ($line -split '=', 2)[0].Trim()
    if ($overrides.Contains($key)) { continue }
    $kept.Add($line)
}
foreach ($k in $overrides.Keys) { $kept.Add("$k=$($overrides[$k])") }
[System.IO.File]::WriteAllLines((Join-Path $work '.env'), $kept, (New-Object System.Text.UTF8Encoding($false)))

$composeArgs = @('compose', '-p', $project, '--env-file', (Join-Path $work '.env'), '-f', (Join-Path $work 'docker-compose.yml'))
$rendered = (& docker @composeArgs config 2>&1) -join "`n"
if ($LASTEXITCODE -ne 0) { Fail "compose config 失败：$rendered" }
if ($rendered -notmatch 'farchclean-pgdata') { Fail 'compose config 中卷名未隔离' }
if ($rendered -match 'aif-pgdata') { Fail 'compose config 仍引用 aif-pgdata' }

# ---------- 准备 1.0.0 镜像（复用本机已有 0.1.0 构建，不重新拉基础镜像） ----------
$version = '1.0.0'
foreach ($svc in @('backend', 'frontend', 'builder', 'sandbox')) {
    $target = "aifactory/$svc`:$version"
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & docker image inspect $target *> $null
    $exists = ($LASTEXITCODE -eq 0)
    if (-not $exists) {
        $source = "aifactory/$svc`:0.1.0"
        & docker image inspect $source *> $null
        $sourceExists = ($LASTEXITCODE -eq 0)
        if ($sourceExists) {
            & docker tag $source $target 2>$null
            $tagCode = $LASTEXITCODE
            if ($tagCode -ne 0) { Fail "标记镜像失败：$source -> $target" }
            Write-Host "  reused $source -> $target"
        }
    }
    $ErrorActionPreference = $previous
    if (-not $exists -and -not $sourceExists) { Fail "缺少镜像 $target，且本机没有 aifactory/$svc`:0.1.0 可复用" }
}

# ---------- 启动 ----------
$exitCode = 1
try {
    Step '启动独立栈（复用已有镜像；首次启动会执行数据库迁移）'
    & docker @composeArgs up -d --no-build
    if ($LASTEXITCODE -ne 0) { Fail 'docker compose up 失败' }

    $services = @('postgres', 'redis', 'sandbox', 'traefik', 'builder', 'backend', 'frontend')
    $deadline = (Get-Date).AddSeconds($HealthTimeoutSeconds)
    $pending = [System.Collections.Generic.HashSet[string]]::new([string[]]$services)
    while ((Get-Date) -lt $deadline -and $pending.Count -gt 0) {
        foreach ($svc in @($pending)) {
            $name = "farchclean-$svc"
            $state = DockerInspect '{{.State.Status}}' $name
            $health = DockerInspect '{{if .State.Health}}{{.State.Health.Status}}{{end}}' $name
            if ($state -eq 'running' -and ($health -eq 'healthy' -or $health -eq '')) { [void]$pending.Remove($svc) }
        }
        if ($pending.Count -gt 0) { Start-Sleep -Seconds 4 }
    }
    if ($pending.Count -gt 0) {
        & docker @composeArgs ps
        & docker @composeArgs logs --tail 60 backend frontend traefik
        Fail "服务未在 ${HealthTimeoutSeconds}s 内 healthy：$($pending -join ', ')"
    }
    Step '七个服务已 healthy'
    & docker @composeArgs ps

    Step '执行业务验收 check-day29.ps1'
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'scripts/check-day29.ps1') -Base 'http://localhost:18000' -Frontend 'http://localhost:13000'
    $exitCode = $LASTEXITCODE
}
finally {
    if ($KeepStack -and $exitCode -ne 0) {
        Write-Host "`n保留临时栈用于排查：docker @composeArgs ps / logs" -ForegroundColor Yellow
    }
    else {
        Step '清理独立栈（保留主栈数据卷）'
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & docker @composeArgs down -v --remove-orphans 2>$null
        $left = (& docker ps -a --filter "name=farchclean-" --format '{{.Names}}') -join ','
        $ErrorActionPreference = $previous
        if ($left) { Write-Host "警告：仍有残留容器 $left" -ForegroundColor Yellow }
    }
}

if ($exitCode -eq 0) { Write-Host "`nDay29 干净部署验收通过 ✅" -ForegroundColor Green }
else { Write-Host "`nDay29 干净部署验收失败 ❌" -ForegroundColor Red }
exit $exitCode
