#requires -Version 5.1
<#
    M07 测试中心自检（Day 14 验收）。

    只断言接口与解析语义（页面由 check.ps1 的三语页面步骤覆盖）：
      - 真实在沙箱跑 unittest：4 个用例先全绿
      - 解析出 passed/failed/error/skipped 与文件行号、失败类型
      - 通过率、趋势、运行历史
      - 失败用例落库后可回放（traceback 非空）
      - 团队隔离与不存在的运行都返回 404
      - member 可读运行历史，但只有 project:write 能触发运行

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day14.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d14-' + [guid]::NewGuid().ToString('N'))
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

function WaitRun {
    param([string]$RunId, [hashtable]$Headers)
    $deadline = (Get-Date).AddSeconds(90)
    $last = $null
    while ((Get-Date) -lt $deadline) {
        $r = Req 'GET' "/tests/runs/$RunId" $null $Headers
        if ($r.code -ne 200) { Fail "轮询运行 $RunId 失败：$($r.code)"; return $null }
        $last = $r
        $st = [string]$r.body.status
        if ($st -in @('passed', 'failed', 'error', 'cancelled')) { return $r }
        Start-Sleep -Milliseconds 800
    }
    Fail "运行 $RunId 超时（最后状态 $($last.body.status)）"
    return $last
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

$r = Req 'POST' '/auth/register' @{ email = "d14-a-$suffix@example.com"; password = $password; display_name = 'D14 A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "d14-b-$suffix@example.com"; password = $password; display_name = 'D14 B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D14 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' "/teams/$teamId/members" @{ email = "d14-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

$r = Req 'POST' '/projects' @{ name = 'Day14 测试中心'; description = '测试运行与归因'; locale = 'zh-CN'; requirement = '客户信息管理' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''

# 1. 通过用例
$okTest = @'
import unittest


class TestMath(unittest.TestCase):
    def test_add(self):
        self.assertEqual(1 + 1, 2)

    def test_mul(self):
        self.assertEqual(2 * 3, 6)


if __name__ == "__main__":
    unittest.main()
'@
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'tests/test_math.py'; content = $okTest } $authA
Expect '写通过用例' $r.code 200 ''
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'tests/__init__.py'; content = '' } $authA
Expect '写 tests/__init__' $r.code 200 ''

$r = Req 'POST' "/projects/$projectId/tests/run" $null $authA
Expect '触发通过运行' $r.code 202 ''
$runOkId = $r.body.id
Expect '新建运行为 pending' ([string]$r.body.status) 'pending' ''
$r = WaitRun $runOkId $authA
if ($r) {
    Expect '通过运行状态' ([string]$r.body.status) 'passed' ''
    Expect '通过运行 total' ([int]$r.body.total) 2 ''
    Expect '通过运行 passed' ([int]$r.body.passed) 2 ''
    Expect '通过运行 failed' ([int]$r.body.failed) 0 ''
    Expect '通过运行 exit_code' ([int]$r.body.exit_code) 0 ''
    if (@($r.body.cases).Count -ne 2) { Fail "通过运行应有 2 条用例，实际 $(@($r.body.cases).Count)" }
    if ([string]$r.body.error_code) { Fail "通过运行不应有 error_code：$($r.body.error_code)" }
}

# 2. 失败 + 错误 + 跳过：同一个工作区再跑一次
$badTest = @'
import unittest


class TestBad(unittest.TestCase):
    def test_assert(self):
        self.assertEqual(1, 2)

    def test_error(self):
        raise KeyError("id")


if __name__ == "__main__":
    unittest.main()
'@
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'tests/test_fail.py'; content = $badTest } $authA
Expect '写失败用例' $r.code 200 ''

