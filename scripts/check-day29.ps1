#requires -Version 5.1
<#
    Day 29 业务验收：在“干净安装”的独立栈上，从零完成一次真实软件生产。

    前置：目标栈已启动（默认 scripts/clean-deploy-acceptance.ps1 生成的 farchclean 栈），
    数据库为空、未注册过任何用户。脚本不依赖历史数据。

    流程：注册 -> 建团队 -> 建供应商（.secrets 的 deepseek）-> 四角色 Agent ->
    建项目（带需求）-> POST /production-runs -> 轮询八段 -> 验证 app_url/资源限制/健康/指标。

    用法：
      powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day29.ps1
      powershell ... -Base http://localhost:18000 -Frontend http://localhost:13000

    退出码：0 通过；1 失败
#>
param(
    [string]$Base = 'http://localhost:18000',
    [string]$Frontend = 'http://localhost:13000'
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$api = "$Base/api/v1"
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d29-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null
$script:failures = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    $cmd = @('-s', '-o', $out, '-w', '%{http_code}', '-X', $Method, "$api$Path")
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
function GetText([string]$Url, [string]$HostHeader) {
    $out = Join-Path $tmp 'text.out'
    $args = @('-s', '-o', $out, '-w', '%{http_code}', '--max-time', '15')
    if ($HostHeader) { $args += @('-H', "Host: $HostHeader") }
    $args += $Url
    $code = [int](& curl.exe @args)
    $text = if (Test-Path $out) { [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8) } else { '' }
    return [pscustomobject]@{ code = $code; text = $text }
}
function WaitHttp([string]$Url, [string]$HostHeader, [int]$Seconds = 90) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    $last = 0
    while ((Get-Date) -lt $deadline) {
        $r = GetText $Url $HostHeader
        $last = $r.code
        if ($last -eq 200) { return $r }
        Start-Sleep -Milliseconds 800
    }
    Fail "HTTP 200 超时：$Url（最后 $last）"
    return $null
}
function WaitRun([string]$RunId, [hashtable]$Headers, [int]$Minutes = 40) {
    $deadline = (Get-Date).AddMinutes($Minutes)
    $last = $null
    $lastStage = ''
    while ((Get-Date) -lt $deadline) {
        $r = Req 'GET' "/production-runs/$RunId" $null $Headers
        if ($r.code -ne 200) { Fail "轮询生产失败：$($r.code)"; return $null }
        $last = $r
        $stage = [string]$r.body.stage
        if ($stage -ne $lastStage) { Write-Host "  stage=$stage status=$($r.body.status)"; $lastStage = $stage }
        if ([string]$r.body.status -in @('succeeded', 'failed', 'cancelled')) { return $r }
        Start-Sleep -Seconds 4
    }
    Fail "生产超时（最后 $($last.body.stage)/$($last.body.status)）"
    return $last
}
function DockerInspect([string]$Format, [string]$Name) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $value = (& docker inspect -f $Format $Name 2>$null)
    $ErrorActionPreference = $previous
    return ([string]$value).Trim()
}

Write-Host '== Day29 干净安装业务验收 =='
Write-Host "  api=$api frontend=$Frontend"

# ---- 空库证明 ----
$health = GetText "$Base/health" $null
Expect '健康检查' $health.code 200 ''
if ($health.code -eq 200) {
    try {
        $h = $health.text | ConvertFrom-Json
        Expect '数据库状态' ([string]$h.checks.database) 'ok' ''
        Expect 'Redis 状态' ([string]$h.checks.redis) 'ok' ''
        Write-Host "  health version=$([string]$h.version) database=$([string]$h.checks.database)"
    } catch { Fail '健康检查返回非 JSON' }
}
$front = GetText "$Frontend/zh-CN/login" $null
Expect '前端登录页' $front.code 200 ''
$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Clean-It-123'
$auth = @{}

$r = Req 'POST' '/auth/register' @{ email = "d29-$suffix@example.com"; password = $password; display_name = 'D29 Owner'; locale = 'zh-CN' }
Expect '注册首个用户' $r.code 201 ''
$auth.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'GET' '/teams' $null $auth
Expect '空库无团队' $r.code 200 ''
if ($r.code -eq 200) { Expect '初始团队数' (@($r.body).Count) 0 '' }

