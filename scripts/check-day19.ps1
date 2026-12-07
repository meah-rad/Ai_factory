#requires -Version 5.1
<#
    M12 一键生产流水线自检（Day 19 验收）。

    真实走一遍：注册 owner -> 建团队/供应商/四角色 Agent -> 建项目 ->
    POST /projects/{id}/production-runs -> 轮询八段到 succeeded ->
    验证 app_url 返回 200、开发/测试/构建/部署记录齐全、容器资源限制正确 ->
    取消/重试/跨团队 404 负例 -> 清理容器。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day19.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d19-' + [guid]::NewGuid().ToString('N'))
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
function ErrCode($r) { if ($r.body -and $r.body.error) { [string]$r.body.error.code } else { '' } }

function WaitRun {
    param([string]$RunId, [hashtable]$Headers, [int]$Minutes = 40)
    $deadline = (Get-Date).AddMinutes($Minutes)
    $last = $null
    $lastStage = ''
    while ((Get-Date) -lt $deadline) {
        $r = Req 'GET' "/production-runs/$RunId" $null $Headers
        if ($r.code -ne 200) { Fail "轮询生产 $RunId 失败：$($r.code)"; return $null }
        $last = $r
        $st = [string]$r.body.status
        $stage = [string]$r.body.stage
        if ($stage -ne $lastStage) { Write-Host "  stage=$stage status=$st"; $lastStage = $stage }
        if ($st -in @('succeeded', 'failed', 'cancelled')) { return $r }
        Start-Sleep -Seconds 4
    }
    Fail "生产 $RunId 超时（最后阶段 $($last.body.stage) / $($last.body.status)）"
    return $last
}

function WaitHttp {
    param([string]$Url, [string]$HostHeader, [int]$Seconds = 60)
    $deadline = (Get-Date).AddSeconds($Seconds)
    $lastCode = 0
    while ((Get-Date) -lt $deadline) {
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $lastCode = [int](& curl.exe -s -o (Join-Path $tmp 'app.html') -w '%{http_code}' --max-time 8 -H "Host: $HostHeader" $Url)
        $ErrorActionPreference = $prev
        if ($lastCode -eq 200) { return $true }
        Start-Sleep -Milliseconds 800
    }
    if ($lastCode) { Write-Host "  last app status=$lastCode" }
    return $false
}