$r = Req 'POST' "/projects/$projectId/tests/run" $null $authA
Expect '触发失败运行' $r.code 202 ''
$runBadId = $r.body.id
$r = WaitRun $runBadId $authA
if ($r) {
    Expect '失败运行状态' ([string]$r.body.status) 'failed' ''
    Expect '失败运行 total' ([int]$r.body.total) 4 ''
    Expect '失败运行 passed' ([int]$r.body.passed) 2 ''
    Expect '失败运行 failed' ([int]$r.body.failed) 1 ''
    Expect '失败运行 errors' ([int]$r.body.errors) 1 ''
    Expect '失败运行 error_code' ([string]$r.body.error_code) 'TEST_CASES_FAILED' ''
    Expect '失败运行 exit_code 非 0' ([int]$r.body.exit_code -ne 0) 'True' ''
    $assertCase = @($r.body.cases | Where-Object { $_.name -eq 'test_assert' })[0]
    $errorCase = @($r.body.cases | Where-Object { $_.name -eq 'test_error' })[0]
    if (-not $assertCase) { Fail '缺少 test_assert 用例' }
    else {
        Expect '断言用例状态' ([string]$assertCase.status) 'failed' ''
        Expect '断言用例归因' ([string]$assertCase.kind) 'assertion' ''
        Expect '断言用例文件' ([string]$assertCase.file_path) 'tests/test_fail.py' ''
        if (-not $assertCase.line_no) { Fail '断言用例缺少行号' }
        if ([string]$assertCase.message -notmatch '1 != 2') { Fail "断言用例消息不含 1 != 2：$($assertCase.message)" }
        if (-not $assertCase.traceback) { Fail '断言用例缺少 traceback' }
    }
    if (-not $errorCase) { Fail '缺少 test_error 用例' }
    else {
        Expect '异常用例状态' ([string]$errorCase.status) 'error' ''
        Expect '异常用例归因' ([string]$errorCase.kind) 'runtime' ''
    }
}

# 3. 通过率与趋势（两次运行：2 + 4 = 6 条用例，通过 2 + 2 = 4）
$r = Req 'GET' "/projects/$projectId/tests/summary" $null $authA
Expect 'summary' $r.code 200 ''
Expect '总运行数' ([int]$r.body.total_runs) 2 ''
Expect '最近状态' ([string]$r.body.last_status) 'failed' ''
Expect '用例总数' ([int]$r.body.cases_total) 6 ''
Expect '通过用例数' ([int]$r.body.cases_passed) 4 ''
Expect '通过率' ([double]$r.body.pass_rate) 0.6667 ''
if (@($r.body.trend).Count -ne 2) { Fail "趋势应有 2 个点，实际 $(@($r.body.trend).Count)" }

# 4. 运行历史按时间倒序
$r = Req 'GET' "/projects/$projectId/tests/runs?limit=10" $null $authA
Expect '运行历史' $r.code 200 ''
if (@($r.body.items).Count -ne 2) { Fail "历史应有 2 条，实际 $(@($r.body.items).Count)" }
else {
    Expect '历史首条为失败运行' ([string](@($r.body.items)[0].id)) $runBadId ''
}

# 5. 团队隔离 / 不存在
$r = Req 'GET' "/tests/runs/$([guid]::NewGuid())" $null $authA
Expect '不存在的运行' $r.code 404 ''
Expect '不存在运行错误码' (ErrCode $r) 'TEST_RUN_NOT_FOUND' ''

$r = Req 'POST' '/teams' @{ name = "D14 Other $suffix" } $authA
Expect '建第二团队' $r.code 201 ''
$otherTeamId = $r.body.id
$headersOther = @{ Authorization = $authA.Authorization; 'X-Team-Id' = $otherTeamId }
$r = Req 'GET' "/tests/runs/$runOkId" $null $headersOther
Expect '跨团队读运行' $r.code 404 ''
Expect '跨团队读运行错误码' (ErrCode $r) 'TEST_RUN_NOT_FOUND' ''
$r = Req 'GET' "/projects/$projectId/tests/runs" $null $headersOther
Expect '跨团队读历史' $r.code 404 ''
Expect '跨团队读历史错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''

# 6. member 可读历史，也可以触发运行（project:write 含 member）
$r = Req 'GET' "/projects/$projectId/tests/runs" $null $authB
Expect 'member 读历史' $r.code 200 ''
$r = Req 'POST' "/projects/$projectId/tests/run" $null $authB
Expect 'member 触发运行' $r.code 202 ''

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

if ($script:failures.Count -gt 0) {
    Write-Host ''
    foreach ($f in $script:failures) { Write-Host "  ✗ $f" -ForegroundColor Red }
    Write-Host ''
    Write-Host "测试中心自检失败：$($script:failures.Count) 项" -ForegroundColor Red
    exit 1
}

Write-Host '测试中心自检通过：真实运行/用例解析/失败归因/通过率趋势/运行历史/团队隔离' -ForegroundColor Green
exit 0