$r = Req 'POST' '/teams' @{ name = "D29 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$auth['X-Team-Id'] = $teamId

# ---- 供应商与四角色 Agent ----
$secretsPath = Join-Path (Split-Path $PSScriptRoot -Parent) '.secrets/providers.local.json'
$secret = Get-Content $secretsPath -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
if (-not $spec) { Fail '未找到 deepseek 凭据'; exit 1 }

$r = Req 'POST' '/providers' @{
    name = "D29 Provider $suffix"; kind = 'openai_compatible'
    base_url = $spec.base_url; api_key = $spec.api_key
    models = @(@{ id = $spec.model; display_name = $spec.model })
} $auth
Expect '建供应商' $r.code 201 ''
$providerId = $r.body.id

function New-Agent([string]$name, [string]$role, [string]$prompt, [int]$maxTokens, [int]$maxSteps, [string[]]$tools) {
    return (Req 'POST' '/agents' @{
        name = $name; role = $role; provider_id = $providerId; model = $spec.model
        system_prompt = $prompt; temperature = 0.1; max_tokens = $maxTokens; max_steps = $maxSteps; tools = $tools
    } $auth)
}
$planner = New-Agent "D29 Planner $suffix" 'planner' '你是需求分析师。只做需求拆解与验收标准，不写代码。' 2000 1 @()
Expect '建 Planner' $planner.code 201 ''
$architect = New-Agent "D29 Architect $suffix" 'architect' '你是架构师。给出文件清单、函数签名与测试策略，不写完整实现。' 4000 1 @()
Expect '建 Architect' $architect.code 201 ''
$coder = New-Agent "D29 Coder $suffix" 'coder' '你是工程师。必须用 read_file/write_file/list_dir/run_command 真实操作工作区。实现单文件 Python 标准库 HTTP 服务，监听 0.0.0.0:8080，GET / 返回 HTML 且包含 Hello Day29；同时写 tests/test_app.py，并在项目根写 requirements.txt（可只写一行注释），写完运行 python -m unittest discover -v 自测。不要只描述代码。' 6000 30 @('read_file', 'write_file', 'list_dir', 'run_command')
Expect '建 Coder' $coder.code 201 ''
$tester = New-Agent "D29 Tester $suffix" 'tester' '你是测试工程师。根据需求与平台测试输出给出结论、缺陷归因与覆盖缺口。' 3000 1 @()
Expect '建 Tester' $tester.code 201 ''
$agentIds = @{ planner = $planner.body.id; architect = $architect.body.id; coder = $coder.body.id; tester = $tester.body.id }

$requirement = '用 Python 标准库实现一个单文件 Web 服务：监听 0.0.0.0:8080，GET / 返回 HTML 页面并包含文字 Hello Day29。附带一个 unittest 测试。'
$r = Req 'POST' '/projects' @{ name = 'Day29 干净安装验收'; description = '从零生产'; locale = 'zh-CN'; requirement = $requirement } $auth
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
Write-Host "  project=$([string]$r.body.slug)"

$started = Get-Date
$r = Req 'POST' "/projects/$projectId/production-runs" @{ requirement = $requirement; max_fix_rounds = 1; agent_ids = $agentIds } $auth
Expect '触发生产' $r.code 202 ''
if ($r.code -ne 202) { exit 1 }
$runId = [string]$r.body.id
Write-Host "  run=$runId"
$run = WaitRun $runId $auth
if (-not $run) { exit 1 }
$elapsed = [int]((Get-Date) - $started).TotalSeconds
Write-Host "  status=$($run.body.status) elapsed=${elapsed}s tokens=$([int]$run.body.total_tokens)"
if ([string]$run.body.status -ne 'succeeded') {
    Write-Host "  error=$($run.body.error_code) $($run.body.error_message)"
    foreach ($s in @($run.body.steps)) { Write-Host ("  step {0} {1} {2}" -f $s.stage, $s.status, $s.error_message) }
    Fail "生产未成功：$($run.body.status)/$($run.body.error_code)"
    exit 1
}

$steps = @($run.body.steps)
Expect '八段数量' $steps.Count 8 ''
foreach ($s in $steps) { Expect "阶段 $($s.stage)" ([string]$s.status) 'succeeded' '' }
foreach ($name in @('dev_run_id', 'test_run_id', 'build_id', 'deployment_id')) {
    Expect "$name 已记录" ([bool]($run.body.$name)) $true ''
}

$appUrl = [string]$run.body.app_url
$uri = [uri]$appUrl
$page = WaitHttp 'http://localhost:8088/' $uri.Host 90
Expect '应用页面状态' $page.code 200 ''
if ($page.code -eq 200) { Expect '应用页面内容' ([bool]($page.text -match 'Hello Day29')) $true '' }

$dep = Req 'GET' "/deployments/$($run.body.deployment_id)" $null $auth
Expect '部署详情' $dep.code 200 ''
if ($dep.code -eq 200) {
    $container = [string]$dep.body.container_name
    Expect '应用容器内存' (DockerInspect '{{.HostConfig.Memory}}' $container) '24427626496' ''
    Expect '应用容器 CPU' (DockerInspect '{{.HostConfig.NanoCpus}}' $container) '10000000000' ''
    Expect '应用容器 PIDs' (DockerInspect '{{.HostConfig.PidsLimit}}' $container) '512' ''
    Expect '应用容器 cap-drop' (DockerInspect '{{json .HostConfig.CapDrop}}' $container) '["ALL"]' ''
    Write-Host "  container=$container"
}

$metrics = GetText "$Base/metrics" $null
Expect '指标端点' $metrics.code 200 ''
if ($metrics.code -eq 200) {
    Expect '容器指标' ([bool]($metrics.text -match 'aif_containers_live')) $true ''
}

# ---- 清理本次应用容器 ----
if ($dep.code -eq 200 -and $container) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & docker rm -f $container 2>$null | Out-Null
    $ErrorActionPreference = $previous
}

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "Day29 失败 $($script:failures.Count) 项：" -ForegroundColor Red
    foreach ($f in $script:failures) { Write-Host "  - $f" -ForegroundColor Red }
    exit 1
}
Write-Host ''
Write-Host 'Day29 干净安装业务验收通过 ✅' -ForegroundColor Green
exit 0
