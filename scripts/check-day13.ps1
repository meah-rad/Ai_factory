#requires -Version 5.1
<#
    工作区可视化 / 编辑 / Diff 自检（Day 13 验收）。

    只断言接口语义（前端页面由 check.ps1 的三语页面步骤覆盖）：
      - 目录树递归返回、路径可用
      - 编辑：PUT 覆盖已有文件后读回新内容
      - Git：提交后修改 → status= M → diff 同时含删除行与新增行
      - 未跟踪文件 diff 合成「new file」
      - 整个工作区 diff、提交后变干净、log 递增
      - 路径防护与团队隔离仍然生效
      - member 可读 diff

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day13.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d13-' + [guid]::NewGuid().ToString('N'))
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

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

$r = Req 'POST' '/auth/register' @{ email = "d13-a-$suffix@example.com"; password = $password; display_name = 'D13 A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "d13-b-$suffix@example.com"; password = $password; display_name = 'D13 B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D13 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' "/teams/$teamId/members" @{ email = "d13-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

$r = Req 'POST' '/projects' @{ name = 'Day13 工作区'; description = '可视化自检'; locale = 'zh-CN'; requirement = '客户信息管理' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''

# 1. 新建 + 提交基线
$v1 = "def hello():`n    return 'v1'`n"
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'src/app.py'; content = $v1 } $authA
Expect '写 v1' $r.code 200 ''
$r = Req 'POST' "/projects/$projectId/workspace/git/commit" @{ message = 'feat: v1' } $authA
Expect '提交 v1' $r.code 200 ''
$baseSha = [string]$r.body.sha

$r = Req 'GET' "/projects/$projectId/workspace/tree" $null $authA
Expect '目录树' $r.code 200 ''
if (@($r.body.entries | Where-Object { $_.path -eq 'src/app.py' }).Count -ne 1) { Fail '目录树缺少 src/app.py' }
if (@($r.body.entries | Where-Object { $_.kind -eq 'dir' -and $_.path -eq 'src' }).Count -ne 1) { Fail '目录树缺少 src 目录' }

# 2. 编辑：覆盖 + 读回
$v2 = "def hello():`n    return 'v2'`n"
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'src/app.py'; content = $v2 } $authA
Expect '编辑保存' $r.code 200 ''
$r = Req 'GET' "/projects/$projectId/workspace/file?path=src/app.py" $null $authA
Expect '读回编辑' $r.code 200 ''
if ([string]$r.body.content -ne $v2) { Fail '编辑后读回内容不一致' }

# 3. status 应显示已修改
$r = Req 'GET' "/projects/$projectId/workspace/git/status" $null $authA
Expect 'status' $r.code 200 ''
Expect 'dirty' ([string]$r.body.dirty) 'True' ''
$entry = @($r.body.entries | Where-Object { $_.path -eq 'src/app.py' })[0]
if (-not $entry) { Fail 'status 缺少 src/app.py' }
elseif ([string]$entry.status -notmatch '^\s?M$') { Fail "status 状态应为 M，实际 [$($entry.status)]" }

# 4. 已提交文件的 diff 同时含删除与新增
$r = Req 'GET' "/projects/$projectId/workspace/git/diff?path=src/app.py" $null $authA
Expect 'diff' $r.code 200 ''
$diff = [string]$r.body.diff
if ($diff -notmatch "(?m)^\-.*'v1'") { Fail 'diff 缺少删除行 -v1' }
if ($diff -notmatch "(?m)^\+.*'v2'") { Fail 'diff 缺少新增行 +v2' }
if ($diff -notmatch '@@') { Fail 'diff 缺少 hunk 头 @@' }

# 5. 未跟踪文件：合成 new file diff
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'README.md'; content = "# demo`n" } $authA
Expect '写未跟踪文件' $r.code 200 ''
$r = Req 'GET' "/projects/$projectId/workspace/git/diff?path=README.md" $null $authA
Expect '未跟踪 diff' $r.code 200 ''
$diff = [string]$r.body.diff
if ($diff -notmatch 'new file mode') { Fail '未跟踪文件应合成 new file diff' }
if ($diff -notmatch '(?m)^\+# demo') { Fail '未跟踪 diff 缺少 + 内容行' }

# 6. 整个工作区 diff
$r = Req 'GET' "/projects/$projectId/workspace/git/diff" $null $authA
Expect '全量 diff' $r.code 200 ''
if ([string]$r.body.diff -notmatch 'src/app.py') { Fail '全量 diff 未包含 src/app.py' }
if ([string]$r.body.diff -notmatch 'README.md') { Fail '全量 diff 未包含 README.md' }

# 7. 提交后变干净、diff 为空、log 递增
$r = Req 'POST' "/projects/$projectId/workspace/git/commit" @{ message = 'feat: v2 + readme' } $authA
Expect '提交变更' $r.code 200 ''
if ([int]$r.body.files_changed -lt 2) { Fail '本次应提交至少 2 个文件' }
$r = Req 'GET' "/projects/$projectId/workspace/git/status" $null $authA
Expect '提交后 status' $r.code 200 ''
Expect '提交后应干净' ([string]$r.body.dirty) 'False' ''
$r = Req 'GET' "/projects/$projectId/workspace/git/diff?path=src/app.py" $null $authA
Expect '提交后 diff' $r.code 200 ''
if ([string]$r.body.diff.Trim()) { Fail '提交后 diff 应为空' }
$r = Req 'GET' "/projects/$projectId/workspace/git/log" $null $authA
Expect 'git log' $r.code 200 ''
if (@($r.body.entries).Count -lt 3) { Fail 'git log 应至少 3 条' }
if ([string](@($r.body.entries)[0].sha) -eq $baseSha) { Fail 'git log 首条不应仍是 v1' }

# 8. 路径防护与团队隔离
$r = Req 'GET' "/projects/$projectId/workspace/git/diff?path=../etc/passwd" $null $authA
Expect 'diff 越界' $r.code 400 ''
Expect 'diff 越界错误码' (ErrCode $r) 'WORKSPACE_PATH_ESCAPE' ''

$r = Req 'POST' '/teams' @{ name = "D13 Other $suffix" } $authA
Expect '建第二团队' $r.code 201 ''
$otherTeamId = $r.body.id
$r = Req 'GET' "/projects/$projectId/workspace/git/diff" $null @{ Authorization = $authA.Authorization; 'X-Team-Id' = $otherTeamId }
Expect '跨团队 diff' $r.code 404 ''
Expect '跨团队 diff 错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''

# 9. member 可读 diff
$r = Req 'GET' "/projects/$projectId/workspace/git/diff" $null $authB
Expect 'member 读 diff' $r.code 200 ''

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

if ($script:failures.Count -gt 0) {
    Write-Host ''
    foreach ($f in $script:failures) { Write-Host "  ✗ $f" -ForegroundColor Red }
    Write-Host ''
    Write-Host "工作区可视化自检失败：$($script:failures.Count) 项" -ForegroundColor Red
    exit 1
}

Write-Host '工作区可视化自检通过：树/编辑/未跟踪 diff/全量 diff/提交后干净/路径防护/团队隔离' -ForegroundColor Green
exit 0
