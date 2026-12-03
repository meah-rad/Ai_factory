#requires -Version 5.1
<#
    工作区自检（Day 5 验收）。

    只断言语义：
      - 初始化幂等：目录 + git 仓库 + .gitignore + 首个提交
      - 文件读写：写进去能读出来，大小与内容一致
      - 路径防护：`..`、工作区外的绝对路径一律 400 WORKSPACE_PATH_ESCAPE
      - 大小上限：超过上限 413 WORKSPACE_FILE_TOO_LARGE
      - Git：status 脏 → commit 得到 40 位 sha → 再 commit 无可提交 422 → log 命中
      - 沙箱：白名单命令能跑（git status）、shell 与 git push 被拒 403、读 /etc 被拒 400
      - 跨团队一律 404；归档项目只读 409
      - member 可以写文件；删除文件 204 后读 404

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-workspace.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-ws-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

$script:failures = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    # PS 5.1 传带引号字符串给原生 exe 会吃掉内层引号，JSON 一律写文件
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

# 1. 账号与团队
$r = Req 'POST' '/auth/register' @{ email = "ws-a-$suffix@example.com"; password = $password; display_name = 'WS A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "ws-b-$suffix@example.com"; password = $password; display_name = 'WS B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "WS Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' '/teams' @{ name = "WS Other $suffix" } $authA
Expect '建第二个团队' $r.code 201 ''
$otherTeamId = $r.body.id

$r = Req 'POST' "/teams/$teamId/members" @{ email = "ws-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

# 2. 项目 + 工作区初始化
$r = Req 'POST' '/projects' @{ name = '工作区项目'; description = 'Day 5 自检'; locale = 'zh-CN'; requirement = '生成一个 hello 程序' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''
Expect '工作区已初始化' ([string]$r.body.initialized) 'True' ''
Expect '初始分支' ([string]$r.body.branch) 'main' ''
if ([string]$r.body.head -notmatch '^[0-9a-f]{40}$') { Fail "首个提交缺失：$($r.body.head)" }

$r = Req 'GET' "/projects/$projectId/workspace" $null $authA
Expect '读取工作区信息' $r.code 200 ''

$r = Req 'GET' "/projects/$projectId/workspace/tree" $null $authA
Expect '目录树' $r.code 200 ''
if (@($r.body.entries | Where-Object { $_.name -eq '.gitignore' }).Count -ne 1) { Fail '目录树里没有 .gitignore' }

# 3. 写 / 读 / 树
$content = "print('hello')`n"
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'src/main.py'; content = $content } $authA
Expect '写文件' $r.code 200 ''
Expect '写入字节数' ([int]$r.body.size) 15 ''

$r = Req 'GET' "/projects/$projectId/workspace/file?path=src/main.py" $null $authA
Expect '读文件' $r.code 200 ''
if ([string]$r.body.content -ne $content) { Fail '读回的内容与写入不一致' }

$r = Req 'GET' "/projects/$projectId/workspace/tree?path=src" $null $authA
Expect '子目录树' $r.code 200 ''
if (@($r.body.entries | Where-Object { $_.name -eq 'main.py' }).Count -ne 1) { Fail '子目录树里没有 main.py' }

# 4. 路径防护
$r = Req 'GET' "/projects/$projectId/workspace/file?path=../secret.txt" $null $authA
Expect '越界相对路径' $r.code 400 ''
Expect '越界相对路径错误码' (ErrCode $r) 'WORKSPACE_PATH_ESCAPE' ''

$r = Req 'GET' "/projects/$projectId/workspace/file?path=/etc/passwd" $null $authA
Expect '越界绝对路径' $r.code 400 ''
Expect '越界绝对路径错误码' (ErrCode $r) 'WORKSPACE_PATH_ESCAPE' ''

$r = Req 'GET' "/projects/$projectId/workspace/file?path=.git/config" $null $authA
Expect '.git 内部文件' $r.code 400 ''
Expect '.git 内部文件错误码' (ErrCode $r) 'WORKSPACE_PATH_ESCAPE' ''

$r = Req 'GET' "/projects/$projectId/workspace/file?path=missing.txt" $null $authA
Expect '不存在的文件' $r.code 404 ''
Expect '不存在的文件错误码' (ErrCode $r) 'WORKSPACE_FILE_NOT_FOUND' ''

# 5. 大小上限（service 按字节判断，应 413）
$big = 'x' * 2500000
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'big.txt'; content = $big } $authA
Expect '超限写入' $r.code 413 ''
Expect '超限写入错误码' (ErrCode $r) 'WORKSPACE_FILE_TOO_LARGE' ''

# 6. Git：status → commit → 重复 commit → log
$r = Req 'GET' "/projects/$projectId/workspace/git/status" $null $authA
Expect 'git status' $r.code 200 ''
Expect '工作区应为脏' ([string]$r.body.dirty) 'True' ''

$r = Req 'POST' "/projects/$projectId/workspace/git/commit" @{ message = 'feat: add src/main.py' } $authA
Expect '提交' $r.code 200 ''
$commitSha = [string]$r.body.sha
if ($commitSha -notmatch '^[0-9a-f]{40}$') { Fail "提交 sha 非法：$commitSha" }
if ([int]$r.body.files_changed -lt 1) { Fail '提交的文件数应 >= 1' }

$r = Req 'POST' "/projects/$projectId/workspace/git/commit" @{ message = 'again' } $authA
Expect '无变更再提交' $r.code 422 ''
Expect '无变更再提交错误码' (ErrCode $r) 'VALIDATION_FAILED' ''

$r = Req 'GET' "/projects/$projectId/workspace/git/log" $null $authA
Expect 'git log' $r.code 200 ''
if (@($r.body.entries).Count -lt 2) { Fail 'git log 应至少有 2 条（初始化 + 本次）' }
if ([string](@($r.body.entries)[0].sha) -ne $commitSha) { Fail 'git log 首条应为最新提交' }

# 7. 沙箱命令
$r = Req 'POST' "/projects/$projectId/workspace/exec" @{ argv = @('git', 'status', '--porcelain') } $authA
Expect '沙箱 git status' $r.code 200 ''
Expect '沙箱 git status 退出码' ([int]$r.body.exit_code) 0 ''

$r = Req 'POST' "/projects/$projectId/workspace/exec" @{ argv = @('sh', '-c', 'id') } $authA
Expect 'shell 被拒' $r.code 403 ''
Expect 'shell 被拒错误码' (ErrCode $r) 'WORKSPACE_COMMAND_DENIED' ''

$r = Req 'POST' "/projects/$projectId/workspace/exec" @{ argv = @('git', 'push') } $authA
Expect 'git push 被拒' $r.code 403 ''
Expect 'git push 被拒错误码' (ErrCode $r) 'WORKSPACE_COMMAND_DENIED' ''

$r = Req 'POST' "/projects/$projectId/workspace/exec" @{ argv = @('cat', '/etc/passwd') } $authA
Expect '读 /etc 被拒' $r.code 400 ''
Expect '读 /etc 被拒错误码' (ErrCode $r) 'WORKSPACE_PATH_ESCAPE' ''

$r = Req 'POST' "/projects/$projectId/workspace/exec" @{ argv = @('git', '-c', 'core.pager=sh', 'log') } $authA
Expect 'git -c 被拒' $r.code 403 ''

# 8. member 可以写；跨团队 404
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'notes/todo.md'; content = "# todo`n" } $authB
Expect 'member 写文件' $r.code 200 ''

