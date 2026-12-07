#requires -Version 5.1
<#
    Day 20 权限自检：团队四级角色 + 项目成员白名单 + 分析两档导出。

    覆盖：
      1. owner/admin/member/viewer 四级团队角色；
      2. viewer 只读、member 可建项目/写 Skill 但不能部署/改模型；
      3. deploy:execute 与 project:write 分离；
      4. analytics:read（viewer 只可 scorecard）与 analytics:export（owner/admin）；
      5. 项目白名单：有成员行后只对名单内用户 + owner/admin 可见；
      6. 项目 viewer/editor 角色只收窄不放大。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day20.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d20-' + [guid]::NewGuid().ToString('N'))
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

function Register([string]$tag, [string]$label) {
    $r = Req 'POST' '/auth/register' @{
        email = "$tag-$suffix@example.com"; password = $password; display_name = $label; locale = 'zh-CN'
    }
    Expect "注册 $label" $r.code 201 ''
    return @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'

$authOwner = Register 'd20-owner' 'D20 Owner'
$authOwner.email = "d20-owner-$suffix@example.com"
$r = Req 'POST' '/teams' @{ name = "D20 Team $suffix" } $authOwner
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authOwner['X-Team-Id'] = $teamId

$authAdmin = Register 'd20-admin' 'D20 Admin'
$authAdmin.email = "d20-admin-$suffix@example.com"
$authMember = Register 'd20-member' 'D20 Member'
$authMember.email = "d20-member-$suffix@example.com"
$authViewer = Register 'd20-viewer' 'D20 Viewer'
$authViewer.email = "d20-viewer-$suffix@example.com"
$authOther = Register 'd20-other' 'D20 Other'

foreach ($pair in @(
    @{ auth = $authAdmin; role = 'admin'; label = 'admin' },
    @{ auth = $authMember; role = 'member'; label = 'member' },
    @{ auth = $authViewer; role = 'viewer'; label = 'viewer' }
)) {
    $r = Req 'POST' "/teams/$teamId/members" @{ email = $pair.auth.email; role = $pair.role } $authOwner
    Expect "邀请 $($pair.label)" $r.code 201 ''
    $pair.auth['X-Team-Id'] = $teamId
}

$r = Req 'POST' '/teams' @{ name = "D20 Other $suffix" } $authOther
Expect '其他团队' $r.code 201 ''
$authOther['X-Team-Id'] = $r.body.id

$authOwner['X-Team-Id'] = $teamId

# ---------- 项目级权限 ----------
$r = Req 'POST' '/projects' @{ name = "D20 P1 $suffix"; description = 'owner project' } $authOwner
Expect 'owner 建项目 P1' $r.code 201 ''
$p1 = $r.body.id

$r = Req 'POST' '/projects' @{ name = "D20 P2 $suffix"; description = 'member project' } $authMember
Expect 'member 建项目 P2' $r.code 201 ''
$p2 = $r.body.id

$r = Req 'POST' '/projects' @{ name = "D20 denied $suffix" } $authViewer
Expect 'viewer 不能建项目' $r.code 403 ''

# ---------- viewer：只读 + 仅 scorecard ----------
$r = Req 'GET' '/projects' $null $authViewer
Expect 'viewer 列项目' $r.code 200 ''
$r = Req 'POST' '/providers' @{
    name = "D20 Viewer Provider $suffix"; kind = 'openai_compatible'
    base_url = 'https://example.invalid/v1'; api_key = 'sk-day20-viewer-key'
    models = @(@{ id = 'demo'; display_name = 'Demo' })
} $authViewer
Expect 'viewer 不能写 Provider' $r.code 403 ''
$r = Req 'POST' '/skills' @{ content = "# demo"; enabled = $true } $authViewer
Expect 'viewer 不能写 Skill' $r.code 403 ''
$r = Req 'PUT' "/projects/$p1/deploy-target" @{
    kind = 'traefik'; host = "d20-viewer-$suffix.apps.localhost"; port = 9191
} $authViewer
Expect 'viewer 不能改部署目标' $r.code 403 ''
$r = Req 'GET' "/projects/$p1/usage" $null $authViewer
Expect 'viewer 不能读明细 usage' $r.code 403 ''
$r = Req 'GET' "/projects/$p1/scorecard" $null $authViewer
Expect 'viewer 可读 scorecard' $r.code 200 ''
$r = Req 'GET' "/projects/$p1/usage/export" $null $authViewer
Expect 'viewer 不能导出 CSV' $r.code 403 ''

# ---------- member：可写项目/Skill，不可部署/模型/导出 ----------
$skillDoc = @"
---
key: d20-skill-$suffix
name: D20 Skill
version: 1.0.0
category: demo
description: day20 permission demo
tags: [demo]
tools: []
---

# Demo

只读演示。
"@
$r = Req 'POST' '/skills' @{ content = $skillDoc; enabled = $true } $authMember
Expect 'member 可写 Skill' $r.code 201 ''
$r = Req 'POST' '/providers' @{
    name = "D20 Member Provider $suffix"; kind = 'openai_compatible'
    base_url = 'https://example.invalid/v1'; api_key = 'sk-day20-member-key'
    models = @(@{ id = 'demo'; display_name = 'Demo' })
} $authMember
Expect 'member 不能写 Provider' $r.code 403 ''
$r = Req 'PUT' "/projects/$p1/deploy-target" @{
    kind = 'traefik'; host = "d20-member-$suffix.apps.localhost"; port = 9192
} $authMember
Expect 'member 不能部署' $r.code 403 ''
$r = Req 'GET' "/projects/$p1/usage" $null $authMember
Expect 'member 可读 usage' $r.code 200 ''
$r = Req 'GET' "/projects/$p1/usage/export" $null $authMember
Expect 'member 不能导出 CSV' $r.code 403 ''

# ---------- admin：模型、部署、导出、成员管理 ----------
$r = Req 'POST' '/providers' @{
    name = "D20 Provider $suffix"; kind = 'openai_compatible'
    base_url = 'https://example.invalid/v1'; api_key = 'sk-day20-check-key'
    models = @(@{ id = 'demo-model'; display_name = 'Demo' })
} $authAdmin
Expect 'admin 可建 Provider' $r.code 201 ''
$r = Req 'PUT' "/projects/$p1/deploy-target" @{
    kind = 'traefik'; host = "d20-admin-$suffix.apps.localhost"; port = 9190
} $authAdmin
Expect 'admin 可设部署目标' $r.code 200 ''
$r = Req 'GET' "/projects/$p1/usage/export" $null $authAdmin
Expect 'admin 可导出 CSV' $r.code 200 ''
$r = Req 'GET' "/projects/$p2/usage/export" $null $authAdmin
Expect 'admin 可导出他人项目 CSV' $r.code 200 ''

# ---------- 项目白名单 ----------
$r = Req 'GET' "/projects/$p2" $null $authMember
Expect '成员创建者可见 P2' $r.code 200 ''

$r = Req 'POST' "/projects/$p2/members" @{ email = $authViewer.email; role = 'viewer' } $authOwner
Expect 'owner 添加项目 viewer' $r.code 201 ''

$r = Req 'GET' "/projects/$p2" $null $authMember
Expect '白名单外成员看不到 P2' $r.code 404 ''
$r = Req 'GET' "/projects/$p2" $null $authViewer
Expect '项目 viewer 可见 P2' $r.code 200 ''
$r = Req 'GET' "/projects/$p2" $null $authOwner
Expect 'owner 始终可见 P2' $r.code 200 ''
$r = Req 'PATCH' "/projects/$p2" @{ description = 'viewer should not edit' } $authViewer
Expect '项目 viewer 不能编辑' $r.code 403 ''
$r = Req 'GET' "/projects/$p2" $null $authOther
Expect '跨团队看不到 P2' $r.code 404 ''

$r = Req 'POST' "/projects/$p2/members" @{ email = $authMember.email; role = 'editor' } $authOwner
Expect 'owner 添加项目 editor' $r.code 201 ''
$r = Req 'GET' "/projects/$p2" $null $authMember
Expect '项目 editor 可见 P2' $r.code 200 ''
$r = Req 'PATCH' "/projects/$p2" @{ description = 'editor update' } $authMember
Expect '项目 editor 可编辑 P2' $r.code 200 ''
$r = Req 'PUT' "/projects/$p2/deploy-target" @{
    kind = 'traefik'; host = "d20-editor-$suffix.apps.localhost"; port = 9193
} $authMember
Expect '项目 editor 仍不能部署' $r.code 403 ''

$r = Req 'GET' "/projects/$p2/members" $null $authOwner
Expect '列出项目成员' $r.code 200 ''
$viewerMember = @($r.body.items) | Where-Object { $_.email -eq $authViewer.email } | Select-Object -First 1
if ($null -eq $viewerMember) {
    Fail '项目成员列表缺少 viewer'
} else {
    $r = Req 'DELETE' "/projects/$p2/members/$($viewerMember.user_id)" $null $authOwner
    Expect '移除项目 viewer' $r.code 204 ''
    $r = Req 'GET' "/projects/$p2" $null $authViewer
    Expect '移除后 viewer 看不到 P2' $r.code 404 ''
}

# ---------- 结束 ----------

Write-Host ''
if ($script:failures.Count -gt 0) {
    Write-Host "Day20 自检有 $($script:failures.Count) 项失败：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host 'Day20 自检通过' -ForegroundColor Green
exit 0
