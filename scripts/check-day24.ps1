#requires -Version 5.1
<#
    Day 24/25 自检：运营看板 + 增量开发 + 项目 Skill 绑定。
    - /analytics/overview 返回团队全部应用与成本字段
    - 项目 Skill 绑定/固定版本/启停/解绑
    - 开发运行带 requirement_id + incremental，可取消
    - 跨团队读项目 Skill 返回 404
    用法：powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day24.ps1
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d24-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null
$script:failures = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    $cmd = @('-s', '-o', $out, '-w', '%{http_code}', '-X', $Method, "$base$Path")
    if ($null -ne $Body) {
        $reqFile = Join-Path $tmp 'req.json'
        [System.IO.File]::WriteAllText($reqFile, ($Body | ConvertTo-Json -Compress -Depth 8), (New-Object System.Text.UTF8Encoding($false)))
        $cmd += @('-H', 'Content-Type: application/json', '--data-binary', "@$reqFile")
    }
    if ($Headers) { foreach ($k in $Headers.Keys) { $cmd += @('-H', "$k`: $($Headers[$k])") } }
    $code = [int](& curl.exe @cmd)
    $raw = if (Test-Path $out) { [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8) } else { '' }
    $parsed = $null
    if ($raw) { try { $parsed = $raw | ConvertFrom-Json } catch { $parsed = $raw } }
    return [pscustomobject]@{ code = $code; body = $parsed }
}

