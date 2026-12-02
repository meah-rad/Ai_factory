#requires -Version 5.1
<#
    一键自检：验证 Day 1–2 验收标准
      1) docker compose 配置语法
      2) 四个服务容器全部 running（且 healthy）
      3) 文档一致性（ADR 文件存在、MODULES 含 M11、无陈旧 M01–M10 引用）
      4) 后端 /health 返回 200，database / redis 均 ok
      5) 前端 / 307 到默认语言；注册表里每种语言的首页与登录页都 200 且渲染本国词典
      6) 语言资源一致性（注册表 ↔ 词典 ↔ 静态桥接文件 ↔ key 集合）

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
           （本机只有 Windows PowerShell 5.1，没有 pwsh 7）
    退出码：0 全通过；1 有失败
#>

$ErrorActionPreference = 'Stop'
# PowerShell 5.1 控制台默认按 GBK 输出，UTF-8 的语言名会显示成乱码
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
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

    Test-Step '前端三语页面' {
        # 语言清单从注册表快照读取：新增语言后这里自动多测一种，不用改脚本
        $snapshot = Get-Content 'frontend/config/locales.json' -Raw -Encoding UTF8 | ConvertFrom-Json
        $defaultCode = [string]$snapshot.default_locale

        $rootCode = (curl.exe -s -o NUL -w '%{http_code}' 'http://localhost:3000/')
        if ($rootCode -ne '307') { throw "/ 应 307 到默认语言，实际 $rootCode" }

        foreach ($item in @($snapshot.items)) {
            $code = [string]$item.code
            $messages = Get-Content "frontend/messages/$code.json" -Raw -Encoding UTF8 | ConvertFrom-Json
            $resp = Invoke-WebRequest -Uri "http://localhost:3000/$code" -UseBasicParsing -TimeoutSec 20
            if ($resp.StatusCode -ne 200) { throw "/$code HTTP $($resp.StatusCode)" }
            if ($resp.Content -notmatch "lang=`"$([regex]::Escape($code))`"") { throw "/$code 的 <html lang> 不正确" }
            if (-not $resp.Content.Contains([string]$messages.home.badge)) { throw "/$code 未渲染该语言词典内容" }
            $login = Invoke-WebRequest -Uri "http://localhost:3000/$code/login" -UseBasicParsing -TimeoutSec 20
            if ($login.StatusCode -ne 200) { throw "/$code/login HTTP $($login.StatusCode)" }
            Write-Host "    /$code 与 /$code/login OK（$($item.english_name)）"
        }
        if (-not $defaultCode) { throw '快照缺少 default_locale' }
    }

    Test-Step '语言资源一致性' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-i18n.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-i18n.ps1 退出码 $LASTEXITCODE" }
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
