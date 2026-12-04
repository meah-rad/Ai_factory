#requires -Version 5.1
<#
    M08 构建中心自检（Day 15 验收）。

    真实走一遍：初始化工作区 -> 写 Python 应用 -> 预览 Dockerfile ->
    触发构建 -> builder 真跑 docker build -> 轮询到 succeeded ->
    断言镜像 ID/大小/日志/版本 tag，并检查宿主机上镜像真的存在。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day15.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d15-' + [guid]::NewGuid().ToString('N'))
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

function WaitBuild {
    param([string]$BuildId, [hashtable]$Headers)
    $deadline = (Get-Date).AddMinutes(6)
    $last = $null
    while ((Get-Date) -lt $deadline) {
        $r = Req 'GET' "/builds/$BuildId" $null $Headers
        if ($r.code -ne 200) { Fail "轮询构建 $BuildId 失败：$($r.code)"; return $null }
        $last = $r
        $st = [string]$r.body.status
        if ($st -in @('succeeded', 'failed', 'cancelled')) { return $r }
        Start-Sleep -Milliseconds 1200
    }
    Fail "构建 $BuildId 超时（最后状态 $($last.body.status)）"
    return $last
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

$r = Req 'POST' '/auth/register' @{ email = "d15-a-$suffix@example.com"; password = $password; display_name = 'D15 A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "d15-b-$suffix@example.com"; password = $password; display_name = 'D15 B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D15 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' "/teams/$teamId/members" @{ email = "d15-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

$r = Req 'POST' '/projects' @{ name = 'Day15 构建中心'; description = '真实镜像构建'; locale = 'zh-CN'; requirement = '一个最小的 Python 服务' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
$projectSlug = [string]$r.body.slug
Write-Host "  project=$projectSlug"

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''

$appCode = @"
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"BUILD-OK")


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
"@
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'app.py'; content = $appCode } $authA
Expect '写 app.py' $r.code 200 ''
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'requirements.txt'; content = '# stdlib only' } $authA
Expect '写 requirements.txt' $r.code 200 ''

# ---- Dockerfile 预览：生成式 Python ----
$r = Req 'GET' "/projects/$projectId/builds/dockerfile" $null $authA
Expect 'Dockerfile 预览' $r.code 200 ''
Expect '技术栈' ([string]$r.body.stack) 'python' ''
Expect 'Dockerfile 来源' ([string]$r.body.source) 'generated' ''
$df = [string]$r.body.dockerfile
if ($df -notmatch 'FROM python:3\.12-slim') { Fail 'Dockerfile 缺少 python 基础镜像' }
if ($df -notmatch 'EXPOSE 8080') { Fail 'Dockerfile 缺少 EXPOSE 8080' }
if ($df -notmatch 'CMD \["python", "app\.py"\]') { Fail 'Dockerfile 缺少启动命令' }

# ---- 触发构建 ----
$r = Req 'POST' "/projects/$projectId/builds" $null $authA
Expect '触发构建' $r.code 202 ''
$buildId = $r.body.id
$buildTag = [string]$r.body.tag
Expect '首个版本' ([int]$r.body.version) 1 ''
if ($buildTag -notmatch ":v1$") { Fail "tag 不是 v1：$buildTag" }

$done = WaitBuild $buildId $authA
if ($done) {
    $status = [string]$done.body.status
    if ($status -ne 'succeeded') {
        Write-Host "  构建未成功：status=$status error=$([string]$done.body.error_code)"
        $log = [string]$done.body.build_log
        if ($log) { Write-Host ('  log tail: ' + ($log.Substring([Math]::Max(0, $log.Length - 600)))) }
        Fail "构建未成功（$status）"
        exit 1
    }
    Expect '构建状态' $status 'succeeded' ''
    Expect '构建退出码' ([int]$done.body.exit_code) 0 ''
    if (-not $done.body.image_id) { Fail '缺少 image_id' }
    if ([int64]$done.body.size_bytes -le 0) { Fail '镜像大小应大于 0' }
    if (-not $done.body.build_log) { Fail '缺少构建日志' }
    if (([string]$done.body.build_log) -notmatch 'Successfully tagged|naming to|writing image|exporting layers') {
        Fail '构建日志不像一次真实 docker build'
    }
    Write-Host "  build=$($done.body.tag) size=$($done.body.size_bytes) duration=$($done.body.duration_ms)ms"

    # 宿主机上真的存在这个镜像（脚本运行在宿主机）
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & docker image inspect $buildTag *> $null
    $inspectCode = $LASTEXITCODE
    $ErrorActionPreference = $previous
    if ($inspectCode -ne 0) { Fail "宿主机找不到镜像 $buildTag" } else { Write-Host "  docker image inspect OK" }
}

# ---- 列表 / 详情 / 不存在 ----
$r = Req 'GET' "/projects/$projectId/builds" $null $authA
Expect '构建列表' $r.code 200 ''
if (@($r.body.items).Count -lt 1) { Fail '构建列表为空' }
if (@($r.body.items)[0].id -ne $buildId) { Fail '列表首条不是最新构建' }

$r = Req 'GET' "/builds/$buildId" $null $authB
Expect 'member 读构建详情' $r.code 200 ''

$r = Req 'GET' "/builds/00000000-0000-0000-0000-000000000000" $null $authA
Expect '不存在的构建' $r.code 404 ''
Expect '不存在构建错误码' (ErrCode $r) 'BUILD_NOT_FOUND' ''

# ---- 第二次构建：版本自增 ----
$r = Req 'POST' "/projects/$projectId/builds" $null $authA
Expect '第二次构建' $r.code 202 ''
Expect '第二个版本' ([int]$r.body.version) 2 ''

# ---- 跨团队隔离 ----
$r = Req 'POST' '/teams' @{ name = "D15 Other $suffix" } $authB
Expect '建 B 团队' $r.code 201 ''
$authB['X-Team-Id'] = $r.body.id
$r = Req 'GET' "/builds/$buildId" $null $authB
Expect '跨团队读构建' $r.code 404 ''
Expect '跨团队错误码' (ErrCode $r) 'BUILD_NOT_FOUND' ''
$r = Req 'POST' "/projects/$projectId/builds" $null $authB
Expect '跨团队触发构建' $r.code 404 ''
Expect '跨团队触发错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "构建中心自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host '构建中心自检通过：Dockerfile 生成、真实镜像构建、版本自增、团队隔离。' -ForegroundColor Green
exit 0
