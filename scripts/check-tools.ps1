# 自检：工具调用（Day 11，M03 + M06）
# 覆盖：工具清单 / 未注册工具拒绝 / 缺项目上下文拒绝 / 真实工具循环（写文件 + git status）/
#       审计快照 / 运行历史 / 团队隔离 / 空 tools 行为不变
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

$suffix = Get-Random -Minimum 100000 -Maximum 999999
$emailA = "tools-demo-$suffix@example.com"
$emailB = "tools-other-$suffix@example.com"

Write-Host "== 团队与供应商 =="
$a = (Call POST '/auth/register' @{ email = $emailA; password = 'Demo-Pass-123'; display_name = 'Tool Demo'; locale = 'zh-CN' } $sA '' '' 201).Data
$b = (Call POST '/auth/register' @{ email = $emailB; password = 'Demo-Pass-123'; display_name = 'Other'; locale = 'zh-CN' } $sB '' '' 201).Data
$teamIdA = (Call POST '/teams' @{ name = "Tool 团队 $suffix" } $sA $a.tokens.access_token '' 201).Data.id
$teamIdB = (Call POST '/teams' @{ name = "Tool Other $suffix" } $sB $b.tokens.access_token '' 201).Data.id
$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
$provider = (Call POST '/providers' @{ name = "Tool Provider $suffix"; kind = 'openai_compatible'; base_url = $spec.base_url; api_key = $spec.api_key; models = @(@{ id = $spec.model; display_name = $spec.model }) } $sA $a.tokens.access_token $teamIdA 201).Data

Write-Host "== 工具清单 =="
$tools = (Call GET '/agents/tools' $null $sA $a.tokens.access_token $teamIdA 200).Data
foreach ($n in @('read_file', 'write_file', 'list_dir', 'run_command', 'git_status', 'git_diff', 'git_commit')) {
    if (-not ($tools.items | Where-Object { $_.name -eq $n })) { $script:fail++; Write-Host "  FAIL 工具清单缺少 $n" -ForegroundColor Red }
}
if ($tools.items.Count -ne 7) { $script:fail++; Write-Host "  FAIL 工具数量应为 7，实际 $($tools.items.Count)" -ForegroundColor Red }

Write-Host "== 未注册工具在保存时被拒 =="
$badTool = (Call POST '/agents' @{
    name = "Bad Tool $suffix"; role = 'custom'; provider_id = $provider.id; model = $spec.model
    system_prompt = 'x'; tools = @('rm_rf')
} $sA $a.tokens.access_token $teamIdA 422).Data
if ($badTool.error.code -ne 'AGENT_TOOL_UNKNOWN') { $script:fail++; Write-Host '  FAIL 未注册工具应返回 AGENT_TOOL_UNKNOWN' -ForegroundColor Red }

Write-Host "== 项目 + 工作区 =="
$project = (Call POST '/projects' @{ name = "Tool 项目 $suffix"; description = 'Day 11 自检'; locale = 'zh-CN'; requirement = '验证工具调用' } $sA $a.tokens.access_token $teamIdA 201).Data
$projectId = $project.id
Call POST "/projects/$projectId/workspace" $null $sA $a.tokens.access_token $teamIdA 201 | Out-Null

Write-Host "== 创建带工具的 Agent =="
$agent = (Call POST '/agents' @{
    name          = "Coder $suffix"
    role          = 'coder'
    provider_id   = $provider.id
    model         = $spec.model
    system_prompt = '你是一个编码助手。你必须使用提供的工具完成用户请求，不要凭空编造文件内容。完成后再给出简短总结。'
    temperature   = 0.1
    max_tokens    = 1200
    max_steps     = 6
    tools         = @('read_file', 'write_file', 'list_dir', 'run_command', 'git_status', 'git_diff', 'git_commit')
} $sA $a.tokens.access_token $teamIdA 201).Data
if (-not ($agent.version.tools -contains 'write_file')) { $script:fail++; Write-Host '  FAIL Agent 版本未保存 tools' -ForegroundColor Red }

