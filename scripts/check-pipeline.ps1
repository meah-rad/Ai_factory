# 自检：多 Agent 流水线（四角色协作 / 状态跟踪 / 重试 / 取消 / 团队隔离）（Day 8，M03）
$ErrorActionPreference = 'Stop'
$base = 'http://localhost:8000/api/v1'
$script:fail = 0

function Call([string]$method, [string]$path, $body, [string]$token, [string]$team, [int]$expect, [int]$timeoutSec = 180) {
    $headers = @{}
    if ($token) { $headers['Authorization'] = "Bearer $token" }
    if ($team) { $headers['X-Team-Id'] = $team }
    $args = @{
        Uri             = "$base$path"
        Method          = $method
        Headers         = $headers
        UseBasicParsing = $true
        TimeoutSec      = $timeoutSec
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

$suffix = Get-Random -Minimum 100000 -Maximum 999999

Write-Host "== 账号与团队 =="
$a = (Call POST '/auth/register' @{ email = "pipeline-demo-$suffix@example.com"; password = 'Demo-Pass-123'; display_name = 'Pipeline Demo'; locale = 'zh-CN' } '' '' 201).Data
$b = (Call POST '/auth/register' @{ email = "pipeline-other-$suffix@example.com"; password = 'Demo-Pass-123'; display_name = 'Other'; locale = 'zh-CN' } '' '' 201).Data
$tokenA = $a.tokens.access_token
$tokenB = $b.tokens.access_token
$teamA = (Call POST '/teams' @{ name = "流水线团队 $suffix" } $tokenA '' 201).Data
$teamB = (Call POST '/teams' @{ name = "另一团队 $suffix" } $tokenB '' 201).Data
$teamIdA = $teamA.id
$teamIdB = $teamB.id

Write-Host "== 供应商 =="
$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
$provider = (Call POST '/providers' @{
    name = "Pipeline Provider $suffix"; kind = 'openai_compatible'; base_url = $spec.base_url
    api_key = $spec.api_key; models = @(@{ id = $spec.model; display_name = $spec.model })
} $tokenA $teamIdA 201).Data

Write-Host "== 缺角色 -> 409 =="
$missing = (Call POST '/pipelines/from-template' @{ input = '先看看缺角色' } $tokenB $teamIdB 409).Data
if ($missing.error.code -ne 'PIPELINE_ROLE_MISSING') { $script:fail++; Write-Host "  FAIL 期望 PIPELINE_ROLE_MISSING 实际 $($missing.error.code)" -ForegroundColor Red }
if (-not $missing.error.details.missing) { $script:fail++; Write-Host '  FAIL 应列出缺失角色' -ForegroundColor Red }

Write-Host "== 按模板创建四个 Agent =="
$templates = (Call GET '/agents/templates' $null $tokenA $teamIdA 200).Data
$schema = @{
    type = 'object'; required = @('summary', 'tasks')
    properties = @{
        summary = @{ type = 'string' }
        tasks   = @{ type = 'array'; items = @{ type = 'object'; required = @('id', 'title'); properties = @{ id = @{ type = 'string' }; title = @{ type = 'string' } } } }
    }
}
$agentIds = @{}
foreach ($role in @('planner', 'architect', 'coder', 'tester')) {
    $tpl = $templates.items | Where-Object { $_.key -eq $role } | Select-Object -First 1
    $body = @{
        name          = "Pipe-$role"
        role          = $role
        description   = "流水线 $role"
        provider_id   = $provider.id
        model         = $spec.model
        system_prompt = ($tpl.system_prompt + "`n本次输出请尽量精简：不超过 120 字，不要客套话。")
        temperature   = 0.2
        max_tokens    = @{ planner = 2000; architect = 4000; coder = 6000; tester = 3000 }[$role]
        max_steps     = 4
    }
    if ($role -eq 'planner') {
        $body['output_schema'] = $schema
        $body['max_tokens'] = 2000
    }
    $agent = (Call POST '/agents' $body $tokenA $teamIdA 201).Data
    $agentIds[$role] = $agent.id
}

Write-Host "== 取消：pending -> cancelled =="
$cancelTarget = (Call POST '/pipelines/from-template' @{ name = '待取消'; input = '这个应该被取消' } $tokenA $teamIdA 202).Data
$cancelled = (Call POST "/pipelines/$($cancelTarget.id)/cancel" $null $tokenA $teamIdA 202).Data
if ($cancelled.status -ne 'cancelled') { $script:fail++; Write-Host "  FAIL 取消后期望 cancelled 实际 $($cancelled.status)" -ForegroundColor Red }

Write-Host "== 完整四角色流水线（真实模型）=="
$created = Call POST '/pipelines/from-template' @{
    name = "四角色流水线 $suffix"; input = '做一个客户信息管理系统，支持新增、查询、修改、删除。'
    max_attempts = 2
} $tokenA $teamIdA 202
$pipeline = $created.Data
if (-not $pipeline.id) { Write-Host '  FAIL 未创建出流水线' -ForegroundColor Red; exit 1 }
if ($pipeline.steps.Count -ne 4) { $script:fail++; Write-Host "  FAIL 期望 4 步 实际 $($pipeline.steps.Count)" -ForegroundColor Red }
if ($pipeline.status -ne 'pending') { $script:fail++; Write-Host "  FAIL 初始状态期望 pending 实际 $($pipeline.status)" -ForegroundColor Red }

$deadline = (Get-Date).AddSeconds(600)
$final = $null
$polls = 0
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 4
    $polls++
    $current = (Call GET "/pipelines/$($pipeline.id)" $null $tokenA $teamIdA 200).Data
    $states = ($current.steps | ForEach-Object { "$($_.seq):$($_.status)" }) -join ' '
    Write-Host ("  [{0}] {1}  {2}" -f $polls, $current.status, $states)
    if ($current.status -in @('succeeded', 'failed', 'cancelled')) { $final = $current; break }
}
if ($null -eq $final) {
    $script:fail++
    Write-Host '  FAIL 流水线 600 秒内没有结束' -ForegroundColor Red
} elseif ($final.status -ne 'succeeded') {
    $script:fail++
    Write-Host ("  FAIL 流水线失败：{0} {1}" -f $final.error_code, $final.error_message) -ForegroundColor Red
} else {
    $roles = ($final.steps | ForEach-Object { $_.role }) -join '->'
    if ($roles -ne 'planner->architect->coder->tester') { $script:fail++; Write-Host "  FAIL 步骤顺序 $roles" -ForegroundColor Red }
    $order = ($final.steps | ForEach-Object { $_.seq }) -join ','
    if ($order -ne '1,2,3,4') { $script:fail++; Write-Host "  FAIL seq 顺序 $order" -ForegroundColor Red }
    foreach ($step in $final.steps) {
        if ($step.total_tokens -le 0) { $script:fail++; Write-Host "  FAIL 第 $($step.seq) 步未计量 token" -ForegroundColor Red }
        if (-not $step.output -or -not $step.output.text) { $script:fail++; Write-Host "  FAIL 第 $($step.seq) 步没有输出" -ForegroundColor Red }
        if ($step.attempts -lt 1) { $script:fail++; Write-Host "  FAIL 第 $($step.seq) 步 attempts 未记录" -ForegroundColor Red }
        if ($null -eq $step.started_at -or $null -eq $step.finished_at) { $script:fail++; Write-Host "  FAIL 第 $($step.seq) 步缺少时间戳" -ForegroundColor Red }
    }
    if ($final.total_tokens -le 0) { $script:fail++; Write-Host '  FAIL 流水线总 token 未汇总' -ForegroundColor Red }
    if (-not $final.output) { $script:fail++; Write-Host '  FAIL 流水线没有最终输出' -ForegroundColor Red }
    Write-Host ("  流水线 tokens={0} 用时={1:0.0}s" -f $final.total_tokens, (((Get-Date) - [datetime]$final.started_at).TotalSeconds))
    Write-Host ("  最终输出前 80 字：{0}" -f $final.output.text.Substring(0, [Math]::Min(80, $final.output.text.Length)))
}

Write-Host "== 终态不可取消 -> 409 =="
$invalid = (Call POST "/pipelines/$($pipeline.id)/cancel" $null $tokenA $teamIdA 409).Data
if ($invalid.error.code -ne 'PIPELINE_INVALID_STATE') { $script:fail++; Write-Host "  FAIL 期望 PIPELINE_INVALID_STATE 实际 $($invalid.error.code)" -ForegroundColor Red }

Write-Host "== 列表与团队隔离 =="
$list = (Call GET '/pipelines?limit=20' $null $tokenA $teamIdA 200).Data
if ($list.items.Count -lt 2) { $script:fail++; Write-Host '  FAIL 流水线列表数量不足' -ForegroundColor Red }
Call GET "/pipelines/$($pipeline.id)" $null $tokenB $teamIdB 404 | Out-Null
$cross = (Call GET "/pipelines/$($pipeline.id)" $null $tokenB $teamIdB 404).Data
if ($cross.error.code -ne 'PIPELINE_NOT_FOUND') { $script:fail++; Write-Host '  FAIL 跨团队应返回 PIPELINE_NOT_FOUND' -ForegroundColor Red }
$empty = (Call GET '/pipelines' $null $tokenB $teamIdB 200).Data
if ($empty.items.Count -ne 0) { $script:fail++; Write-Host '  FAIL 他人团队不应看到流水线' -ForegroundColor Red }

Write-Host ""
if ($script:fail -gt 0) {
    Write-Host "流水线自检有 $($script:fail) 项失败" -ForegroundColor Red
    exit 1
}
Write-Host "流水线自检通过：四角色协作/状态流转/重试记录/取消/团队隔离" -ForegroundColor Green
Write-Host ("（团队 {0}，流水线 {1}）" -f $teamIdA, $pipeline.id)
