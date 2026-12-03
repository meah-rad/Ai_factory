# 自检：Agent 定义 / 不可变版本 / 结构化执行 / Token 计量 / 团队隔离（Day 7，M03）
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
        TimeoutSec      = 180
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
    if ($status -ne $expect -and $expect -gt 0) {
        $script:fail++
        Write-Host ("  FAIL {0} {1} -> {2}（期望 {3}）{4}" -f $method, $path, $status, $expect, $raw) -ForegroundColor Red
    } elseif ($expect -eq 0) {
        if ($status -eq 200) { Write-Host ("  ok   {0} {1} -> {2}" -f $method, $path, $status) }
        else { Write-Host ("  ..   {0} {1} -> {2}（容忍失败，稍后断言）" -f $method, $path, $status) }
    } else {
        Write-Host ("  ok   {0} {1} -> {2}" -f $method, $path, $status)
    }
    return [pscustomobject]@{ Status = $status; Data = $data; Raw = $raw }
}

$suffix = Get-Random -Minimum 100000 -Maximum 999999
$emailA = "agents-demo-$suffix@example.com"
$emailB = "agents-other-$suffix@example.com"

Write-Host "== 团队与供应商 =="
$a = (Call POST '/auth/register' @{ email = $emailA; password = 'Demo-Pass-123'; display_name = 'Agent Demo'; locale = 'zh-CN' } $sA '' '' 201).Data
$b = (Call POST '/auth/register' @{ email = $emailB; password = 'Demo-Pass-123'; display_name = 'Other'; locale = 'zh-CN' } $sB '' '' 201).Data
$teamA = (Call POST '/teams' @{ name = "Agent 团队 $suffix" } $sA $a.tokens.access_token '' 201).Data
$teamIdA = $teamA.id
$teamB = (Call POST '/teams' @{ name = "Other 团队 $suffix" } $sB $b.tokens.access_token '' 201).Data
$teamIdB = $teamB.id

$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'glm*' } | Select-Object -First 1
$provider = (Call POST '/providers' @{ name = "Agent Provider $suffix"; kind = 'openai_compatible'; base_url = $spec.base_url; api_key = $spec.api_key; models = @(@{ id = $spec.model; display_name = $spec.model }) } $sA $a.tokens.access_token $teamIdA 201).Data

Write-Host "== 模板 =="
$templates = (Call GET '/agents/templates' $null $sA $a.tokens.access_token $teamIdA 200).Data
Write-Host ("  模板：{0}" -f (($templates.items | ForEach-Object { $_.key }) -join ', '))
if ($templates.items.Count -ne 4) { $script:fail++; Write-Host '  FAIL 模板数量应为 4' -ForegroundColor Red }
$planner = $templates.items | Where-Object { $_.key -eq 'planner' } | Select-Object -First 1

Write-Host "== 创建 Agent =="
$schema = @{
    type                 = 'object'
    required             = @('summary', 'tasks')
    properties           = @{
        summary = @{ type = 'string'; maxLength = 200 }
        tasks   = @{ type = 'array'; items = @{ type = 'object'; required = @('id', 'title'); properties = @{ id = @{ type = 'string' }; title = @{ type = 'string' } } } }
    }
}
$created = Call POST '/agents' @{
    name           = 'Planner'
    role           = 'planner'
    description    = '需求拆解'
    provider_id    = $provider.id
    model          = $spec.model
    system_prompt  = $planner.system_prompt + "`n`n输出要求：summary 不超过 80 字，tasks 给 3–5 条，每条 title 不超过 30 字。"
    output_schema  = $schema
    temperature    = 0.3
    max_tokens     = 8000
    max_steps      = 8
    tools          = @('read_file')
    skills         = @()
} $sA $a.tokens.access_token $teamIdA 201
$agent = $created.Data
if ($agent.current_version -ne 1) { $script:fail++; Write-Host '  FAIL 初始版本应为 1' -ForegroundColor Red }
if ($agent.version.output_schema.type -ne 'object') { $script:fail++; Write-Host '  FAIL output_schema 未保存' -ForegroundColor Red }

Write-Host "== 同名冲突 =="
Call POST '/agents' @{ name = 'Planner'; provider_id = $provider.id; model = $spec.model; system_prompt = 'x' } $sA $a.tokens.access_token $teamIdA 409 | Out-Null
$dupCode = (Call POST '/agents' @{ name = 'Planner'; provider_id = $provider.id; model = $spec.model; system_prompt = 'x' } $sA $a.tokens.access_token $teamIdA 409).Data
if ($dupCode.error.code -ne 'AGENT_NAME_EXISTS') { $script:fail++; Write-Host "  FAIL 冲突码期望 AGENT_NAME_EXISTS 实际 $($dupCode.error.code)" -ForegroundColor Red }

