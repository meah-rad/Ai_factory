"""M09 运行管理接口（Day 17）。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m09_runtime.schemas.runtime import (
    ContainerStatOut,
    LogListOut,
    RuntimeContainerOut,
    RuntimeOverviewOut,
)
from app.modules.m09_runtime.service import runtime_service

router = APIRouter(tags=["m09-runtime"])


@router.get("/projects/{project_id}/runtime", response_model=RuntimeOverviewOut)
async def runtime_overview(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> RuntimeOverviewOut:
    return await runtime_service.overview(principal, session, project_id)


@router.post(
    "/projects/{project_id}/runtime/sample",
    response_model=RuntimeOverviewOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def runtime_sample(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> RuntimeOverviewOut:
    return await runtime_service.sample_project(principal, session, project_id)


@router.get(
    "/projects/{project_id}/runtime/stats",
    response_model=list[ContainerStatOut],
)
async def runtime_stats(
    project_id: uuid.UUID,
    deployment_id: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> list[ContainerStatOut]:
    return await runtime_service.recent_stats(
        principal, session, project_id, deployment_id=deployment_id, limit=limit
    )


@router.get("/deployments/{deployment_id}/logs", response_model=LogListOut)
async def deployment_logs(
    deployment_id: uuid.UUID,
    tail: int = Query(default=200, ge=1, le=500),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> LogListOut:
    return await runtime_service.logs(principal, session, deployment_id, tail=tail)


@router.post("/deployments/{deployment_id}/restart", response_model=RuntimeContainerOut)
async def deployment_restart(
    deployment_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> RuntimeContainerOut:
    return await runtime_service.restart(principal, session, deployment_id)
