"""错误码契约测试。

两条规则：
1. 每个 AppError 子类的 (code, status_code) 必须能在 API_CONVENTIONS.md §8 找到，
   且 HTTP 状态码一致；
2. 源码里任何 `code="..."` 字面量也必须在表里登记 —— 防止用 AppError(code=...)
   临时造一个文档里没有的错误码。
"""

from __future__ import annotations

import re
from pathlib import Path

from app.core.errors import AppError

def _find_root() -> Path:
    """兼容两种布局：仓库根（backend/app）与容器内（/app/app + 根目录下的文档）。"""
    starts = [Path(__file__).resolve().parent, Path.cwd()]
    for start in starts:
        for candidate in (start, *start.parents):
            has_doc = (candidate / "API_CONVENTIONS.md").is_file()
            has_app = (candidate / "backend" / "app").is_dir() or (candidate / "app").is_dir()
            if has_doc and has_app:
                return candidate
    raise RuntimeError("找不到仓库根：需要 API_CONVENTIONS.md 与 backend/app（或 app）")


ROOT = _find_root()
APP_DIR = ROOT / "backend" / "app" if (ROOT / "backend" / "app").is_dir() else ROOT / "app"
DOC = ROOT / "API_CONVENTIONS.md"

# | 域 | `CODE` | HTTP | 含义 |
_DOC_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*`([A-Z][A-Z0-9_]+)`\s*\|\s*(\d{3})\s*\|", re.M)
_CODE_LITERAL = re.compile(r'\bcode\s*=\s*"([A-Z][A-Z0-9_]+)"')

# graph_runner 把这些码写进 m03_task_nodes.error_code、dev_runner 写进
# m03_dev_runs.error_code，属于「执行级」错误，不进 HTTP 错误码表
# （§8 只登记 API 响应里的 code）。
_RUN_LEVEL_CODES = {
    "GRAPH_CRASHED",
    "GRAPH_BLOCKED",
    "GRAPH_NODE_FAILED",
    "STEP_TIMEOUT",
    "STEP_CRASHED",
    "DEV_RUN_CRASHED",
    "TEST_RUN_CRASHED",
    "BUILD_FAILED",
    "BUILD_CRASHED",
    "DEPLOY_CONTAINER_FAILED",
    "DEPLOY_CRASHED",
    # Day 19：生产流水线的阶段级 code 写进 m12_production_steps.error_code，
    # 由前端展示；对外的 HTTP 错误仍是 PRODUCTION_STAGE_FAILED。
    "PRODUCTION_AGENT_MISSING",
    "PRODUCTION_AGENT_FAILED",
    "PRODUCTION_DEV_FAILED",
    "PRODUCTION_TEST_FAILED",
    "PRODUCTION_BUILD_FAILED",
    "PRODUCTION_DEPLOY_FAILED",
    "PRODUCTION_VERIFY_FAILED",
    "PRODUCTION_RUN_CANCELLED",
    "PRODUCTION_CRASHED",
    # Day 27：进程重启时写进运行/步骤记录的中断码，由恢复逻辑产生。
    "DEV_RUN_INTERRUPTED",
    "PRODUCTION_INTERRUPTED",
    "DEPLOY_INTERRUPTED",
}


def _documented_codes() -> dict[str, list[int]]:
    text = DOC.read_text(encoding="utf-8")
    codes: dict[str, list[int]] = {}
    for _domain, code, http in _DOC_ROW.findall(text):
        codes.setdefault(code, []).append(int(http))
    return codes


def _app_error_subclasses() -> list[type[AppError]]:
    found: list[type[AppError]] = []

    def walk(base: type[AppError]) -> None:
        for sub in base.__subclasses__():
            found.append(sub)
            walk(sub)

    walk(AppError)
    return found


def test_documented_codes_are_unique() -> None:
    duplicated = {code: values for code, values in _documented_codes().items() if len(values) > 1}
    assert not duplicated, f"错误码在 §8 重复登记：{duplicated}"


def test_every_app_error_subclass_matches_the_table() -> None:
    documented = _documented_codes()
    missing: list[str] = []
    mismatched: list[str] = []
    for cls in _app_error_subclasses():
        code = getattr(cls, "code", None)
        if not code:
            continue
        if code not in documented:
            missing.append(f"{cls.__name__}({code})")
        elif documented[code][0] != cls.status_code:
            mismatched.append(f"{cls.__name__}({code}): 代码 {cls.status_code} != 文档 {documented[code][0]}")
    assert not missing, f"以下错误类未登记到 API_CONVENTIONS.md §8：{missing}"
    assert not mismatched, f"错误类与文档的 HTTP 状态码不一致：{mismatched}"


def test_every_ad_hoc_code_literal_is_documented() -> None:
    documented = _documented_codes()
    missing: list[str] = []
    for path in APP_DIR.rglob("*.py"):
        for code in _CODE_LITERAL.findall(path.read_text(encoding="utf-8")):
            if code not in documented and code not in _RUN_LEVEL_CODES:
                missing.append(f"{path.relative_to(ROOT)}: {code}")
    assert not missing, f"源码里出现未登记的错误码：{missing}"