function Fail($msg) { $script:failures.Add($msg) }
function Expect($label, $actual, $expected, $extra) {
    if ($actual -ne $expected) { Fail "$label：期望 $expected，实际 $actual $extra" }
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$r = Req 'POST' '/auth/register' @{ email = "d24-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D24 Owner'; locale = 'zh-CN' }
Expect '注册' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D24 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$auth['X-Team-Id'] = $r.body.id

# 另一团队用于隔离断言
$other = Req 'POST' '/auth/register' @{ email = "d24b-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D24 Other'; locale = 'zh-CN' }
$authB = @{ Authorization = "Bearer $($other.body.tokens.access_token)" }
$tb = Req 'POST' '/teams' @{ name = "D24 Other $suffix" } $authB
$authB['X-Team-Id'] = $tb.body.id

$r = Req 'POST' '/providers' @{
    name = "D24 Provider $suffix"; kind = 'openai_compatible'
    base_url = 'https://itsub1.loctek.com/lite/v1'
    api_key = 'sk-check-placeholder'
    models = @(@{ id = 'deepseek-flash'; display_name = 'deepseek-flash'; input_usd_per_1m = 0; output_usd_per_1m = 0 })
} $auth
if ($r.code -ne 201) { Write-Host "  provider 未创建（后续不依赖）：$($r.body.error.code)" }
$providerId = $r.body.id

# 四个默认 Agent（开发流水线必需）
$agentIds = @{}
$agentSpecs = @(
    @{ role = 'planner'; name = "D24 Planner $suffix"; prompt = '你是需求分析师。只做需求拆解与验收标准，不写代码。'; tokens = 2000; tools = @('list_dir') },
    @{ role = 'architect'; name = "D24 Architect $suffix"; prompt = '你是架构师。给出文件清单、函数签名与测试策略，不写完整实现。'; tokens = 4000; tools = @('list_dir') },
    @{ role = 'coder'; name = "D24 Coder $suffix"; prompt = '你是工程师。按计划写出可运行、可测试的完整代码。'; tokens = 6000; tools = @('read_file', 'write_file', 'list_dir') },
    @{ role = 'tester'; name = "D24 Tester $suffix"; prompt = '你是测试工程师。补测试、跑测试并给出失败原因。'; tokens = 3000; tools = @('list_dir') }
)
foreach ($spec in $agentSpecs) {
    $r = Req 'POST' '/agents' @{
        name = $spec.name; role = $spec.role; provider_id = $providerId; model = 'deepseek-flash'
        system_prompt = $spec.prompt; temperature = 0.1; max_tokens = $spec.tokens; max_steps = 1; tools = @($spec.tools)
    } $auth
    if ($r.code -ne 201) { Fail ("建 " + $spec.role + " 失败：" + ($r.body | ConvertTo-Json -Compress -Depth 5)) }
    $agentIds[$spec.role] = $r.body.id
}

$r = Req 'POST' '/projects' @{
    name = "D24 App $suffix"; description = 'Day24 check'; locale = 'zh-CN'; locales = @('zh-CN')
} $auth
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
$slug = $r.body.slug
$r = Req 'POST' "/projects/$projectId/workspace" $null $auth
Expect '初始化工作区' $r.code 201 ''

Write-Host '== 运营看板 =='
$r = Req 'GET' '/analytics/overview?range=7d' $null $auth
Expect '看板 200' $r.code 200 ''
if ($null -eq $r.body.total_pv) { Fail '看板缺 total_pv' }
$mine = @($r.body.apps) | Where-Object { $_.project_id -eq $projectId }
if (-not $mine) { Fail '看板应包含新项目（无流量也应列出）' }
Write-Host ("  apps={0} pv={1} uv={2} cost={3}" -f @($r.body.apps).Count, $r.body.total_pv, $r.body.total_uv, $r.body.total_cost_usd)

$csv = Req 'GET' '/analytics/overview/export?range=7d' $null $auth
Expect '看板 CSV' $csv.code 200 ''

Write-Host '== 项目 Skill 绑定 =='
$doc = @'
---
key: check-skill-d24
name: Check Skill D24
version: 1.0.0
category: coding
description: 自检用技能
---
# 工作方式

1. 先列出验收标准。
2. 再给出最小实现。
'@
$r = Req 'POST' '/skills' @{ content = $doc; enabled = $true } $auth
Expect '导入 Skill' $r.code 201 ''
$skillId = $r.body.id
$r = Req 'POST' "/skills/projects/$projectId/skills" @{ skill_id = $skillId; enabled = $true } $auth
Expect '绑定 Skill' $r.code 201 ''
Expect '绑定 effective_version' $r.body.effective_version 1 ''
$r = Req 'GET' "/skills/projects/$projectId/skills" $null $auth
Expect '项目 Skill 列表' $r.code 200 ''
if (-not (@($r.body.items) | Where-Object { $_.skill_id -eq $skillId })) { Fail '列表缺少刚绑定的 Skill' }
$r = Req 'PATCH' "/skills/projects/$projectId/skills/$skillId" @{ pinned_version = 1 } $auth
Expect '固定版本' $r.code 200 ''
$r = Req 'GET' "/skills/projects/$projectId/skills" $null $authB
Expect '跨团队读项目 Skill 404' $r.code 404 ''

Write-Host '== 需求 + 增量开发（创建后立即取消） =='
$r = Req 'POST' "/projects/$projectId/requirements" @{ raw_text = '做一个能新增和列出条目的待办应用。'; source = 'user' } $auth
Expect '追加需求' $r.code 201 ''
$reqId = $r.body.id
$r = Req 'POST' '/dev-runs' @{
    project_id = $projectId
    requirement = '在现有待办应用上增加“标记完成”功能，并补一条单元测试。'
    requirement_id = $reqId
    incremental = $true
    agent_ids = $agentIds
    max_fix_rounds = 0
} $auth
Expect '创建增量开发' $r.code 202 ''
$runId = $r.body.id
Expect '增量标记' $r.body.incremental $true ''
Expect '需求关联' $r.body.requirement_id $reqId ''
$r = Req 'POST' "/dev-runs/$runId/cancel" $null $auth
Expect '取消开发' $r.code 200 ''
Write-Host ("  run={0} incremental={1} requirement_id={2}" -f $runId, $r.body.incremental, $r.body.requirement_id)

$r = Req 'DELETE' "/skills/projects/$projectId/skills/$skillId" $null $auth
Expect '解绑 Skill' $r.code 204 ''
$r = Req 'GET' "/skills/projects/$projectId/skills" $null $auth
Expect '解绑后列表' $r.code 200 ''
if ((@($r.body.items) | Where-Object { $_.skill_id -eq $skillId })) { Fail '解绑后仍出现在列表' }

Write-Host ''
if ($script:failures.Count -gt 0) {
    foreach ($item in $script:failures) { Write-Host "  FAIL $item" -ForegroundColor Red }
    Write-Host ("==> Day24/25 自检失败：{0} 项" -f $script:failures.Count) -ForegroundColor Red
    exit 1
}
Write-Host '==> Day24/25 自检通过' -ForegroundColor Green
