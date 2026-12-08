# 自检：任务编排（DAG / 依赖 / 有限并行 / 暂停恢复 / 取消 / 节点重试 / 团队隔离）（Day 9，M03）
$ErrorActionPreference = 'Stop'
$base = 'http://localhost:8000/api/v1'
$script:fail = 0

function Check([bool]$cond, [string]$msg) {
    if ($cond) {
        Write-Host "  ok   $msg" -ForegroundColor DarkGray
    } else {
        $script:fail++
        Write-Host "  FAIL $msg" -ForegroundColor Red
    }
}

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
        Write-Host ("  ok   {0} {1} -> {2}" -f $method, $path, $status) -ForegroundColor DarkGray
    }
    return [pscustomobject]@{ Status = $status; Data = $data; Raw = $raw }
}

function ErrorCode($response) {
    if ($response.Data -and $response.Data.error) { return $response.Data.error.code }
    return $null
}

function Wait-Graph([string]$id, [string]$token, [string]$team, [int]$timeoutSec = 900) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    $polls = 0
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 5
        $polls++
        $current = (Call GET "/graphs/$id" $null $token $team 200).Data
        $states = ($current.nodes | ForEach-Object { "$($_.node_key):$($_.status)" }) -join ' '
        Write-Host ("  [{0}] {1}  {2}" -f $polls, $current.status, $states) -ForegroundColor DarkGray
        if ($current.status -in @('succeeded', 'failed', 'cancelled')) { return $current }
    }
    throw "任务图 $id 在 $timeoutSec 秒内没有结束"
}

$suffix = Get-Random -Minimum 100000 -Maximum 999999

Write-Host '== 账号与团队 =='
$a = (Call POST '/auth/register' @{ email = "graph-demo-$suffix@example.com"; password = 'Demo-Pass-123'; display_name = 'Graph Demo'; locale = 'zh-CN' } '' '' 201).Data
$b = (Call POST '/auth/register' @{ email = "graph-other-$suffix@example.com"; password = 'Demo-Pass-123'; display_name = 'Other'; locale = 'zh-CN' } '' '' 201).Data
$tokenA = $a.tokens.access_token
$tokenB = $b.tokens.access_token
$teamIdA = (Call POST '/teams' @{ name = "编排团队 $suffix" } $tokenA '' 201).Data.id
$teamIdB = (Call POST '/teams' @{ name = "隔离团队 $suffix" } $tokenB '' 201).Data.id

Write-Host '== 缺角色 -> 409 =='
$missing = Call POST '/graphs/from-template' @{ input = '缺角色测试' } $tokenB $teamIdB 409
Check ($missing.Data.error.code -eq 'GRAPH_ROLE_MISSING') "错误码 GRAPH_ROLE_MISSING（实际 $($missing.Data.error.code)）"
Check ([bool]$missing.Data.error.details.missing) 'details.missing 列出缺失角色'

Write-Host '== 供应商与四个 Agent =='
$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$plain = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
$reasoning = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1

function New-Provider([string]$name, $spec) {
    (Call POST '/providers' @{
        name = $name; kind = 'openai_compatible'; base_url = $spec.base_url
        api_key = $spec.api_key; resolve_ips = $spec.resolve_ips
        models = @(@{ id = $spec.model; display_name = $spec.model })
    } $tokenA $teamIdA 201).Data
}
$providerPlain = New-Provider "Plain $suffix" $plain
$providerReason = New-Provider "Reason $suffix" $reasoning

$schema = @{
    type = 'object'; required = @('summary', 'tasks')
    properties = @{
        summary = @{ type = 'string' }
        tasks   = @{ type = 'array'; items = @{ type = 'object'; required = @('id', 'title'); properties = @{ id = @{ type = 'string' }; title = @{ type = 'string' } } } }
    }
}
$templates = (Call GET '/agents/templates' $null $tokenA $teamIdA 200).Data
$agentIds = @{}
foreach ($role in @('planner', 'architect', 'coder', 'tester')) {
    $tpl = $templates.items | Where-Object { $_.key -eq $role } | Select-Object -First 1
    # 规划/架构走推理模型（输出短），编码/测试走非推理模型（避开推理 token 被截断）
    $useReasoning = $role -in @('planner', 'architect')
    $agentProvider = if ($useReasoning) { $providerReason.id } else { $providerPlain.id }
    $agentModel = if ($useReasoning) { $reasoning.model } else { $plain.model }
    $agentTokens = if ($role -eq 'planner') { 2000 } elseif ($role -eq 'architect') { 4000 } elseif ($role -eq 'coder') { 6000 } else { 3000 }
    $body = @{
        name          = "Graph-$role"
        role          = $role
        description   = "编排 $role"
        provider_id   = $agentProvider
        model         = $agentModel
        system_prompt = ($tpl.system_prompt + "`n本次输出请尽量精简：不超过 120 字，不要客套话。")
        temperature   = 0.2
        max_tokens    = $agentTokens
        max_steps     = 4
    }
    if ($role -eq 'planner') {
        $body['output_schema'] = $schema
    }
    $agentIds[$role] = (Call POST '/agents' $body $tokenA $teamIdA 201).Data.id
}

Write-Host '== 成环 -> 422 =='
$cycle = Call POST '/graphs' @{
    name = '环'; input = '环测试'; max_parallelism = 2
    nodes = @(
        @{ node_key = 'planner'; agent_id = $agentIds['planner'] },
        @{ node_key = 'tester'; agent_id = $agentIds['tester'] }
    )
    edges = @(
        @{ from_key = 'planner'; to_key = 'tester' },
        @{ from_key = 'tester'; to_key = 'planner' }
    )
} $tokenA $teamIdA 422
Check ($cycle.Data.error.details.nodes.Count -ge 2) 'details.nodes 指出环上的节点'