function DockerInspect {
    param([string]$Format, [string]$Name)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $value = (& docker inspect -f $Format $Name 2>$null)
    $ErrorActionPreference = $previous
    return ([string]$value).Trim()
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

$r = Req 'POST' '/auth/register' @{ email = "d19-a-$suffix@example.com"; password = $password; display_name = 'D19 Owner'; locale = 'zh-CN' }
Expect '注册 owner' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D19 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' '/auth/register' @{ email = "d19-b-$suffix@example.com"; password = $password; display_name = 'D19 Other'; locale = 'en' }
Expect '注册其他团队用户' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"
$r = Req 'POST' '/teams' @{ name = "D19 Other $suffix" } $authB
Expect '其他团队' $r.code 201 ''
$authB['X-Team-Id'] = $r.body.id

# ---- 供应商与四角色 Agent（真实模型来自 .secrets） ----
$secret = Get-Content (Join-Path (Split-Path $PSScriptRoot -Parent) '.secrets/providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
if (-not $spec) { Fail '未找到 deepseek 模型凭据'; exit 1 }

$r = Req 'POST' '/providers' @{
    name = "D19 Provider $suffix"; kind = 'openai_compatible'
    base_url = $spec.base_url; api_key = $spec.api_key
    models = @(@{ id = $spec.model; display_name = $spec.model })
} $authA
Expect '建供应商' $r.code 201 ''
$providerId = $r.body.id

function New-Agent([string]$name, [string]$role, [string]$prompt, [int]$maxTokens, [int]$maxSteps, [string[]]$tools) {
    return (Req 'POST' '/agents' @{
        name = $name; role = $role; provider_id = $providerId; model = $spec.model
        system_prompt = $prompt; temperature = 0.1; max_tokens = $maxTokens; max_steps = $maxSteps; tools = $tools
    } $authA)
}
$planner = New-Agent "D19 Planner $suffix" 'planner' '你是需求分析师。只做需求拆解与验收标准，不写代码。' 2000 1 @()
Expect '建 Planner' $planner.code 201 ''
$architect = New-Agent "D19 Architect $suffix" 'architect' '你是架构师。给出文件清单、函数签名与测试策略，不写完整实现。' 4000 1 @()
Expect '建 Architect' $architect.code 201 ''
$coder = New-Agent "D19 Coder $suffix" 'coder' '你是工程师。必须用 read_file/write_file/list_dir/run_command 真实操作工作区。实现单文件 Python 标准库 HTTP 服务，监听 0.0.0.0:8080，GET / 返回 HTML 且包含 Hello Day19；同时写 tests/test_app.py，并在项目根写 requirements.txt（可只写一行注释），写完运行 python -m unittest discover -v 自测。不要只描述代码。' 6000 16 @('read_file', 'write_file', 'list_dir', 'run_command')
Expect '建 Coder' $coder.code 201 ''
$tester = New-Agent "D19 Tester $suffix" 'tester' '你是测试工程师。根据需求与平台测试输出给出结论、缺陷归因与覆盖缺口。' 3000 1 @()
Expect '建 Tester' $tester.code 201 ''
$agentIds = @{ planner = $planner.body.id; architect = $architect.body.id; coder = $coder.body.id; tester = $tester.body.id }

$requirement = '用 Python 标准库实现一个单文件 Web 服务：监听 0.0.0.0:8080，GET / 返回 HTML 页面并包含文字 Hello Day19。附带一个 unittest 测试。'
$r = Req 'POST' '/projects' @{ name = 'Day19 一键生产'; description = '八段端到端'; locale = 'zh-CN'; requirement = $requirement } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
Write-Host "  project=$([string]$r.body.slug)"

# ---- 触发完整生产 ----
$started = Get-Date
$r = Req 'POST' "/projects/$projectId/production-runs" @{ requirement = $requirement; max_fix_rounds = 1; agent_ids = $agentIds } $authA
Expect '触发生产' $r.code 202 ''
if ($r.code -ne 202) { exit 1 }
$runId = [string]$r.body.id
Write-Host "  run=$runId"
$run = WaitRun $runId $authA
if (-not $run) { exit 1 }
$elapsed = [int]((Get-Date) - $started).TotalSeconds
Write-Host "  run status=$([string]$run.body.status) elapsed=${elapsed}s tokens=$([int]$run.body.total_tokens)"

if ([string]$run.body.status -ne 'succeeded') {
    $log = [string]$run.body.error_message
    Write-Host "  error=$([string]$run.body.error_code) $log"
    foreach ($s in @($run.body.steps)) {
        Write-Host ("  step {0} {1} {2}" -f $s.stage, $s.status, $s.error_message)
    }
    Fail "生产未成功（$([string]$run.body.status) / $([string]$run.body.error_code)）"
    exit 1
}

# ---- 八段与下游记录 ----
$steps = @($run.body.steps)
Expect '步骤数' $steps.Count 8 ''
foreach ($s in $steps) {
    Expect "步骤 $($s.stage) 状态" ([string]$s.status) 'succeeded' ''
}
foreach ($name in @('dev_run_id', 'test_run_id', 'build_id', 'deployment_id')) {
    Expect "$name 已记录" ([bool]($run.body.$name)) $true ''
}
$appUrl = [string]$run.body.app_url
Expect 'app_url 已记录' ([bool]$appUrl) $true ''
Write-Host "  app_url=$appUrl"

$uri = [uri]$appUrl
if (-not (WaitHttp 'http://localhost/' $uri.Host 90)) { Fail "应用在 90 秒内未返回 200：$appUrl" }
else {
    $html = [System.IO.File]::ReadAllText((Join-Path $tmp 'app.html'), [System.Text.Encoding]::UTF8)
    Expect '应用页面含标题文字' ([bool]($html -match 'Hello Day19')) $true ''
}

# ---- 部署容器资源限制 ----
$dep = Req 'GET' "/deployments/$($run.body.deployment_id)" $null $authA
Expect '部署详情' $dep.code 200 ''
if ($dep.code -eq 200) {
    $container = [string]$dep.body.container_name
    $mem = DockerInspect '{{.HostConfig.Memory}}' $container
    $nano = DockerInspect '{{.HostConfig.NanoCpus}}' $container
    $pids = DockerInspect '{{.HostConfig.PidsLimit}}' $container
    Expect '生产容器内存限制' $mem '24427626496' ''
    Expect '生产容器 CPU 限制' $nano '10000000000' ''
    Expect '生产容器 PIDs 限制' $pids '512' ''
    Write-Host "  container=$container limits mem=$mem cpu=$nano pids=$pids"
}

# ---- 取消 ----
$r = Req 'POST' "/projects/$projectId/production-runs" @{ requirement = $requirement; max_fix_rounds = 0; agent_ids = $agentIds } $authA
Expect '触发待取消的生产' $r.code 202 ''
$cancelId = [string]$r.body.id
$r = Req 'POST' "/production-runs/$cancelId/cancel" $null $authA
Expect '取消生产' $r.code 200 ''
if ($r.code -eq 200) { Expect '取消后状态' ([string]$r.body.status) 'cancelled' '' }
$cancelled = WaitRun $cancelId $authA 3
if ($cancelled) { Expect '取消最终状态' ([string]$cancelled.body.status) 'cancelled' '' }

# ---- 重试 ----
$r = Req 'POST' "/production-runs/$cancelId/retry" $null $authA
Expect '重试已取消的生产' $r.code 202 ''
if ($r.code -eq 202) {
    $retryId = [string]$r.body.id
    Expect '重试是新 Run' ($retryId -ne $cancelId) $true ''
    Expect '重试复用需求' ([string]$r.body.requirement_text) $requirement ''
    $r2 = Req 'POST' "/production-runs/$retryId/cancel" $null $authA
    Expect '取消重试 Run' $r2.code 200 ''
}

# ---- 跨团队 404 ----
$r = Req 'GET' "/production-runs/$runId" $null $authB
Expect '跨团队查看生产' $r.code 404 ''
Expect '跨团队错误码' (ErrCode $r) 'PRODUCTION_RUN_NOT_FOUND' ''

# ---- 清理 ----
if ($dep.code -eq 200) {
    $container = [string]$dep.body.container_name
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & docker rm -f $container 2>&1 | Out-Null
    & docker compose exec -T builder sh -c "rm -f /traefik/dynamic/$container.yml /traefik/dynamic/$container.yml.off" 2>&1 | Out-Null
    $ErrorActionPreference = $prev
}

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "Day19 提示：生产流水线自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host "Day19 自检通过：需求->PRD->任务->开发->测试->构建->部署->验证全链路成功，run=$runId 耗时 ${elapsed}s。" -ForegroundColor Green
exit 0
