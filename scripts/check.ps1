#requires -Version 5.1
<#
    一键自检：验证 Day 1 验收标准
      1) docker compose 配置语法
      2) 四个服务容器全部 running（且 healthy）
      3) 文档一致性（ADR 文件存在、MODULES 含 M11、无陈旧 M01–M10 引用）
      4) 后端 /health 返回 200，database / redis 均 ok
      5) 前端首页返回 200

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
           （本机只有 Windows PowerShell 5.1，没有 pwsh 7）
    退出码：0 全通过；1 有失败
#>

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root

$failures = New-Object System.Collections.Generic.List[string]

function Test-Step {
    param([string]$Name, [scriptblock]$Body)
    Write-Host "==> $Name" -ForegroundColor Cyan
    try {
        & $Body
        Write-Host "    OK" -ForegroundColor Green
    } catch {
        Write-Host "    FAIL: $($_.Exception.Message)" -ForegroundColor Red
        $script:failures.Add("$Name :: $($_.Exception.Message)")
    }
}

try {
    Test-Step 'docker compose 配置校验' {
        docker compose config --quiet
        if ($LASTEXITCODE -ne 0) { throw 'docker compose config 返回非 0' }
    }

    Test-Step '服务容器状态' {
        $json = docker compose ps --format json | Out-String
        # Compose v2 输出可能是多行 JSON 对象流，逐行解析
        $rows = @()
        foreach ($line in ($json -split "`r?`n")) {
            if ($line.Trim()) { $rows += ($line | ConvertFrom-Json) }
        }
        if (-not $rows -or $rows.Count -eq 0) { throw '没有运行中的容器（先执行 docker compose up -d）' }

        $expected = @('postgres', 'redis', 'backend', 'frontend')
        foreach ($name in $expected) {
            $svc = $rows | Where-Object { $_.Service -eq $name }
            if (-not $svc) { throw "缺少服务 $name" }
            if ($svc.State -ne 'running') { throw "$name 状态为 $($svc.State)" }
            if ($svc.Health -and $svc.Health -ne 'healthy') { throw "$name 健康状态为 $($svc.Health)" }
        }
    }

    Test-Step '文档一致性' {
        # Day 1 追加需求（ADR-015 三语 / ADR-016 使用分析）留在文档里的契约
        foreach ($f in @(
            'docs/architecture/ADR-015-i18n-multilingual.md',
            'docs/architecture/ADR-016-app-usage-analytics.md'
        )) {
            if (-not (Test-Path $f)) { throw "缺少文档 $f" }
        }
        $modules = Get-Content 'MODULES.md' -Raw -Encoding UTF8
        if ($modules -notmatch 'M11') { throw 'MODULES.md 未包含 M11 契约' }
        $arch = Get-Content 'ARCHITECTURE.md' -Raw -Encoding UTF8
        if ($arch -notmatch 'ADR-16') { throw 'ARCHITECTURE.md 未登记 ADR-16' }
        # CHANGELOG 的历史条目允许保留旧口径，其余文档不得再有 M01–M10
        $stale = Select-String -Path 'ARCHITECTURE.md', 'MODULES.md', 'README.md', 'ROADMAP.md', 'API_CONVENTIONS.md' `
            -Pattern 'M01–M10' -SimpleMatch
        if ($stale) { throw "仍有陈旧引用：$($stale[0].Path):$($stale[0].LineNumber)" }
    }
    Test-Step '后端 /health' {
        $resp = Invoke-WebRequest -Uri 'http://localhost:8000/health' -UseBasicParsing -TimeoutSec 10
        $body = $resp.Content | ConvertFrom-Json
        if ($body.status -ne 'ok') { throw "status=$($body.status)" }
        if ($body.checks.database -ne 'ok') { throw "database=$($body.checks.database)" }
        if ($body.checks.redis -ne 'ok') { throw "redis=$($body.checks.redis)" }
        Write-Host "    version=$($body.version) db=$($body.latency_ms.database)ms redis=$($body.latency_ms.redis)ms"
    }

    Test-Step '前端首页' {
        $resp = Invoke-WebRequest -Uri 'http://localhost:3000/' -UseBasicParsing -TimeoutSec 15
        if ($resp.StatusCode -ne 200) { throw "HTTP $($resp.StatusCode)" }
        if ($resp.Content -notmatch 'AI Software Factory') { throw '首页内容不含标题，可能渲染失败' }
    }
}
finally {
    Pop-Location
}

Write-Host ''
if ($failures.Count -gt 0) {
    Write-Host "自检失败 $($failures.Count) 项：" -ForegroundColor Red
    $failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}

Write-Host '自检全部通过 ✅' -ForegroundColor Green
exit 0