$r = Req 'GET' "/projects/$projectId/workspace" $null @{ Authorization = $authA.Authorization; 'X-Team-Id' = $otherTeamId }
Expect '跨团队工作区' $r.code 404 ''
Expect '跨团队工作区错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''

# 9. 归档后只读；恢复后可用
$r = Req 'PATCH' "/projects/$projectId" @{ status = 'archived' } $authA
Expect '归档项目' $r.code 200 ''

$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'src/main.py'; content = 'print(1)' } $authA
Expect '归档后写文件' $r.code 409 ''
Expect '归档后写文件错误码' (ErrCode $r) 'PROJECT_ARCHIVED' ''

$r = Req 'PATCH' "/projects/$projectId" @{ status = 'active' } $authA
Expect '恢复项目' $r.code 200 ''

# 10. 删除文件
$r = Req 'DELETE' "/projects/$projectId/workspace/file?path=notes/todo.md" $null $authA
Expect '删除文件' $r.code 204 ''

$r = Req 'GET' "/projects/$projectId/workspace/file?path=notes/todo.md" $null $authA
Expect '删除后读取' $r.code 404 ''

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

if ($script:failures.Count -gt 0) {
    Write-Host ''
    foreach ($f in $script:failures) { Write-Host "  ✗ $f" -ForegroundColor Red }
    Write-Host ''
    Write-Host "工作区自检失败：$($script:failures.Count) 项" -ForegroundColor Red
    exit 1
}

Write-Host '工作区自检通过：初始化/读写/路径防护/大小上限/Git/沙箱白名单/跨团队隔离/归档只读' -ForegroundColor Green
exit 0
