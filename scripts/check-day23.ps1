#requires -Version 5.1
<#
    Day 23 自检：M10 应用市场。
    模板实例化 → 构建 → 部署 → 上架 → 列表/搜索/详情计数 → 修改
    → 复制安装 → 下架/重新上架 → 私有条目可见性 → 清理。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day23.ps1
     退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d23-' + [guid]::NewGuid().ToString('N'))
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
function WaitBuild($id, $auth) {
    for ($i = 0; $i -lt 120; $i++) {
        Start-Sleep -Seconds 2
        $r = Req 'GET' "/builds/$id" $null $auth
        if ($r.body.status -eq 'succeeded') { return $r.body }
        if ($r.body.status -eq 'failed') { Fail "构建失败：$($r.body.error_message)"; return $r.body }
    }
    Fail '构建超时'; return $null
}
function WaitDeploy($id, $auth) {
    for ($i = 0; $i -lt 90; $i++) {
        Start-Sleep -Seconds 2
        $r = Req 'GET' "/deployments/$id" $null $auth
        if ($r.body.status -eq 'deployed') { return $r.body }
        if ($r.body.status -eq 'failed') { Fail "部署失败：$($r.body.error_message)"; return $r.body }
    }
    Fail '部署超时'; return $null
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$r = Req 'POST' '/auth/register' @{ email = "d23-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D23 Owner'; locale = 'zh-CN' }
Expect '注册 owner' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D23 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$auth['X-Team-Id'] = $teamId

$r = Req 'POST' '/auth/register' @{ email = "d23b-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D23 Member'; locale = 'zh-CN' }
Expect '注册 member' $r.code 201 ''
$auth2 = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' "/teams/$teamId/members" @{ email = "d23b-$suffix@example.com"; role = 'member' } $auth
Expect '邀请 member' $r.code 201 ''
$auth2['X-Team-Id'] = $teamId

$name = "D23 Market $suffix"
$r = Req 'POST' '/templates/crud-admin/instantiate' @{
    name = $name; description = 'Day23 market check'; locale = 'zh-CN'; locales = @('zh-CN')
    requirement = '做一个客户管理后台，至少能新增客户。'
} $auth
Expect '实例化模板' $r.code 201 ''
$projectId = $r.body.project_id
$slug = $r.body.project_slug
Write-Host ("  project={0} files={1}" -f $slug, $r.body.files_written)

$r = Req 'POST' "/projects/$projectId/builds" $null $auth
Expect '开始构建' $r.code 202 ''
$build = WaitBuild $r.body.id $auth
if (-not $build) { throw '构建未完成' }

$r = Req 'PUT' "/projects/$projectId/deploy-target" @{ kind = 'port'; env = @{} } $auth
Expect '部署目标' $r.code 200 ''
$r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $build.id; image_ref = $build.image_ref } $auth
Expect '开始部署' $r.code 202 ''
$dep = WaitDeploy $r.body.id $auth
if (-not $dep) { throw '部署未完成' }
Write-Host ("  build={0} deploy={1} port={2}" -f $build.id, $dep.id, $dep.port)

$title = "客户管理 $suffix"
$r = Req 'POST' '/market/apps' @{
    project_id = $projectId
    title_i18n = @{ 'zh-CN' = $title }
    summary_i18n = @{ 'zh-CN' = '给销售团队用的客户台账，支持新增和删除。' }
    visibility = 'team'
} $auth
Expect '上架' $r.code 201 ''
$appId = $r.body.id
Expect '上架带部署' $r.body.deployment_id $dep.id ''
if (-not $r.body.url) { Fail '上架条目没有 url' }
Write-Host ("  app={0} title={1}" -f $appId, $title)

$r = Req 'GET' '/market/apps' $null $auth
Expect '市场列表' $r.code 200 ''
if (-not (@($r.body.items) | Where-Object { $_.id -eq $appId })) { Fail '上架条目不在市场列表' }
$r = Req 'GET' ("/market/apps?q=" + [uri]::EscapeDataString($suffix)) $null $auth
Expect '搜索命中' $r.code 200 ''
Expect '搜索条数' @($r.body.items).Count 1 ''
$r = Req 'GET' '/market/apps?q=no-such-app-xyz' $null $auth
Expect '搜索无结果' @($r.body.items).Count 0 ''

$r = Req 'GET' "/market/apps/$appId" $null $auth
Expect '应用详情' $r.code 200 ''
if ([int]$r.body.view_count -lt 1) { Fail '查看详情没有累加 view_count' }

$r = Req 'PATCH' "/market/apps/$appId" @{ title_i18n = @{ 'zh-CN' = "$title v2" } } $auth
Expect '修改标题' $r.code 200 ''
Expect '标题已更新' $r.body.title_i18n.'zh-CN' "$title v2" ''

$r = Req 'POST' "/market/apps/$appId/clone" @{ name = "复制的客户台账 $suffix" } $auth
Expect '复制安装' $r.code 201 ''
$cloneId = $r.body.project_id
$cloneFiles = $r.body.files_copied
if ([int]$r.body.files_copied -lt 1) { Fail '复制没有写入文件' }
$r = Req 'GET' "/market/apps/$appId" $null $auth
if ([int]$r.body.install_count -lt 1) { Fail '复制没有累加 install_count' }
Write-Host ("  clone project={0} files={1}" -f $r.body.project_slug, $cloneFiles)

$r = Req 'POST' "/market/apps/$appId/delist" $null $auth
Expect '下架' $r.code 200 ''
Expect '下架状态' $r.body.is_active $false ''
$r = Req 'GET' '/market/apps' $null $auth
if (@($r.body.items) | Where-Object { $_.id -eq $appId }) { Fail '下架后仍出现在默认列表' }
$r = Req 'GET' '/market/apps?include_inactive=true' $null $auth
if (-not (@($r.body.items) | Where-Object { $_.id -eq $appId })) { Fail 'include_inactive 看不到已下架条目' }
$r = Req 'POST' "/market/apps/$appId/relist" $null $auth
Expect '重新上架' $r.code 200 ''
Expect '重新上架状态' $r.body.is_active $true ''

$r = Req 'PATCH' "/market/apps/$appId" @{ visibility = 'private' } $auth
Expect '改为私有' $r.code 200 ''
$r = Req 'GET' "/market/apps/$appId" $null $auth2
Expect '私有条目他人不可见' $r.code 404 ''
Expect '私有条目错误码' $r.body.error.code 'MARKET_APP_NOT_FOUND' ''
$r = Req 'GET' '/market/apps' $null $auth2
if (@($r.body.items) | Where-Object { $_.id -eq $appId }) { Fail '私有条目出现在他人市场列表' }
$r = Req 'PATCH' "/market/apps/$appId" @{ visibility = 'team' } $auth
Expect '恢复团队可见' $r.code 200 ''
$r = Req 'GET' "/market/apps/$appId" $null $auth2
Expect '团队条目他人可见' $r.code 200 ''

$r = Req 'POST' "/deployments/$($dep.id)/stop" $null $auth
Expect '停止部署' $r.code 200 ''
$r = Req 'DELETE' "/projects/$cloneId" $null $auth
Expect '删除复制项目' $r.code 204 ''
$r = Req 'DELETE' "/projects/$projectId" $null $auth
Expect '删除源项目' $r.code 204 ''

Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "Day23 自检失败（$($script:failures.Count) 项）：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host 'Day23 自检通过' -ForegroundColor Green
exit 0