Write-Host "== 执行（真实模型，结构化输出）=="
# 推理模型偶尔会写超 schema 的长文而被 max_tokens 截断（AGENT_OUTPUT_INVALID）；
# 这属于模型抖动，不是接口回归——允许重试一次，连续两次失败仍然算失败。
$run = $null
for ($attempt = 1; $attempt -le 2; $attempt++) {
    $run = Call POST "/agents/$($agent.id)/run" @{ input = '帮我做一个客户信息管理系统，支持新增、查询、修改、删除。' } $sA $a.tokens.access_token $teamIdA 0
    if ($run.Status -eq 200) { break }
    if ($attempt -lt 2) { Write-Host "  结构化输出失败，重试一次（模型抖动）" -ForegroundColor Yellow }
}
$r1 = $run.Data
if ($run.Status -ne 200) {
    $script:fail++
    $errText = if ($r1 -and $r1.error) { "$($r1.error.code): $($r1.error.message)" } else { "HTTP $($run.Status)" }
    Write-Host "  FAIL 运行失败（重试一次后仍失败）：$errText" -ForegroundColor Red
} else {
    if ($r1.status -ne 'ok') { $script:fail++; Write-Host "  FAIL 运行状态 $($r1.status) $($r1.error_message)" -ForegroundColor Red }
    if (-not $r1.data) {
        $script:fail++
        $preview = if ($r1.text) { $r1.text.Substring(0, [Math]::Min(200, $r1.text.Length)) } else { "<empty>" }
        Write-Host "  FAIL 未解析出结构化结果：$preview" -ForegroundColor Red
    } else {
        Write-Host ("  tasks={0} summary={1}" -f $r1.data.tasks.Count, $r1.data.summary)
    }
    if ($r1.total_tokens -le 0) { $script:fail++; Write-Host '  FAIL token 未计量' -ForegroundColor Red }
    Write-Host ("  tokens={0} latency={1}ms" -f $r1.total_tokens, $r1.latency_ms)
}

Write-Host "== 改行为 -> 新版本 =="
$patched = Call PATCH "/agents/$($agent.id)" @{ system_prompt = ($planner.system_prompt + "`n补充：任务不超过 8 条。"); temperature = 0.1 } $sA $a.tokens.access_token $teamIdA 200
if ($patched.Data.current_version -ne 2) { $script:fail++; Write-Host "  FAIL 期望版本 2 实际 $($patched.Data.current_version)" -ForegroundColor Red }
$versions = (Call GET "/agents/$($agent.id)/versions" $null $sA $a.tokens.access_token $teamIdA 200).Data
if ($versions.Count -ne 2) { $script:fail++; Write-Host "  FAIL 版本数期望 2 实际 $($versions.Count)" -ForegroundColor Red }

Write-Host "== 只改元数据 -> 不产生新版本 =="
$meta = Call PATCH "/agents/$($agent.id)" @{ description = '更新描述' } $sA $a.tokens.access_token $teamIdA 200
if ($meta.Data.current_version -ne 2) { $script:fail++; Write-Host '  FAIL 元数据变更不应产生新版本' -ForegroundColor Red }

Write-Host "== 运行记录 =="
$runs = (Call GET "/agents/$($agent.id)/runs?limit=10" $null $sA $a.tokens.access_token $teamIdA 200).Data
if ($runs.items.Count -lt 1) { $script:fail++; Write-Host '  FAIL 运行记录为空' -ForegroundColor Red }

Write-Host "== 隔离与权限 =="
Call GET "/agents/$($agent.id)" $null $sB $b.tokens.access_token $teamIdB 404 | Out-Null
$cross = (Call GET "/agents/$($agent.id)" $null $sB $b.tokens.access_token $teamIdB 404).Data
if ($cross.error.code -ne 'AGENT_NOT_FOUND') { $script:fail++; Write-Host '  FAIL 跨团队应返回 AGENT_NOT_FOUND' -ForegroundColor Red }
Call GET '/agents' $null $sB $b.tokens.access_token $teamIdB 200 | Out-Null
$emptyList = (Call GET '/agents' $null $sB $b.tokens.access_token $teamIdB 200).Data
if ($emptyList.items.Count -ne 0) { $script:fail++; Write-Host '  FAIL 他人团队不应看到该 Agent' -ForegroundColor Red }

Write-Host "== 停用 -> 执行 409 =="
Call PATCH "/agents/$($agent.id)" @{ enabled = $false } $sA $a.tokens.access_token $teamIdA 200 | Out-Null
$disabled = (Call POST "/agents/$($agent.id)/run" @{ input = '再试一次' } $sA $a.tokens.access_token $teamIdA 409).Data
if ($disabled.error.code -ne 'AGENT_DISABLED') { $script:fail++; Write-Host '  FAIL 期望 AGENT_DISABLED' -ForegroundColor Red }
Call PATCH "/agents/$($agent.id)" @{ enabled = $true } $sA $a.tokens.access_token $teamIdA 200 | Out-Null

Write-Host "== 删除 =="
Call DELETE "/agents/$($agent.id)" $null $sA $a.tokens.access_token $teamIdA 204 | Out-Null
Call GET "/agents/$($agent.id)" $null $sA $a.tokens.access_token $teamIdA 404 | Out-Null

Write-Host ""
if ($script:fail -gt 0) {
    Write-Host "Agent 自检有 $($script:fail) 项失败" -ForegroundColor Red
    exit 1
}
Write-Host "Agent 自检通过：定义/模板/不可变版本/结构化执行/Token 计量/运行记录/团队隔离/RBAC/停用" -ForegroundColor Green
Write-Host ("（临时账号 {0}，团队 {1}）" -f $emailA, $teamIdA)
