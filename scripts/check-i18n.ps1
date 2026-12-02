#requires -Version 5.1
<#
    语言资源一致性检查（Day 2 起随自检运行）

    校验项：
      1) config/locales.json 自身合法：非空、默认语言在列表内、fallback 指向启用语言
      2) 注册表里的每种语言都有 frontend/messages/<code>.json，且没有多余词典
      3) frontend/i18n/messages.generated.ts 的 bundledLocales 与注册表一致
      4) 所有词典的 key 集合完全一致（数组长度也算，避免翻译时漏一条）
      5) 没有空文案（空字符串 / 纯空白）
      6) 手写代码里不出现硬编码语言代码（语言清单只能来自注册表）

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-i18n.ps1
    退出码：0 通过；1 有问题（逐条列出）
#>

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root 'frontend'
$problems = New-Object System.Collections.Generic.List[string]

function Add-Problem {
    param([string]$Message)
    $script:problems.Add($Message)
}

function Get-FlatKeys {
    param($Node, [string]$Prefix, [string]$Locale)

    if ($null -eq $Node) {
        Add-Problem "[$Locale] $Prefix 值为 null"
        return
    }
    if ($Node -is [System.Management.Automation.PSCustomObject]) {
        foreach ($prop in $Node.PSObject.Properties) {
            Get-FlatKeys $prop.Value ($(if ($Prefix) { "$Prefix.$($prop.Name)" } else { $prop.Name })) $Locale
        }
        return
    }
    if ($Node -is [System.Array] -and $Node.PSObject.Properties['Count']) {
        for ($i = 0; $i -lt $Node.Count; $i++) {
            Get-FlatKeys $Node[$i] "$Prefix[$i]" $Locale
        }
        return
    }
    if ($Node -is [string] -and [string]::IsNullOrWhiteSpace($Node)) {
        Add-Problem "[$Locale] $Prefix 是空文案"
    }
    $script:keySets[$Locale].Add($Prefix) | Out-Null
}

$registryPath = Join-Path $frontend 'config/locales.json'
$messagesDir = Join-Path $frontend 'messages'
$generatedPath = Join-Path $frontend 'i18n/messages.generated.ts'

if (-not (Test-Path $registryPath)) { throw "缺少 $registryPath（先运行 scripts/sync-locales.ps1）" }

$registry = Get-Content $registryPath -Raw -Encoding UTF8 | ConvertFrom-Json
$items = @($registry.items)
if ($items.Count -eq 0) { throw 'config/locales.json 的 items 为空' }

$codes = @($items | ForEach-Object { $_.code })
$defaultCode = [string]$registry.default_locale
if ($codes -notcontains $defaultCode) { Add-Problem "default_locale=$defaultCode 不在注册表内" }

foreach ($item in $items) {
    if ($item.fallback_code -and ($codes -notcontains $item.fallback_code)) {
        Add-Problem "[$($item.code)] fallback_code=$($item.fallback_code) 指向未启用的语言"
    }
    if ($item.direction -and @('ltr', 'rtl') -notcontains $item.direction) {
        Add-Problem "[$($item.code)] direction=$($item.direction) 必须是 ltr 或 rtl"
    }
}

# 2) 词典 ↔ 注册表
$files = @(Get-ChildItem $messagesDir -Filter '*.json' -File)
$fileCodes = @($files | ForEach-Object { $_.BaseName })
foreach ($code in $codes) {
    if ($fileCodes -notcontains $code) { Add-Problem "缺少词典 frontend/messages/$code.json" }
}
foreach ($code in $fileCodes) {
    if ($codes -notcontains $code) { Add-Problem "多余词典 frontend/messages/$code.json（注册表里没有）" }
}