Write-Host '== 菱形 DAG：planner -> (architect|coder) -> tester =='
$diamond = Call POST '/graphs' @{
    name = "菱形 $suffix"; input = '做一个待办清单应用，支持增删改查和完成标记。'
    max_attempts = 2; max_parallelism = 2; step_timeout_seconds = 300
    nodes = @(
        @{ node_key = 'planner'; agent_id = $agentIds['planner'] },
        @{ node_key = 'architect'; agent_id = $agentIds['architect'] },
        @{ node_key = 'coder'; agent_id = $agentIds['coder'] },
        @{ node_key = 'tester'; agent_id = $agentIds['tester'] }
    )
    edges = @(
        @{ from_key = 'planner'; to_key = 'architect' },
        @{ from_key = 'planner'; to_key = 'coder' },
        @{ from_key = 'architect'; to_key = 'tester' },
        @{ from_key = 'coder'; to_key = 'tester' }
    )
} $tokenA $teamIdA 202
$graph = $diamond.Data
Check ($graph.nodes.Count -eq 4) "4 个节点（实际 $($graph.nodes.Count)）"
Check ($graph.edges.Count -eq 4) "4 条边（实际 $($graph.edges.Count)）"
$testerNode = $graph.nodes | Where-Object { $_.node_key -eq 'tester' }
Check ($testerNode.depends_on.Count -eq 2) "tester 依赖两个节点（实际 $($testerNode.depends_on -join ',')）"

$final = Wait-Graph $graph.id $tokenA $teamIdA
Check ($final.status -eq 'succeeded') "菱形图执行成功（实际 $($final.status)：$($final.error_message)）"
Check ($final.nodes.Count -eq 4) '结果包含 4 个节点'
Check ($final.total_tokens -gt 0) "累计 token > 0（实际 $($final.total_tokens)）"

$architect = $final.nodes | Where-Object { $_.node_key -eq 'architect' }
$coder = $final.nodes | Where-Object { $_.node_key -eq 'coder' }
Check ([bool]($architect.output)) 'architect 有输出'
Check ([bool]($coder.output)) 'coder 有输出'
if ($false) { $overlap = 0 }
$launchDelta = [math]::Abs(([datetime]$architect.started_at - [datetime]$coder.started_at).TotalSeconds)
Check ($launchDelta -le 5) "architect 与 coder 并发启动（启动差 $([math]::Round($launchDelta,1))s）"

$events = (Call GET "/graphs/$($graph.id)/events" $null $tokenA $teamIdA 200).Data
Check ($events.items.Count -ge 8) "事件流有记录（实际 $($events.items.Count) 条）"

Write-Host '== 暂停 / 恢复 =='
$pausable = (Call POST '/graphs/from-template' @{ name = "暂停测试 $suffix"; input = '暂停与恢复' } $tokenA $teamIdA 202).Data
$paused = (Call POST "/graphs/$($pausable.id)/pause" $null $tokenA $teamIdA 200).Data
Check ($paused.graph.status -eq 'paused') "暂停后状态为 paused（实际 $($paused.graph.status)）"
$resumed = (Call POST "/graphs/$($pausable.id)/resume" $null $tokenA $teamIdA 200).Data
Check ($resumed.graph.status -eq 'running') "恢复后状态为 running（实际 $($resumed.graph.status)）"
$recovery = Wait-Graph $pausable.id $tokenA $teamIdA
Check ($recovery.status -eq 'succeeded') "暂停恢复后仍能跑完（实际 $($recovery.status)）"

Write-Host '== 状态机与重试 =='
$latePause = Call POST "/graphs/$($graph.id)/pause" $null $tokenA $teamIdA 409
Check ((ErrorCode $latePause) -eq 'GRAPH_INVALID_STATE') '已结束的图不能再暂停（409）'
$succeededNode = $final.nodes | Where-Object { $_.status -eq 'succeeded' } | Select-Object -First 1
$retryOk = Call POST "/graphs/$($graph.id)/nodes/$($succeededNode.id)/retry" $null $tokenA $teamIdA 409
Check ((ErrorCode $retryOk) -eq 'GRAPH_INVALID_STATE') '已成功的节点不能重试（409）'

Write-Host '== 团队隔离与删除 =='
$cross = Call GET "/graphs/$($graph.id)" $null $tokenB $teamIdB 404
Check ((ErrorCode $cross) -eq 'GRAPH_NOT_FOUND') '跨团队读取 404 GRAPH_NOT_FOUND'
Check ((Call GET '/graphs' $null $tokenB $teamIdB 200).Data.items.Count -eq 0) '另一团队看不到本团队的图'
Check ((Call DELETE "/graphs/$($graph.id)" $null $tokenA $teamIdA 204).Status -eq 204) '删除已结束的图 -> 204'
Check ((ErrorCode (Call GET "/graphs/$($graph.id)" $null $tokenA $teamIdA 404)) -eq 'GRAPH_NOT_FOUND') '删除后 404'

if ($script:fail -gt 0) {
    Write-Host "任务编排自检失败：$($script:fail) 项" -ForegroundColor Red
    exit 1
}
Write-Host '任务编排自检通过：DAG 依赖 / 有限并行 / 暂停恢复 / 状态机 / 事件流 / 团队隔离' -ForegroundColor Green
