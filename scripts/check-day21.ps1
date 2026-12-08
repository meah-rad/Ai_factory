#requires -Version 5.1
<#
    Day 21 自检：模型调用成本、Token/按 Agent 聚合、Prometheus 指标、项目成本视图。

    用 Loctek 的 deepseek-flash 真实调用一次 Agent（A6API 不可达时的降级）。
    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day21.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$metricsUrl = 'http://localhost:8000/metrics'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d21-' + [guid]::NewGuid().ToString('N'))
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
$r = Req 'POST' '/auth/register' @{ email = "d21-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D21 Owner'; locale = 'zh-CN' }
Expect '注册' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D21 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$auth['X-Team-Id'] = $teamId

$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
if (-not $spec) { Write-Host '缺少 deepseek 供应商配置' -ForegroundColor Red; exit 1 }

$r = Req 'POST' '/providers' @{
    name = "D21 Provider $suffix"; kind = 'openai_compatible'; base_url = $spec.base_url
    api_key = $spec.api_key
    models = @(@{ id = $spec.model; display_name = $spec.model; input_usd_per_1m = 1.0; output_usd_per_1m = 2.0 })
} $auth
Expect '建供应商' $r.code 201 ''
$providerId = $r.body.id
Expect '价格已保存' ([double]$r.body.models[0].input_usd_per_1m) 1.0 ''

$r = Req 'POST' '/projects' @{ name = "D21 Project $suffix"; description = 'cost view' } $auth
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id

$r = Req 'POST' '/agents' @{
    name = "D21 Agent $suffix"; role = 'planner'; description = 'cost check'
    provider_id = $providerId; model = $spec.model
    system_prompt = '你是项目经理。用一句话回答，不要展开。'
    temperature = 0.2; max_tokens = 200; max_steps = 1; tools = @(); skills = @()
} $auth
Expect '建 Agent' $r.code 201 ''
$agentId = $r.body.id

$r = Req 'POST' "/agents/$agentId/run" @{ input = '用一句话说明这个项目要做什么。'; project_id = $projectId } $auth
Expect 'Agent 运行' $r.code 200 ''
if ($r.body.status -ne 'ok') { Fail "Agent 运行状态 $($r.body.status) $($r.body.error_message)" }
if ($r.body.total_tokens -le 0) { Fail 'Agent 未计量 token' }

$r = Req 'GET' '/providers/usage?since_hours=24' $null $auth
Expect '用量汇总' $r.code 200 ''
if ($r.body.total_requests -lt 1) { Fail '用量记录未写入' }
if ([double]$r.body.cost_usd -le 0) { Fail "成本未估算：$($r.body.cost_usd)" }
if (-not $r.body.by_agent -or $r.body.by_agent.Count -lt 1) { Fail '缺少按 Agent 聚合' }
elseif ($r.body.by_agent[0].agent_name -ne "D21 Agent $suffix") { Fail "Agent 归因错误：$($r.body.by_agent[0].agent_name)" }
Write-Host ("  usage requests={0} tokens={1} cost={2}" -f $r.body.total_requests, $r.body.total_tokens, $r.body.cost_usd)

$r = Req 'GET' '/providers/usage/events?since_hours=24&limit=5' $null $auth
Expect '调用事件' $r.code 200 ''
if ($r.body.total -lt 1) { Fail '事件列表为空' }
if ([double]$r.body.items[0].cost_usd -le 0) { Fail '事件缺少成本' }
if (-not $r.body.items[0].agent_name) { Fail '事件缺少 Agent 快照' }
Write-Host ("  event model={0} tokens={1} cost={2}" -f $r.body.items[0].model, $r.body.items[0].total_tokens, $r.body.items[0].cost_usd)

$r = Req 'GET' "/projects/$projectId/cost-view?range=24h" $null $auth
Expect '项目成本视图' $r.code 200 ''
if ([double]$r.body.ai_cost_usd -le 0) { Fail "项目成本为 0：$($r.body.ai_cost_usd)" }
if ($r.body.requests -lt 1) { Fail '项目成本视图缺少调用数' }
if (-not $r.body.by_model -or $r.body.by_model.Count -lt 1) { Fail '项目成本视图缺少按模型拆分' }
Write-Host ("  cost-view ai={0} per_uv={1} pv={2}" -f $r.body.ai_cost_usd, $r.body.cost_per_uv_usd, $r.body.pv)

$metrics = & curl.exe -s $metricsUrl
if ($LASTEXITCODE -ne 0 -or -not $metrics) { Fail '/metrics 无响应' }
else {
    $text = ($metrics -join "`n")
    foreach ($name in @('aif_containers_live', 'aif_model_requests_total_24h', 'aif_model_tokens_total_24h', 'aif_model_cost_usd_total_24h')) {
        if ($text -notmatch [regex]::Escape($name)) { Fail "metrics 缺少 $name" }
    }
    if ($text -notmatch [regex]::Escape($spec.model)) { Fail 'metrics 缺少模型标签' }
    Write-Host "  metrics ok ($(($text -split "`n").Count) lines)"
}

Req 'DELETE' "/agents/$agentId" $null $auth | Out-Null
Req 'DELETE' "/providers/$providerId" $null $auth | Out-Null
Req 'DELETE' "/projects/$projectId" $null $auth | Out-Null
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

Write-Host ""
if ($script:failures.Count -gt 0) {
    $script:failures | ForEach-Object { Write-Host "  FAIL $_" -ForegroundColor Red }
    Write-Host "Day21 自检有 $($script:failures.Count) 项失败" -ForegroundColor Red
    exit 1
}
Write-Host "Day21 自检通过：价格快照 / 成本估算 / 按 Agent 聚合 / 调用事件 / 项目交叉视图 / Prometheus" -ForegroundColor Green
