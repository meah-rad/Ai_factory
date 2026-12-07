# 自检：开发流水线（Day 12，M03）
# 覆盖：四角色校验 / 非法角色拒绝 / 同项目并发拒绝 / 需求→方案→编码→测试→复核 真实链路 /
#       平台测试退出码 / 工作区落盘 / 时间线步骤 / 团队隔离 / 运行列表
$ErrorActionPreference = 'Stop'
$base = 'http://localhost:8000/api/v1'
$script:fail = 0

function New-Session {
    $s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    return $s
}
$sA = New-Session
$sB = New-Session

function Call([string]$method, [string]$path, $body, $session, [string]$token, [string]$team, [int]$expect) {
    $headers = @{}
    if ($token) { $headers['Authorization'] = "Bearer $token" }
    if ($team) { $headers['X-Team-Id'] = $team }
    $args = @{
        Uri             = "$base$path"
        Method          = $method
        Headers         = $headers
        UseBasicParsing = $true
        WebSession      = $session
        TimeoutSec      = 240
    }
    if ($null -ne $body) {
        $json = if ($body -is [string]) { $body } else { $body | ConvertTo-Json -Depth 12 -Compress }
        $args['Body'] = [System.Text.Encoding]::UTF8.GetBytes($json)
        $args['ContentType'] = 'application/json; charset=utf-8'
    }
    try {
        $resp = Invoke-WebRequest @args
        $status = [int]$resp.StatusCode
        $raw = [System.Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray())
    } catch {
        $webResp = $_.Exception.Response
        if ($null -eq $webResp) { throw }
        $status = [int]$webResp.StatusCode
        $raw = ''
        if ($_.ErrorDetails -and $_.ErrorDetails.Message) { $raw = $_.ErrorDetails.Message }
        if (-not $raw) {
            try {
                $reader = New-Object System.IO.StreamReader($webResp.GetResponseStream(), [System.Text.Encoding]::UTF8)
                $raw = $reader.ReadToEnd()
                $reader.Close()
            } catch { }
        }
    }
    $data = $null
    if ($raw) { try { $data = $raw | ConvertFrom-Json } catch { } }
    if ($status -ne $expect) {
        $script:fail++
        Write-Host ("  FAIL {0} {1} -> {2}（期望 {3}）{4}" -f $method, $path, $status, $expect, $raw) -ForegroundColor Red
    } else {
        Write-Host ("  ok   {0} {1} -> {2}" -f $method, $path, $status)
    }
    return [pscustomobject]@{ Status = $status; Data = $data; Raw = $raw }
}

function Fail([string]$message) {
    $script:fail++
    Write-Host "  FAIL $message" -ForegroundColor Red
}

$suffix = Get-Random -Minimum 100000 -Maximum 999999
$emailA = "dev-demo-$suffix@example.com"
$emailB = "dev-other-$suffix@example.com"

Write-Host "== 团队与供应商 =="
$a = (Call POST '/auth/register' @{ email = $emailA; password = 'Demo-Pass-123'; display_name = 'Dev Demo'; locale = 'zh-CN' } $sA '' '' 201).Data
$b = (Call POST '/auth/register' @{ email = $emailB; password = 'Demo-Pass-123'; display_name = 'Other'; locale = 'zh-CN' } $sB '' '' 201).Data
$teamIdA = (Call POST '/teams' @{ name = "Dev 团队 $suffix" } $sA $a.tokens.access_token '' 201).Data.id
$teamIdB = (Call POST '/teams' @{ name = "Dev Other $suffix" } $sB $b.tokens.access_token '' 201).Data.id
$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
$provider = (Call POST '/providers' @{ name = "Dev Provider $suffix"; kind = 'openai_compatible'; base_url = $spec.base_url; api_key = $spec.api_key; models = @(@{ id = $spec.model; display_name = $spec.model }) } $sA $a.tokens.access_token $teamIdA 201).Data

Write-Host "== 项目 + 工作区 =="
$project = (Call POST '/projects' @{ name = "Dev 客户系统 $suffix"; description = 'Day 12 自检'; locale = 'zh-CN'; requirement = '客户信息管理系统' } $sA $a.tokens.access_token $teamIdA 201).Data
$projectId = $project.id
Call POST "/projects/$projectId/workspace" $null $sA $a.tokens.access_token $teamIdA 201 | Out-Null

Write-Host "== 创建四类 Agent =="
function New-Agent([string]$name, [string]$role, [string]$prompt, [int]$maxTokens, [int]$maxSteps, [string[]]$tools) {
    return (Call POST '/agents' @{
        name          = $name
        role          = $role
        provider_id   = $provider.id
        model         = $spec.model
        system_prompt = $prompt
        temperature   = 0.1
        max_tokens    = $maxTokens
        max_steps     = $maxSteps
        tools         = $tools
    } $sA $a.tokens.access_token $teamIdA 201).Data
}
$planner = New-Agent "Planner $suffix" 'planner' '你是需求分析师。只做需求拆解与验收标准，不写代码。' 2000 1 @()
$architect = New-Agent "Architect $suffix" 'architect' '你是架构师。给出文件清单、函数签名与测试策略，不写完整实现。' 4000 1 @()
$coder = New-Agent "Coder $suffix" 'coder' '你是工程师。必须用 read_file/write_file/list_dir/run_command 真实操作工作区，写完用 python -m unittest discover -v 自测。不要只描述代码。' 6000 16 @('read_file', 'write_file', 'list_dir', 'run_command')
$tester = New-Agent "Tester $suffix" 'tester' '你是测试工程师。根据需求与平台测试输出给出结论、缺陷归因与覆盖缺口。' 3000 1 @()