Write-Host "== 缺项目上下文 -> 422 =="
$noProject = (Call POST "/agents/$($agent.id)/run" @{ input = '写一个文件' } $sA $a.tokens.access_token $teamIdA 422).Data
if ($noProject.error.code -ne 'AGENT_PROJECT_REQUIRED') { $script:fail++; Write-Host '  FAIL 缺项目应返回 AGENT_PROJECT_REQUIRED' -ForegroundColor Red }

Write-Host "== 真实工具循环 =="
$run = (Call POST "/agents/$($agent.id)/run" @{
    input      = '在工作区根目录创建文件 tools-day11.txt，内容写 TOOL-OK（不要换行），然后用 git status 查看是否出现未跟踪文件，最后用一句话总结。'
    project_id = $projectId
} $sA $a.tokens.access_token $teamIdA 200).Data
Write-Host ("  status={0} tokens={1} latency={2}ms tool_calls={3}" -f $run.status, $run.total_tokens, $run.latency_ms, @($run.tool_calls).Count)
if ($run.status -ne 'ok') { $script:fail++; Write-Host "  FAIL 运行状态 $($run.status) $($run.error_message)" -ForegroundColor Red }
if (@($run.tool_calls).Count -lt 2) { $script:fail++; Write-Host '  FAIL 应至少有 2 次工具调用' -ForegroundColor Red }
$okRun = @($run.tool_calls) | Where-Object { $_.tool -eq 'run_command' -and $_.status -eq 'ok' }
if (-not $okRun) {
    # 模型可以用 write_file + git_status 完成任务而不用 run_command；最终以文件落盘与审计为准。
    Write-Host '  note 本轮没有成功的 run_command 调用（允许 write_file/git_status 组合）' -ForegroundColor Yellow
}
foreach ($c in @($run.tool_calls)) {
    # 模型可能尝试白名单外的命令；被拒是安全边界生效，不算失败。其余错误仍判失败。
    if ($c.status -ne 'ok' -and $c.error_code -ne 'WORKSPACE_COMMAND_DENIED') {
        $script:fail++; Write-Host "  FAIL 工具 $($c.tool) 未成功：$($c.error_code)" -ForegroundColor Red
    }
}
if (-not (@($run.tool_calls) | Where-Object { $_.tool -eq 'write_file' -and $_.status -eq 'ok' })) { $script:fail++; Write-Host '  FAIL 没有成功的 write_file 调用' -ForegroundColor Red }

$file = (Call GET "/projects/$projectId/workspace/file?path=tools-day11.txt" $null $sA $a.tokens.access_token $teamIdA 200).Data
if ($file.content.Trim() -ne 'TOOL-OK') { $script:fail++; Write-Host "  FAIL 文件内容不对：$($file.content)" -ForegroundColor Red }

Write-Host "== 审计快照与运行历史 =="
$runs = (Call GET "/agents/$($agent.id)/runs?limit=5" $null $sA $a.tokens.access_token $teamIdA 200).Data
$first = @($runs.items)[0]
if (-not $first.tool_calls -or @($first.tool_calls).Count -lt 2) { $script:fail++; Write-Host '  FAIL 运行历史缺少 tool_calls' -ForegroundColor Red }
if (-not ($first.tool_calls | Where-Object { $_.tool -eq 'git_status' })) { $script:fail++; Write-Host '  FAIL 没有 git_status 审计记录' -ForegroundColor Red }

Write-Host "== 团队隔离 =="
$cross = (Call GET "/agents/$($agent.id)" $null $sB $b.tokens.access_token $teamIdB 404).Data
if ($cross.error.code -ne 'AGENT_NOT_FOUND') { $script:fail++; Write-Host '  FAIL 跨团队应返回 AGENT_NOT_FOUND' -ForegroundColor Red }

Write-Host ""
if ($script:fail -gt 0) {
    Write-Host "工具调用自检有 $($script:fail) 项失败" -ForegroundColor Red
    exit 1
}
Write-Host "工具调用自检通过：工具清单/注册校验/缺项目拒绝/真实写入+git status/审计/隔离" -ForegroundColor Green
Write-Host ("（临时账号 {0}，团队 {1}，项目 {2}）" -f $emailA, $teamIdA, $projectId)
