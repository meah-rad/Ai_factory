# 在 backend 容器里跑单元测试（tests/ 不在镜像里，所以运行时拷进去）。
#
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test.ps1
# CI 里由 GitHub Actions 直接 `pip install -r backend/requirements-dev.txt && pytest`。

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (& docker compose ps -q backend).Trim()) {
    throw "backend 容器未运行，先执行 docker compose up -d"
}

$target = "/tmp/aifactory-tests"
& docker compose exec -u 0 -T backend rm -rf $target 2>&1 | Out-Null
& docker compose cp tests "backend:$target" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "把 tests/ 拷进容器失败（exit $LASTEXITCODE）"
}
# test_error_registry 要用错误码文档做交叉校验，镜像里没有仓库根文档，单独拷一份
& docker compose cp API_CONVENTIONS.md "backend:/app/API_CONVENTIONS.md" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "把 API_CONVENTIONS.md 拷进容器失败（exit $LASTEXITCODE）"
}

try {
    & docker compose exec -T backend sh -c "cd /app && (python -c 'import pytest' >/dev/null 2>&1 || pip install -q 'pytest~=8.3.4') && PYTHONPATH=/app python -m pytest -q -p no:cacheprovider $target"
    if ($LASTEXITCODE -ne 0) {
        throw "单元测试失败（exit $LASTEXITCODE）"
    }
} finally {
    & docker compose exec -u 0 -T backend rm -rf $target 2>&1 | Out-Null
}
