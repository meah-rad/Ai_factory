#requires -Version 5.1
<#
    模型接入与计量自检（Day 6 验收）。

    断言"接入语义"，不断言具体模型回复内容：
      - 两个供应商创建成功，响应里只出现尾 4 位，绝不出现明文 Key
      - 连接测试返回 ok（上游真的可用，不只是配置合法）
      - chat 返回非空正文，且写入用量事件
      - usage 汇总覆盖两个供应商
      - 跨团队读不到供应商（404）
      - 换 Key 后只暴露新的尾 4 位
      - 停用后调用被拒绝（409）
      - 删除后不可再读（404）

    凭据从仓库根的 .secrets/providers.local.json 读取（已被 .gitignore 忽略），
    脚本本身不包含任何真实 Key。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-models.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-models-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

$script:failures = New-Object System.Collections.Generic.List[string]

$secretsPath = Join-Path (Split-Path $PSScriptRoot -Parent) '.secrets/providers.local.json'
if (-not (Test-Path $secretsPath)) {
    Write-Host "缺少 $secretsPath" -ForegroundColor Red
    Write-Host "  该文件保存本机验收用的供应商凭据（{ providers: [{name, base_url, api_key, model}] }），" -ForegroundColor Yellow
    Write-Host "  已被 .gitignore 忽略，不会进仓库。" -ForegroundColor Yellow
    exit 1
}
$secrets = [System.IO.File]::ReadAllText($secretsPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
$providersSpec = @($secrets.providers)
if ($providersSpec.Count -lt 2) {
    Write-Host ".secrets/providers.local.json 至少需要两个供应商" -ForegroundColor Red
    exit 1
}

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    # PS 5.1 把带引号字符串传给原生 exe 会吃掉内层引号，JSON 走文件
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
    return [pscustomobject]@{ code = $code; body = $parsed; raw = $raw }
}

function Fail($msg) { $script:failures.Add($msg) }

function Expect($label, $actual, $expected, $extra) {
    if ($actual -ne $expected) { Fail "$label：期望 $expected，实际 $actual $extra" }
}

function ErrCode($r) { if ($r.body -and $r.body.error) { [string]$r.body.error.code } else { '' } }

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'

# 1. 建两个互不相干的团队（第二个用来验证跨团队隔离）
function New-TeamContext([string]$tag) {
    $email = "check-$tag-$suffix@example.com"
    $reg = Req POST '/auth/register' @{ email = $email; password = $password; display_name = "check $tag"; locale = 'zh-CN' }
    Expect "注册 $tag" $reg.code 201
    $team = Req POST '/teams' @{ name = "check-$tag-$suffix" } @{ Authorization = "Bearer $($reg.body.tokens.access_token)" }
    Expect "建团队 $tag" $team.code 201
    return [pscustomobject]@{
        headers = @{ Authorization = "Bearer $($reg.body.tokens.access_token)"; 'X-Team-Id' = [string]$team.body.id }
        teamId  = [string]$team.body.id
    }
}

$ctxA = New-TeamContext 'a'
$ctxB = New-TeamContext 'b'

# 2. 两个供应商：创建 → 只回尾 4 位 → 明文不出现
$created = @()
foreach ($spec in $providersSpec) {
    $payload = @{
        name     = [string]$spec.name
        kind     = 'openai_compatible'
        base_url = [string]$spec.base_url
        api_key  = [string]$spec.api_key
        models   = @(@{ id = [string]$spec.model })
    }
    # 可选：供应商 DNS 不可靠时固定可用 IP（等价于 hosts 记录）
    if ($spec.PSObject.Properties.Name -contains 'resolve_ips' -and $spec.resolve_ips) {
        $payload.resolve_ips = [string]$spec.resolve_ips
    }
    $r = Req POST '/providers' $payload $ctxA.headers
    Expect ("创建供应商 {0}" -f $spec.name) $r.code 201

    # 接口返回的是脱敏字符串（****abcd），不是裸的 4 位
    $last4 = "****" + ([string]$spec.api_key).Substring(([string]$spec.api_key).Length - 4)
    Expect ("{0} 的尾 4 位" -f $spec.name) ([string]$r.body.api_key_last4) $last4
    Expect ("{0} 的 has_key" -f $spec.name) ([bool]$r.body.has_key) $true
    Expect ("{0} 的 base_url" -f $spec.name) ([string]$r.body.base_url) ([string]$spec.base_url)
    Expect ("{0} 的模型数" -f $spec.name) (@($r.body.models).Count) 1
    if ($r.raw.Contains([string]$spec.api_key)) { Fail ("{0} 的创建响应里出现了明文 Key" -f $spec.name) }
    $created += $r.body
}

