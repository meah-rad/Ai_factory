#requires -Version 5.1
<#
    Day 22 自检：M10 模板中心。
    列表/详情 → 用模板创建项目并写入 8 个文件 → 构建 → 部署 → 页面/健康检查
    → aif_sid cookie 与 beacon → 复制成团队模板 → 套用到空项目 → 负例。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day22.ps1
     退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d22-' + [guid]::NewGuid().ToString('N'))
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
$r = Req 'POST' '/auth/register' @{ email = "d22-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D22 Owner'; locale = 'zh-CN' }
Expect '注册' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D22 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$auth['X-Team-Id'] = $r.body.id

$r = Req 'GET' '/templates' $null $auth
Expect '模板列表' $r.code 200 ''
$builtins = @($r.body | Where-Object { $_.is_builtin })
Expect '内置模板数量' $builtins.Count 3 ''
foreach ($key in @('crud-admin','data-insight','internal-tool')) {
    if (-not ($r.body | Where-Object { $_.key -eq $key })) { Fail "缺少内置模板 $key" }
}
Write-Host ("  templates={0} builtins={1}" -f @($r.body).Count, $builtins.Count)

$r = Req 'GET' '/templates/crud-admin' $null $auth
Expect '模板详情' $r.code 200 ''
Expect '模板文件数' @($r.body.files).Count 8 ''
if (-not ($r.body.files | Where-Object { $_.path -eq 'app.py' })) { Fail '详情缺少 app.py' }

$r = Req 'GET' '/templates/not-a-template' $null $auth
Expect '未知模板 404' $r.code 404 ''
Expect '未知模板错误码' $r.body.error.code 'TEMPLATE_NOT_FOUND' ''

$name = "D22 CRUD $suffix"
$r = Req 'POST' '/templates/crud-admin/instantiate' @{
    name = $name; description = 'Day22 template check'; locale = 'zh-CN'; locales = @('zh-CN')
    requirement = '做一个客户管理后台，至少能新增客户。'
} $auth
Expect '实例化模板' $r.code 201 ''
$projectId = $r.body.project_id
$slug = $r.body.project_slug
Expect '写入文件数' $r.body.files_written 8 ''
if (-not $r.body.head) { Fail '实例化后没有 Git 提交' }
Write-Host ("  project={0} files={1} head={2}" -f $slug, $r.body.files_written, $r.body.head)

$r = Req 'GET' "/projects/$projectId/workspace/tree" $null $auth
Expect '工作区树' $r.code 200 ''
foreach ($path in @('app.py','requirements.txt','i18n/vi.json','tests/test_app.py')) {
    if (-not ($r.body.entries | Where-Object { $_.path -eq $path })) { Fail "工作区缺少 $path" }
}
$r = Req 'GET' "/projects/$projectId" $null $auth
Expect '项目可读' $r.code 200 ''

$r = Req 'POST' "/projects/$projectId/builds" $null $auth
Expect '开始构建' $r.code 202 ''
$build = WaitBuild $r.body.id $auth
if (-not $build) { throw '构建未完成' }

$r = Req 'PUT' "/projects/$projectId/deploy-target" @{ kind = 'traefik'; env = @{} } $auth
Expect '部署目标' $r.code 200 ''
$hostName = $r.body.app_host
$r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $build.id; image_ref = $build.image_ref } $auth
Expect '开始部署' $r.code 202 ''
$dep = WaitDeploy $r.body.id $auth
if (-not $dep) { throw '部署未完成' }
Write-Host ("  build={0} deploy={1} port={2} host={3}" -f $build.id, $dep.id, $dep.port, $hostName)

$headers = & curl.exe -s -D - -o (Join-Path $tmp 'app.html') "http://localhost:$($dep.port)/" 2>&1
$html = Get-Content (Join-Path $tmp 'app.html') -Raw -Encoding UTF8
if ($html -notmatch '客户管理后台') { Fail '模板页面没有渲染中文标题' }
if (($headers -join "`n") -notmatch 'aif_sid=') { Fail '模板页面没有种 aif_sid cookie' }
$sid = ([regex]::Match(($headers -join "`n"), 'aif_sid=([0-9a-fA-F-]{36})')).Groups[1].Value
if (-not $sid) { Fail '无法从响应中取出 aif_sid' }
else {
    $code = [int](& curl.exe -s -o (Join-Path $tmp 'beacon.json') -w '%{http_code}' -X POST -H 'Content-Type: application/json' -H "Cookie: aif_sid=$sid" --data '{}' "http://localhost:$($dep.port)/api/beacon")
    if ($code -ne 204 -and $code -ne 200) { Fail "beacon 返回 $code" }
    Write-Host ("  page ok, sid={0}, beacon={1}" -f $sid.Substring(0,8), $code)
}

$r = Req 'POST' '/templates/crud-admin/copy' @{} $auth
Expect '复制模板' $r.code 201 ''
$copyKey = $r.body.key
if ($copyKey -eq 'crud-admin') { Fail '复制的团队模板不应与内置 key 冲突' }
$r = Req 'GET' '/templates' $null $auth
if (-not ($r.body | Where-Object { $_.key -eq $copyKey -and -not $_.is_builtin })) { Fail '团队模板未出现在列表' }
Write-Host "  copy key=$copyKey"

$r = Req 'POST' '/projects' @{ name = "D22 Empty $suffix"; description = 'empty for initialize' } $auth
Expect '建空项目' $r.code 201 ''
$emptyId = $r.body.id
$r = Req 'POST' '/templates/internal-tool/initialize' @{ project_id = $emptyId } $auth
Expect '套用模板' $r.code 200 ''
Expect '套用文件数' $r.body.files_written 8 ''
$r = Req 'POST' '/templates/internal-tool/initialize' @{ project_id = $emptyId } $auth
Expect '重复套用应 422' $r.code 422 ''
Expect '重复套用错误码' $r.body.error.code 'VALIDATION_FAILED' ''

$r = Req 'POST' '/templates/crud-admin/instantiate' @{ name = '   ' } $auth
Expect '空名称 422' $r.code 422 ''

# 清理：容器/路由/项目/团队
foreach ($projId in @($projectId, $emptyId)) {
    Req 'DELETE' "/projects/$projId" $null $auth | Out-Null
}
& docker ps -a --filter "name=aif-app-$slug" --format '{{.Names}}' | ForEach-Object { & docker rm -f $_ | Out-Null }
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

Write-Host ""
if ($script:failures.Count -gt 0) {
    $script:failures | ForEach-Object { Write-Host "  FAIL $_" -ForegroundColor Red }
    Write-Host "Day22 自检失败（$($script:failures.Count) 项）" -ForegroundColor Red
    exit 1
}
Write-Host "Day22 自检通过" -ForegroundColor Green
exit 0