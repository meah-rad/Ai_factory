"""M12 完整生产流水线 API（Day 19，ADR-035）。

POST 只负责建 Run 并立刻返回 202，真正的八段编排在后台任务里跑；
前端轮询 `GET /production-runs/{id}`，每一步都有独立状态和输出。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.production import (
    ProductionRunCreateIn,
    ProductionRunListOut,
    ProductionRunOut,
)
from ..service import production_service

router = APIRouter(tags=["m12-production"])


@router.post(
    "/projects/{project_id}/production-runs",
    response_model=ProductionRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="从一条需求启动完整生产流水线（需求→PRD→开发→测试→构建→部署→验证）",
)
async def create_run(
    project_id: uuid.UUID,
    payload: ProductionRunCreateIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ProductionRunOut:
    return await production_service.create_run(
        principal=principal,
        session=session,
        project_id=project_id,
        payload=payload,
    )


@router.get(
    "/projects/{project_id}/production-runs",
    response_model=ProductionRunListOut,
    summary="项目最近的生产流水线",
)
async def list_runs(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ProductionRunListOut:
    items = await production_service.list_runs(
        principal=principal, session=session, project_id=project_id
    )
    return ProductionRunListOut(items=items)


@router.get(
    "/production-runs/{run_id}",
    response_model=ProductionRunOut,
    summary="生产流水线详情（含八段进度）",
)
async def get_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ProductionRunOut:
    return await production_service.get_run(
        principal=principal, session=session, run_id=run_id
    )


@router.post(
    "/production-runs/{run_id}/cancel",
    response_model=ProductionRunOut,
    summary="取消生产流水线（后台在下一段边界停止）",
)
async def cancel_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ProductionRunOut:
    return await production_service.cancel_run(
        principal=principal, session=session, run_id=run_id
    )


@router.post(
    "/production-runs/{run_id}/retry",
    response_model=ProductionRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="重试失败/取消的生产流水线（复用需求，新 Run 从头跑）",
)
async def retry_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ProductionRunOut:
    return await production_service.retry_run(
        principal=principal, session=session, run_id=run_id
    )
