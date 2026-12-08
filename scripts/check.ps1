#requires -Version 5.1
<#
    一键自检：验证 Day 1–28 验收标准
      1) docker compose 配置语法
      2) 七个服务容器全部 running（且 healthy）
      3) 文档一致性（ADR 文件存在、MODULES 含 M11/M12、无陈旧 M01–M10 引用）
      4) 后端 /health 返回 200，database / redis 均 ok
      5) 前端 / 307 到默认语言；注册表里每种语言的首页、登录页、注册页、项目页都 200 且渲染本国词典
      6) 语言资源一致性（注册表 ↔ 词典 ↔ 静态桥接文件 ↔ key 集合）
      7) 后端分层契约（import-linter：core 不依赖业务模块、api 不碰 repo）
      8) 认证与权限（注册/登录/刷新轮换与复用检测/团队隔离/RBAC/限流）
      9) 项目管理（需求版本栈/状态机/软删除/跨团队隔离）
     10) 开发工作区与沙箱（文件读写/路径防护/Git/命令白名单/归档只读）

     11) 模型接入与计量（多供应商/密钥加密/连接测试/Token 计量/团队隔离）
     12) Agent 框架（模板/版本不可变/结构化执行/启停/团队隔离）
     13) 任务编排（DAG）（四角色协作/状态流转/有限重试/取消/团队隔离）
     14) Skill 中心（SKILL.md 解析/不可变版本/启停/绑定 Agent/注入执行/团队隔离）
     15) 工具调用（7 个工具/白名单/步数预算/审计/项目隔离/真实改文件）
     16) 开发流水线（四角色/平台测试/自动修复/阶段留痕/并发互斥/团队隔离）
     17) 工作区可视化（目录树/编辑保存/Git diff/状态/提交后干净/路径防越界）
     18) 测试中心（真实运行/用例解析/失败归因/通过率趋势/团队隔离）
     19) 构建系统（Dockerfile 模板/真实镜像/构建日志/失败收敛/版本自增/团队隔离）
     20) 应用部署（目标/版本/真实容器/Traefik 路由/启停/冲突与隔离）
     21) 运行与使用分析（容器状态/采样/日志/重启 / access.log 采集 / PV·UV·评分）
     22) 回滚与资源上限（v1→v2→回滚 / 容器限制 inspect / 巡检 dry-run / 隔离）
     23) 端到端生产（八段审计 / 端口与 Traefik / 容器上限 / 取消与重试 / 隔离）
     24) 权限与项目白名单（四账号 / deploy:execute / 名单外 404 / scorecard 与 CSV 两档）
     25) 成本与可观测性（价格快照 / 成本估算 / Agent 归因 / 项目成本视图 / Prometheus）
     26) 模板中心（三内置模板 / 实例化 / 构建部署 / aif_sid beacon / 复制 / 套用）
     27) 应用市场（上架 / 搜索 / 详情计数 / 复制安装 / 下架与重新上架 / 私有可见性）
     28) 性能、日志与留存（小并发压测 / 日志轮转与指标 / 索引 / 30 天保留清理）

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

        $expected = @('postgres', 'redis', 'sandbox', 'backend', 'frontend', 'builder', 'traefik')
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
            'docs/architecture/ADR-016-app-usage-analytics.md',
            'docs/architecture/ADR-035-production-pipeline.md',
            'docs/architecture/ADR-036-team-permissions-and-project-members.md',
            'docs/architecture/ADR-037-model-cost-and-observability.md',
            'docs/architecture/ADR-038-template-catalog.md',
            'docs/architecture/ADR-039-app-market.md',
            'docs/architecture/ADR-040-develop-visibility-and-ops-dashboard.md',
            'docs/architecture/ADR-041-security-audit-and-containment.md',
            'docs/architecture/ADR-042-recovery-and-backup.md',
            'docs/architecture/ADR-043-performance-and-log-retention.md',
            'docs/DEPLOYMENT.md',
            'docs/USER_GUIDE.md',
            'docs/DEMO.md',
            'docs/RELEASE_NOTES-v1.0.0.md',
            'docs/openapi.json'
        )) {
            if (-not (Test-Path $f)) { throw "缺少文档 $f" }
        }
        $readme = Get-Content 'README.md' -Raw -Encoding UTF8
        if ($readme -notmatch 'v1\.0\.0') { throw 'README.md 未标注 v1.0.0' }
        $modules = Get-Content 'MODULES.md' -Raw -Encoding UTF8
        if ($modules -notmatch 'M11') { throw 'MODULES.md 未包含 M11 契约' }
        if ($modules -notmatch 'M12') { throw 'MODULES.md 未包含 M12 契约' }
        if ($modules -notmatch 'm02_project_members') { throw 'MODULES.md 未包含项目成员白名单契约' }
        if ($modules -notmatch 'm10_market_apps') { throw 'MODULES.md 未包含应用市场契约' }
        if ($modules -notmatch 'm05_project_skills') { throw 'MODULES.md 未包含项目 Skill 绑定契约' }
        if ($modules -notmatch 'm01_audit_logs') { throw 'MODULES.md 未包含审计日志契约' }
        $arch = Get-Content 'ARCHITECTURE.md' -Raw -Encoding UTF8
        if ($arch -notmatch 'ADR-16') { throw 'ARCHITECTURE.md 未登记 ADR-16' }
        if ($arch -notmatch 'ADR-35') { throw 'ARCHITECTURE.md 未登记 ADR-35' }
        if ($arch -notmatch 'ADR-40') { throw 'ARCHITECTURE.md 未登记 ADR-40' }
        if ($arch -notmatch 'ADR-37') { throw 'ARCHITECTURE.md 未登记 ADR-37' }
        if ($arch -notmatch 'ADR-39') { throw 'ARCHITECTURE.md 未登记 ADR-39' }
        if ($arch -notmatch 'ADR-41') { throw 'ARCHITECTURE.md 未登记 ADR-41' }
        if ($arch -notmatch 'ADR-42') { throw 'ARCHITECTURE.md 未登记 ADR-42' }
        if ($arch -notmatch 'ADR-43') { throw 'ARCHITECTURE.md 未登记 ADR-43' }
        if ($modules -notmatch 'analytics/retention') { throw 'MODULES.md 未包含访问数据保留契约' }
        if ($modules -notmatch 'cost_usd') { throw 'MODULES.md 未包含用量成本契约' }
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
            $register = Invoke-WebRequest -Uri "http://localhost:3000/$code/register" -UseBasicParsing -TimeoutSec 20
            if ($register.StatusCode -ne 200) { throw "/$code/register HTTP $($register.StatusCode)" }
            $projects = Invoke-WebRequest -Uri "http://localhost:3000/$code/projects" -UseBasicParsing -TimeoutSec 20
            if ($projects.StatusCode -ne 200) { throw "/$code/projects HTTP $($projects.StatusCode)" }
            if (-not $projects.Content.Contains([string]$messages.projects.subtitle)) { throw "/$code/projects 未渲染该语言词典内容" }
            $newProject = Invoke-WebRequest -Uri "http://localhost:3000/$code/projects/new" -UseBasicParsing -TimeoutSec 20
            if ($newProject.StatusCode -ne 200) { throw "/$code/projects/new HTTP $($newProject.StatusCode)" }
            $providers = Invoke-WebRequest -Uri "http://localhost:3000/$code/settings/providers" -UseBasicParsing -TimeoutSec 20
            if ($providers.StatusCode -ne 200) { throw "/$code/settings/providers HTTP $($providers.StatusCode)" }
            if (-not $providers.Content.Contains([string]$messages.models.subtitle)) { throw "/$code/settings/providers 未渲染该语言词典内容" }
            $agentsPage = Invoke-WebRequest -Uri "http://localhost:3000/$code/settings/agents" -UseBasicParsing -TimeoutSec 20
            if ($agentsPage.StatusCode -ne 200) { throw "/$code/settings/agents HTTP $($agentsPage.StatusCode)" }
            $graphsPage = Invoke-WebRequest -Uri "http://localhost:3000/$code/graphs" -UseBasicParsing -TimeoutSec 20
            if ($graphsPage.StatusCode -ne 200) { throw "/$code/graphs HTTP $($graphsPage.StatusCode)" }
            if (-not $graphsPage.Content.Contains([string]$messages.graphs.title)) { throw "/$code/graphs 未渲染该语言词典内容" }
            $skillsPage = Invoke-WebRequest -Uri "http://localhost:3000/$code/settings/skills" -UseBasicParsing -TimeoutSec 20
            if ($skillsPage.StatusCode -ne 200) { throw "/$code/settings/skills HTTP $($skillsPage.StatusCode)" }
            if (-not $skillsPage.Content.Contains([string]$messages.skills.title)) { throw "/$code/settings/skills 未渲染该语言词典内容" }
            Write-Host "    /$code、/$code/login、/$code/register、/$code/projects、/$code/settings/providers、/$code/settings/agents、/$code/settings/skills、/$code/graphs OK（$($item.english_name)）"
        }
        if (-not $defaultCode) { throw '快照缺少 default_locale' }
    }

    Test-Step '语言资源一致性' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-i18n.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-i18n.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '后端分层契约' {
        $out = (docker compose exec -T backend lint-imports 2>&1 | Out-String)
        if ($LASTEXITCODE -ne 0) { throw "lint-imports 退出码 $LASTEXITCODE`n$out" }
        if ($out -notmatch 'Contracts: \d+ kept, 0 broken') { throw "契约结果异常：$out" }
        Write-Host ('    ' + (($out -split "`r?`n") | Where-Object { $_ -match 'Contracts: ' }))
    }

    Test-Step '认证与权限' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-auth.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-auth.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '项目管理' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-project.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-project.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '开发工作区与沙箱' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-workspace.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-workspace.ps1 退出码 $LASTEXITCODE" }
    }

    # 依赖 .secrets/providers.local.json 里的真实供应商凭据；缺少文件时脚本会明确报错而不是静默跳过
    Test-Step '模型接入与计量' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-models.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-models.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step 'Agent 框架' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-agents.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-agents.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '任务编排（DAG）' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-graph.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-graph.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step 'Skill 中心' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-skills.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-skills.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '工具调用' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-tools.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-tools.ps1 退出码 $LASTEXITCODE" }
    }
    Test-Step '开发流水线' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day12.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day12.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '工作区可视化' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day13.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day13.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '测试中心' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day14.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day14.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '构建系统' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day15.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day15.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '应用部署' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day16.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day16.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '运行与使用分析' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day17.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day17.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '回滚与资源上限' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day18.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day18.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '端到端生产' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day19.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day19.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '权限与项目白名单' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day20.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day20.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '成本与可观测性' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day21.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day21.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '模板中心' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day22.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day22.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '应用市场' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day23.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day23.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '开发可视化与运营看板' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day24.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day24.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '安全加固' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day26.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day26.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '异常恢复与备份' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day27.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day27.ps1 退出码 $LASTEXITCODE" }
    }

    Test-Step '性能、日志与留存' {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'check-day28.ps1')
        if ($LASTEXITCODE -ne 0) { throw "check-day28.ps1 退出码 $LASTEXITCODE" }
    }
}finally {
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
