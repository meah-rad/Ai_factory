"""M03 开发流水线接口（Day 12）。

创建返回 **202**：流水线在后台串行跑四个阶段，调用方轮询 `GET /dev-runs/{id}`
看阶段、测试退出码与每步产出。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m03_agents.schemas.dev import (
    DevRunCreateIn,
    DevRunListOut,
    DevRunOut,
)
from app.modules.m03_agents.service import dev_service

router = APIRouter(prefix="/dev-runs", tags=["dev"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=DevRunOut)
async def create_dev_run(
    payload: DevRunCreateIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DevRunOut:
    return await dev_service.create_dev_run(
        principal=principal, session=session, payload=payload
    )


@router.get("", response_model=DevRunListOut)
async def list_dev_runs(
    project_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DevRunListOut:
    items = await dev_service.list_dev_runs(
        principal=principal, session=session, project_id=project_id, limit=limit
    )
    return DevRunListOut(items=items)


@router.get("/{run_id}", response_model=DevRunOut)
async def get_dev_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DevRunOut:
    return await dev_service.get_dev_run(
        principal=principal, session=session, run_id=run_id
    )


@router.post("/{run_id}/cancel", response_model=DevRunOut)
async def cancel_dev_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DevRunOut:
    return await dev_service.cancel_dev_run(
        principal=principal, session=session, run_id=run_id
    )


@router.post(
    "/{run_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DevRunOut,
)
async def retry_dev_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DevRunOut:
    return await dev_service.retry_dev_run(
        principal=principal, session=session, run_id=run_id
    )