# 2b) 快照里的语言名必须是真 UTF-8
#     UTF-8 被当成 ISO-8859-1 解码时，每个多字节序列会变成「Â-õ + 0x80-0xBF」两字符，
#     正常文字里几乎不可能出现这种组合，所以用它当乱码指纹。
$mojibake = [regex]'[\u00C2-\u00F4][\u0080-\u00BF]'
foreach ($item in $items) {
    foreach ($field in @('native_name', 'english_name')) {
        $value = [string]$item.$field
        if ($value -and $mojibake.IsMatch($value)) {
            Add-Problem "[$($item.code)] $field 是乱码（$value）——重新运行 sync-locales.ps1"
        }
    }
}

# 3) 静态桥接文件
if (-not (Test-Path $generatedPath)) {
    Add-Problem '缺少 frontend/i18n/messages.generated.ts（运行 sync-locales.ps1 生成）'
}
else {
    $generated = Get-Content $generatedPath -Raw -Encoding UTF8
    $match = [regex]::Match($generated, 'bundledLocales\s*=\s*\[(.*?)\]', 'Singleline')
    if (-not $match.Success) {
        Add-Problem 'messages.generated.ts 里找不到 bundledLocales 数组'
    }
    else {
        $bundled = @([regex]::Matches($match.Groups[1].Value, '"([^"]+)"') | ForEach-Object { $_.Groups[1].Value })
        foreach ($code in $codes) {
            if ($bundled -notcontains $code) { Add-Problem "messages.generated.ts 缺少 $code（重新运行 sync-locales.ps1）" }
        }
        foreach ($code in $bundled) {
            if ($codes -notcontains $code) { Add-Problem "messages.generated.ts 多出 $code（重新运行 sync-locales.ps1）" }
        }
    }
}

# 4) + 5) key 集合与空文案
$script:keySets = @{}
foreach ($code in $fileCodes) {
    $script:keySets[$code] = New-Object System.Collections.Generic.List[string]
    $json = Get-Content (Join-Path $messagesDir "$code.json") -Raw -Encoding UTF8
    try {
        $doc = $json | ConvertFrom-Json
    }
    catch {
        Add-Problem "frontend/messages/$code.json 不是合法 JSON：$($_.Exception.Message)"
        continue
    }
    Get-FlatKeys $doc '' $code
}

if ($fileCodes -contains $defaultCode) {
    $baseKeys = $script:keySets[$defaultCode]
    foreach ($code in $fileCodes) {
        if ($code -eq $defaultCode) { continue }
        $keys = $script:keySets[$code]
        foreach ($k in $baseKeys) {
            if (-not $keys.Contains($k)) { Add-Problem "[$code] 缺少 key：$k" }
        }
        foreach ($k in $keys) {
            if (-not $baseKeys.Contains($k)) { Add-Problem "[$code] 多出 key：$k" }
        }
    }
}

# 6) 手写代码里不得硬编码语言代码
$codeFiles = @(Get-ChildItem (Join-Path $frontend 'middleware.ts') -File)
foreach ($dir in @('app', 'components', 'lib', 'i18n')) {
    $full = Join-Path $frontend $dir
    if (Test-Path $full) {
        $codeFiles += @(Get-ChildItem $full -Recurse -File -Include '*.ts', '*.tsx' |
            Where-Object { $_.Name -ne 'messages.generated.ts' })
    }
}
if ($codeFiles.Count -gt 0) {
    foreach ($code in $codes) {
        $hits = @(Select-String -Path $codeFiles.FullName -Pattern "['""]$([regex]::Escape($code))['""]")
        if ($hits.Count -gt 0) {
            Add-Problem "硬编码语言代码 '$code'：$($hits[0].Path):$($hits[0].LineNumber)（应从注册表读取）"
        }
    }
}

$keyCount = 0
if ($fileCodes -contains $defaultCode) { $keyCount = $script:keySets[$defaultCode].Count }

if ($problems.Count -gt 0) {
    Write-Host "语言资源检查失败 $($problems.Count) 项：" -ForegroundColor Red
    $problems | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}

Write-Host "语言资源检查通过：$($codes -join ', ') · $keyCount 个 key · 默认 $defaultCode" -ForegroundColor Green
exit 0
