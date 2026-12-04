"""让测试在两种环境下都能 import `app`：

- 本机 / GitHub Actions：仓库根的 `backend/` 目录；
- 容器内（把 tests 拷到 /tmp/tests 执行）：镜像里的 `/app`。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_CANDIDATES = (Path(__file__).resolve().parents[1] / "backend", Path("/app"))
for candidate in _CANDIDATES:
    if (candidate / "app").is_dir() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))


@pytest.fixture
def anyio_backend() -> str:
    """只用 asyncio（容器里有 anyio 自带插件，不额外装 pytest-asyncio/trio）。"""
    return "asyncio"