Write-Host "== 非法角色 -> 422 =="
$badRole = (Call POST '/dev-runs' @{
    project_id   = $projectId
    requirement  = '做一个客户信息管理系统，支持增删改查与单元测试。'
    agent_ids    = @{ planner = $planner.id; architect = $architect.id; coder = $coder.id; tester = $tester.id; wizard = $tester.id }
    max_fix_rounds = 1
} $sA $a.tokens.access_token $teamIdA 422).Data
if ($badRole.error.code -ne 'DEV_AGENT_MISSING') { Fail '非法角色应返回 DEV_AGENT_MISSING' }

Write-Host "== 启动开发流水线 =="
$requirement = @'
做一个客户信息管理系统（Python 标准库，单文件 app.py）：客户字段 name/phone/email；提供 add_customer/list_customers/update_customer/delete_customer；校验手机号 11 位数字、邮箱含 @、姓名非空，非法输入抛 ValueError。另写 tests/test_customers.py 用 unittest 覆盖增删改查与三种非法输入。运行方式 python app.py（打印示例即可）。
'@
$created = (Call POST '/dev-runs' @{
    project_id     = $projectId
    requirement    = $requirement
    max_fix_rounds = 1
} $sA $a.tokens.access_token $teamIdA 202).Data
$runId = $created.id
Write-Host "  run=$runId status=$($created.status)"
if (-not $runId) {
    Fail '创建开发流水线失败，跳过后续断言'
    Write-Host "==> 开发流水线自检失败" -ForegroundColor Red
    exit 1
}

Write-Host "== 同项目并发 -> 409 =="
$busy = (Call POST '/dev-runs' @{
    project_id  = $projectId
    requirement = '再做一个同样的系统，用来验证并发保护。'
} $sA $a.tokens.access_token $teamIdA 409).Data
if ($busy.error.code -ne 'DEV_RUN_ACTIVE') { Fail '并发创建应返回 DEV_RUN_ACTIVE' }

Write-Host "== 轮询执行 =="
$deadline = (Get-Date).AddMinutes(16)
$last = ''
while ($true) {
    $run = (Call GET "/dev-runs/$runId" $null $sA $a.tokens.access_token $teamIdA 200).Data
    $state = "$($run.status)/$($run.stage)/$($run.round)"
    if ($state -ne $last) {
        Write-Host ("  .. {0} steps={1} tokens={2}" -f $state, @($run.steps).Count, $run.total_tokens)
        $last = $state
    }
    if ($run.status -in @('succeeded', 'failed', 'cancelled')) { break }
    if ((Get-Date) -gt $deadline) { Fail '开发流水线 16 分钟未结束'; break }
    Start-Sleep -Seconds 5
}
Write-Host ("  status={0} test_exit={1} rounds={2} tokens={3}" -f $run.status, $run.test_exit_code, $run.round, $run.total_tokens)

if ($run.status -ne 'succeeded') { Fail "运行未成功：$($run.status) $($run.error_code) $($run.error_message)" }
if ($run.test_exit_code -ne 0) { Fail "测试退出码应为 0，实际 $($run.test_exit_code)" }
$stages = @($run.steps | ForEach-Object { $_.stage })
foreach ($need in @('plan', 'design', 'code', 'test', 'tester')) {
    if (-not ($stages -contains $need)) { Fail "时间线缺少阶段 $need" }
}
if (@($run.steps | Where-Object { $_.stage -eq 'test' }).Count -lt 1) { Fail '应至少执行一次测试' }

Write-Host "== 工作区落盘 =="
$tree = (Call GET "/projects/$projectId/workspace/tree" $null $sA $a.tokens.access_token $teamIdA 200).Data
$flat = @($tree.entries | ForEach-Object { $_.path })
if (-not ($flat -contains 'app.py')) { Fail "工作区缺少 app.py（实际：$($flat -join ', ')）" }
if (-not ($flat | Where-Object { $_ -like 'tests/test_*.py' })) { Fail '工作区缺少 tests/test_*.py' }

Write-Host "== 运行历史与隔离 =="
$listed = (Call GET "/dev-runs?project_id=$projectId" $null $sA $a.tokens.access_token $teamIdA 200).Data
if (@($listed.items).Count -lt 1) { Fail '运行列表应包含刚完成的运行' }
Call GET "/dev-runs/$runId" $null $sB $b.tokens.access_token $teamIdB 404 | Out-Null
Call POST "/dev-runs/$runId/cancel" $null $sA $a.tokens.access_token $teamIdA 409 | Out-Null

Write-Host ""
if ($script:fail -gt 0) {
    Write-Host "==> 开发流水线自检失败：$($script:fail) 项" -ForegroundColor Red
    exit 1
}
Write-Host "==> 开发流水线自检通过" -ForegroundColor Green
