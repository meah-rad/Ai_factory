# 自检：Skill 中心（SKILL.md 解析/不可变版本/启停/绑定 Agent/注入执行/团队隔离，Day 10，M05）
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
    if ($status -ne $expect) {
        $script:fail++
        Write-Host ("  FAIL {0} {1} -> {2}（期望 {3}）{4}" -f $method, $path, $status, $expect, $raw) -ForegroundColor Red
    } else {
        Write-Host ("  ok   {0} {1} -> {2}" -f $method, $path, $status)
    }
    return [pscustomobject]@{ Status = $status; Data = $data; Raw = $raw }
}

function Skill-Doc([string]$slug, [string]$semver, [string]$body) {
    return @"
---
key: $slug
name: PRD Writer
version: $semver
category: product
description: 把一句需求写成可验收的 PRD
tags: [prd, requirements]
tools: []
---

$body
"@
}

$suffix = Get-Random -Minimum 100000 -Maximum 999999
$slug = "prd-$suffix"
$emailA = "skills-demo-$suffix@example.com"
$emailB = "skills-other-$suffix@example.com"

Write-Host "== 团队与供应商 =="
$a = (Call POST '/auth/register' @{ email = $emailA; password = 'Demo-Pass-123'; display_name = 'Skill Demo'; locale = 'zh-CN' } $sA '' '' 201).Data
$b = (Call POST '/auth/register' @{ email = $emailB; password = 'Demo-Pass-123'; display_name = 'Other'; locale = 'zh-CN' } $sB '' '' 201).Data
$teamA = (Call POST '/teams' @{ name = "Skill 团队 $suffix" } $sA $a.tokens.access_token '' 201).Data
$teamIdA = $teamA.id
$teamB = (Call POST '/teams' @{ name = "Other 团队 $suffix" } $sB $b.tokens.access_token '' 201).Data
$teamIdB = $teamB.id

