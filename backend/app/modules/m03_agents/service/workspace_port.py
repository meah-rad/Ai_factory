"""M03 访问工作区的端口。

M03 不得直接 import M06（`.importlinter` 的 `m03-does-not-depend-on-workspace`）。
增量开发需要读当前代码，因此由组合根（`app/main.py`）注入 M06 的实现，
M03 只依赖这个 Protocol。
"""

from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.principal import Principal


class WorkspacePort(Protocol):
    async def current_commit(
        self, session: AsyncSession, principal: Principal, project_id: uuid.UUID
    ) -> str | None: ...

    async def incremental_context(
        self, session: AsyncSession, *, project_id: uuid.UUID, team_id: uuid.UUID
    ) -> str: ...


_port: WorkspacePort | None = None


def set_workspace_port(port: WorkspacePort) -> None:
    global _port
    _port = port


def get_workspace_port() -> WorkspacePort:
    if _port is None:  # pragma: no cover - 组合根缺失时的配置错误
        raise RuntimeError("workspace port is not configured")
    return _port