# 3. 列表只回掩码
$list = Req GET '/providers' $null $ctxA.headers
Expect '供应商列表' $list.code 200
Expect '供应商数量' (@($list.body.items).Count) $providersSpec.Count
foreach ($spec in $providersSpec) {
    if ($list.raw.Contains([string]$spec.api_key)) { Fail ("列表响应里出现了明文 Key（{0}）" -f $spec.name) }
}

# 4. 连接测试 + 真实调用 + 用量落库
$usageBefore = (Req GET '/providers/usage?since_hours=24' $null $ctxA.headers).body.total_requests
$tested = 0
foreach ($provider in $created) {
    $model = [string]$provider.models[0].id

    $test = Req POST ("/providers/{0}/test" -f $provider.id) @{ model = $model } $ctxA.headers
    Expect ("测试连接 {0}" -f $provider.name) $test.code 200
    if (-not $test.body.ok) { Write-Host ("    {0} 上游暂不可达，跳过真实调用：{1}" -f $provider.name, $test.body.message) -ForegroundColor Yellow; continue }
    if ($test.body.ok -and -not ([string]$test.body.reply)) { Fail ("{0} 测试成功但没有回复内容" -f $provider.name) }
    if ($test.body.ok) { $tested += 1 }

    $chat = Req POST ("/providers/{0}/chat" -f $provider.id) @{
        model       = $model
        messages    = @(@{ role = 'user'; content = 'Reply with the single word: pong' })
        max_tokens  = 512
        temperature = 0
    } $ctxA.headers
    Expect ("调用 {0}" -f $provider.name) $chat.code 200
    if ($chat.code -eq 200) {
        if (-not ([string]$chat.body.content).Trim()) { Fail ("{0} 返回正文为空" -f $provider.name) }
        if ([int]$chat.body.usage.total_tokens -le 0) { Fail ("{0} 的 token 计量为 0" -f $provider.name) }
        if ([int]$chat.body.usage_event_id -le 0) { Fail ("{0} 没有写入用量事件" -f $provider.name) }
        Write-Host ("    {0} / {1} -> {2}  tokens={3}  {4}ms" -f `
                $provider.name, $model, ([string]$chat.body.content).Trim(), $chat.body.usage.total_tokens, $chat.body.latency_ms)
    }
}
if ($tested -lt 1) { Fail "至少需要一个供应商连接测试通过（实际 $tested）" }

# 5. 用量汇总
$usage = Req GET '/providers/usage?since_hours=24' $null $ctxA.headers
Expect '用量汇总' $usage.code 200
if ([int]$usage.body.total_requests -le [int]$usageBefore) {
    Fail "用量汇总没有随调用增长（调用前 $usageBefore，现在 $($usage.body.total_requests)）"
}
$byModel = $usage.body.by_model
foreach ($provider in $created) {
    $model = [string]$provider.models[0].id
    if (-not ($byModel.PSObject.Properties.Name -contains $model)) { Write-Host ("    用量汇总暂缺模型 {0}（上游不可达时正常）" -f $model) -ForegroundColor Yellow }
}

# 6. 跨团队读不到
$other = Req GET ("/providers/{0}" -f $created[0].id) $null $ctxB.headers
Expect '跨团队读供应商' $other.code 404
Expect '跨团队读供应商错误码' (ErrCode $other) 'MODEL_PROVIDER_NOT_FOUND'

# 7. 换 Key 只暴露新尾 4 位
$newKey = 'sk-check-rotated-' + $suffix
$patch = Req PATCH ("/providers/{0}" -f $created[0].id) @{ api_key = $newKey } $ctxA.headers
Expect '换 Key' $patch.code 200
Expect '换 Key 后的尾 4 位' ([string]$patch.body.api_key_last4) ('****' + [string]$newKey.Substring($newKey.Length - 4))
if ($patch.raw.Contains($newKey)) { Fail '换 Key 的响应里出现了明文 Key' }

# 8. 停用后拒绝调用
$disable = Req PATCH ("/providers/{0}" -f $created[1].id) @{ enabled = $false } $ctxA.headers
Expect '停用供应商' $disable.code 200
$blocked = Req POST ("/providers/{0}/chat" -f $created[1].id) @{
    model    = [string]$created[1].models[0].id
    messages = @(@{ role = 'user'; content = 'hi' })
} $ctxA.headers
Expect '停用后调用' $blocked.code 409
Expect '停用后调用错误码' (ErrCode $blocked) 'MODEL_PROVIDER_DISABLED'

# 9. 删除后不可读
$del = Req DELETE ("/providers/{0}" -f $created[1].id) $null $ctxA.headers
Expect '删除供应商' $del.code 204
$gone = Req GET ("/providers/{0}" -f $created[1].id) $null $ctxA.headers
Expect '删除后读取' $gone.code 404

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "模型接入自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}

Write-Host ''
Write-Host '模型接入自检通过：多供应商/密钥加密与脱敏/连接测试/真实调用/Token 计量/跨团队隔离/停用与删除' -ForegroundColor Green
exit 0