$secret = Get-Content (Join-Path (Get-Location) '.secrets\providers.local.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$spec = $secret.providers | Where-Object { $_.model -like 'deepseek*' } | Select-Object -First 1
$provider = (Call POST '/providers' @{ name = "Skill Provider $suffix"; kind = 'openai_compatible'; base_url = $spec.base_url; api_key = $spec.api_key; models = @(@{ id = $spec.model; display_name = $spec.model }) } $sA $a.tokens.access_token $teamIdA 201).Data

Write-Host "== 解析失败 =="
Call POST '/skills/validate' @{ content = '没有 front-matter 的普通文本' } $sA $a.tokens.access_token $teamIdA 422 | Out-Null
$bad = (Call POST '/skills' @{ content = '普通文本'; enabled = $true } $sA $a.tokens.access_token $teamIdA 422).Data
if ($bad.error.code -ne 'SKILL_MANIFEST_INVALID') { $script:fail++; Write-Host "  FAIL 期望 SKILL_MANIFEST_INVALID 实际 $($bad.error.code)" -ForegroundColor Red }

Write-Host "== 导入 v1 =="
$v1Body = "# 工作方式`n`n1. 先复述目标。`n2. 再列验收标准。"
$v1Doc = Skill-Doc $slug '1.0.0' $v1Body
$validated = (Call POST '/skills/validate' @{ content = $v1Doc } $sA $a.tokens.access_token $teamIdA 200).Data
if ($validated.manifest.key -ne $slug) { $script:fail++; Write-Host '  FAIL 解析出的 key 不正确' -ForegroundColor Red }
if ($validated.body_chars -le 0) { $script:fail++; Write-Host '  FAIL 正文长度应大于 0' -ForegroundColor Red }
$imported = (Call POST '/skills' @{ content = $v1Doc; enabled = $true } $sA $a.tokens.access_token $teamIdA 201).Data
$skillId = $imported.id
if ($imported.current_version -ne 1) { $script:fail++; Write-Host '  FAIL 初始版本应为 1' -ForegroundColor Red }
if ($imported.version.manifest.version -ne '1.0.0') { $script:fail++; Write-Host '  FAIL semver 未保存' -ForegroundColor Red }

Write-Host "== 重复导入 -> 409 =="
$dup = (Call POST '/skills' @{ content = $v1Doc } $sA $a.tokens.access_token $teamIdA 409).Data
if ($dup.error.code -ne 'SKILL_VERSION_CONFLICT') { $script:fail++; Write-Host '  FAIL 期望 SKILL_VERSION_CONFLICT' -ForegroundColor Red }

Write-Host "== 发布 v2（同 key、内容变化） =="
$v2Body = "# 回答规范`n`n每次回答必须在第一行输出 SKILL-OK，然后另起一行给出结论。"
$v2Doc = Skill-Doc $slug '1.1.0' $v2Body
Call POST "/skills/$skillId/versions" @{ content = $v2Doc } $sA $a.tokens.access_token $teamIdA 201 | Out-Null
$detail = (Call GET "/skills/$skillId" $null $sA $a.tokens.access_token $teamIdA 200).Data
if ($detail.current_version -ne 2) { $script:fail++; Write-Host "  FAIL 期望 current_version 2 实际 $($detail.current_version)" -ForegroundColor Red }
$versions = (Call GET "/skills/$skillId/versions" $null $sA $a.tokens.access_token $teamIdA 200).Data
if ($versions.items.Count -ne 2) { $script:fail++; Write-Host '  FAIL 版本数应为 2' -ForegroundColor Red }
$old = (Call GET "/skills/$skillId/versions/1" $null $sA $a.tokens.access_token $teamIdA 200).Data
if ($old.content -notmatch '先复述目标') { $script:fail++; Write-Host '  FAIL v1 内容不可变校验失败' -ForegroundColor Red }

Write-Host "== 版本冲突（semver 复用 / 同内容 / key 不匹配） =="
$reuse = (Call POST "/skills/$skillId/versions" @{ content = (Skill-Doc $slug '1.1.0' '完全不同的正文') } $sA $a.tokens.access_token $teamIdA 409).Data
if ($reuse.error.code -ne 'SKILL_VERSION_CONFLICT') { $script:fail++; Write-Host '  FAIL 复用 semver 应 409' -ForegroundColor Red }
Call POST "/skills/$skillId/versions" @{ content = $v2Doc } $sA $a.tokens.access_token $teamIdA 409 | Out-Null
$wrongKey = (Call POST "/skills/$skillId/versions" @{ content = (Skill-Doc "other-$suffix" '2.0.0' '正文') } $sA $a.tokens.access_token $teamIdA 422).Data
if ($wrongKey.error.code -ne 'SKILL_MANIFEST_INVALID') { $script:fail++; Write-Host '  FAIL key 不匹配应 422' -ForegroundColor Red }

Write-Host "== 预览 =="
$preview = (Call POST '/skills/preview' @{ slugs = @($slug) } $sA $a.tokens.access_token $teamIdA 200).Data
if ($preview.prompt_chars -le 0) { $script:fail++; Write-Host '  FAIL 预览正文为空' -ForegroundColor Red }
if ($preview.over_limit) { $script:fail++; Write-Host '  FAIL 预览不应超限' -ForegroundColor Red }

Write-Host "== 停用 -> 不注入；启用 -> 恢复 =="
Call PATCH "/skills/$skillId" @{ enabled = $false } $sA $a.tokens.access_token $teamIdA 200 | Out-Null
$off = (Call POST '/skills/preview' @{ slugs = @($slug) } $sA $a.tokens.access_token $teamIdA 200).Data
if ($off.prompt_chars -ne 0) { $script:fail++; Write-Host '  FAIL 停用后不应注入（preview）' -ForegroundColor Red }
Call PATCH "/skills/$skillId" @{ enabled = $true } $sA $a.tokens.access_token $teamIdA 200 | Out-Null

Write-Host "== 绑定不存在的 Skill -> 422 =="
Call POST '/agents' @{ name = 'Bad Bind'; role = 'custom'; provider_id = $provider.id; model = $spec.model; system_prompt = 'x'; skills = @("missing-$suffix") } $sA $a.tokens.access_token $teamIdA 422 | Out-Null

Write-Host "== 创建绑定 Agent 并执行（真实模型，验证注入改变输出） =="
$agent = (Call POST '/agents' @{
    name          = "Skill Agent $suffix"
    role          = 'custom'
    provider_id   = $provider.id
    model         = $spec.model
    system_prompt = '你是一个严谨的助手。'
    temperature   = 0.1
    max_tokens    = 800
    skills        = @($slug)
} $sA $a.tokens.access_token $teamIdA 201).Data
if (-not ($agent.version.skills -contains $slug)) { $script:fail++; Write-Host '  FAIL Agent 版本未保存 skills' -ForegroundColor Red }

$run = Call POST "/agents/$($agent.id)/run" @{ input = '用一句话说明这个 Skill 是否生效。' } $sA $a.tokens.access_token $teamIdA 200
$r1 = $run.Data
if ($r1.status -ne 'ok') { $script:fail++; Write-Host "  FAIL 运行状态 $($r1.status) $($r1.error_message)" -ForegroundColor Red }
if (-not $r1.skills -or $r1.skills.Count -ne 1) { $script:fail++; Write-Host '  FAIL 运行结果缺少 skills 快照' -ForegroundColor Red }
elseif (-not $r1.skills[0].injected) { $script:fail++; Write-Host '  FAIL Skill 未被注入' -ForegroundColor Red }
if ($r1.text -notmatch 'SKILL-OK') { $script:fail++; Write-Host "  FAIL 输出未体现 Skill：$($r1.text)" -ForegroundColor Red }
Write-Host ("  tokens={0} latency={1}ms skill={2} v{3}" -f $r1.total_tokens, $r1.latency_ms, $r1.skills[0].slug, $r1.skills[0].version)

Write-Host "== 团队隔离 =="
$cross = (Call GET "/skills/$skillId" $null $sB $b.tokens.access_token $teamIdB 404).Data
if ($cross.error.code -ne 'SKILL_NOT_FOUND') { $script:fail++; Write-Host '  FAIL 跨团队应返回 SKILL_NOT_FOUND' -ForegroundColor Red }
$own = (Call POST '/skills' @{ content = $v1Doc } $sB $b.tokens.access_token $teamIdB 201).Data
if ($own.slug -ne $slug) { $script:fail++; Write-Host '  FAIL 另一团队可独立使用同名 slug' -ForegroundColor Red }

Write-Host ""
if ($script:fail -gt 0) {
    Write-Host "Skill 自检有 $($script:fail) 项失败" -ForegroundColor Red
    exit 1
}
Write-Host "Skill 自检通过：SKILL.md 解析/不可变版本/冲突检测/启停/预览/绑定/注入执行/团队隔离" -ForegroundColor Green
Write-Host ("（临时账号 {0}，团队 {1}，Skill {2}）" -f $emailA, $teamIdA, $slug)
