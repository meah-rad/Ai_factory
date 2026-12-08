#requires -Version 5.1
<#
    Day 26 自检：审计日志 + 路径逃逸 + 容器隔离红线。
    - 审计：登录/建项目留痕，viewer 读 403，响应不含明文密钥
    - 路径：../ 与 Windows 盘符被 400 WORKSPACE_PATH_ESCAPE
    - 容器：部署容器 cap-drop ALL + no-new-privileges
    - 沙箱：无 docker.sock、CapDrop ALL、rootfs 只读
    用法：powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day26.ps1
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d26-' + [guid]::NewGuid().ToString('N'))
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

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$ownerEmail = "d26-$suffix@example.com"
$r = Req 'POST' '/auth/register' @{ email = $ownerEmail; password = 'Check-It-123'; display_name = 'D26 Owner'; locale = 'zh-CN' }
Expect '注册' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D26 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$auth['X-Team-Id'] = $r.body.id

# 显式登录一次，确保 auth.login 被记录
$r = Req 'POST' '/auth/login' @{ email = $ownerEmail; password = 'Check-It-123' }
Expect '登录' $r.code 200 ''

$r = Req 'POST' '/projects' @{ name = "D26 Project $suffix" } $auth
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
$slug = $r.body.slug

$r = Req 'GET' '/audit-logs?since_hours=1&limit=100' $null $auth
Expect '审计列表' $r.code 200 ''
$actions = @($r.body.items | ForEach-Object { $_.action })
if ($actions -notcontains 'project.create') { Fail "审计缺少 project.create：$($actions -join ',')" }
if ($actions -notcontains 'auth.login') { Fail "审计缺少 auth.login：$($actions -join ',')" }
if ($r.body.total -lt 2) { Fail "审计 total 过小：$($r.body.total)" }
$rawAudit = $r.body | ConvertTo-Json -Compress -Depth 8
if ($rawAudit -match 'Check-It-123' -or $rawAudit -match 'password') { Fail '审计响应包含密码字段' }

# viewer 不能读审计
$v = Req 'POST' '/auth/register' @{ email = "d26v-$suffix@example.com"; password = 'Check-It-123'; display_name = 'D26 Viewer'; locale = 'zh-CN' }
$va = @{ Authorization = "Bearer $($v.body.tokens.access_token)" }
$r = Req 'POST' "/teams/$($auth['X-Team-Id'])/members" @{ email = "d26v-$suffix@example.com"; role = 'viewer' } $auth
Expect '加 viewer' $r.code 201 ''
$va['X-Team-Id'] = $auth['X-Team-Id']
$r = Req 'GET' '/audit-logs' $null $va
Expect 'viewer 读审计' $r.code 403 ''

# 工作区路径逃逸
$r = Req 'POST' "/projects/$projectId/workspace" $null $auth
Expect '建工作区' $r.code 201 ''
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = '../escape.txt'; content = 'x' } $auth
Expect '路径 .. 拒绝' $r.code 400 ''
if ($r.body.error.code -ne 'WORKSPACE_PATH_ESCAPE') { Fail "路径错误码：$($r.body.error.code)" }
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'C:\Windows\win.ini'; content = 'x' } $auth
Expect '盘符拒绝' $r.code 400 ''

# 沙箱红线
$sandbox = & docker inspect aif-sandbox --format '{{json .HostConfig.CapDrop}}|{{.HostConfig.ReadonlyRootfs}}|{{json .Mounts}}' 2>&1
if ($sandbox -notmatch 'ALL') { Fail "沙箱未 cap-drop ALL：$sandbox" }
if ($sandbox -notmatch 'true') { Fail "沙箱 rootfs 非只读：$sandbox" }
if ($sandbox -match 'docker\.sock') { Fail '沙箱挂载了 docker.sock' }

# 真实部署一个零依赖应用，验证容器加固
$app = @'
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<h1>Day26 secure</h1>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass
HTTPServer(("0.0.0.0", 8080), H).serve_forever()
'@
foreach ($f in @(
    @{ path = 'app.py'; content = $app },
    @{ path = 'requirements.txt'; content = '# stdlib only' }
)) {
    $r = Req 'PUT' "/projects/$projectId/workspace/file" $f $auth
    Expect "写 $($f.path)" $r.code 200 ''
}
$r = Req 'POST' "/projects/$projectId/builds" $null $auth
Expect '构建' $r.code 202 ''
$buildId = $r.body.id
$build = $null
for ($i = 0; $i -lt 90; $i++) {
    Start-Sleep -Seconds 2
    $b = Req 'GET' "/builds/$buildId" $null $auth
    if ($b.body.status -in @('succeeded', 'failed')) { $build = $b.body; break }
}
if (-not $build) { Fail '构建超时' } elseif ($build.status -ne 'succeeded') { Fail "构建失败：$($build.error_code)" }

$dep = $null
if ($build -and $build.status -eq 'succeeded') {
    $r = Req 'PUT' "/projects/$projectId/deploy-target" @{ kind = 'traefik' } $auth
    Expect '部署目标' $r.code 200 ''
    $r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $buildId } $auth
    Expect '部署' $r.code 202 ''
    $depId = $r.body.id
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 2
        $d = Req 'GET' "/deployments/$depId" $null $auth
        if ($d.body.status -in @('deployed', 'failed')) { $dep = $d.body; break }
    }
    if ($dep -and $dep.status -eq 'deployed') {
        $name = $dep.container_name
        $hard = & docker inspect $name --format '{{json .HostConfig.CapDrop}}|{{json .HostConfig.SecurityOpt}}' 2>&1
        if ($hard -notmatch 'ALL') { Fail "应用未 cap-drop ALL：$hard" }
        if ($hard -notmatch 'no-new-privileges') { Fail "应用缺 no-new-privileges：$hard" }
        & docker rm -f $name 2>&1 | Out-Null
        & docker run --rm -v aif-traefik-dynamic:/d alpine sh -c "rm -f /d/$name.yml /d/$name.yml.off" 2>&1 | Out-Null
    } else {
        Fail "部署未成功：$($dep.status) $($dep.error_code)"
    }
}

Write-Host ""
if ($script:failures.Count -gt 0) {
    Write-Host "Day26 自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}
Write-Host "Day26 自检通过：审计日志 / 路径逃逸 / 容器隔离红线" -ForegroundColor Green
exit 0
