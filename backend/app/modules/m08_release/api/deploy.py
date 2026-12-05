"""M08 应用部署 API（Day 16，ADR-032）。

部署是异步的：POST 返回 202 与 pending 记录，前端轮询 `GET /deployments/{id}`。
一个项目只有一个部署目标（域名 + 端口），重复 PUT 是更新而不是新建。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.deploy import (
    DeployPlanOut,
    DeploymentIn,
    DeploymentListOut,
    DeploymentOut,
    DeployTargetIn,
    DeployTargetOut,
)
from ..service import deploy_service

router = APIRouter(tags=["m08-deploy"])


@router.get(
    "/projects/{project_id}/deploy-target",
    response_model=DeployTargetOut | None,
    summary="读取项目的部署目标（未配置时返回 null）",
)
async def get_target(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeployTargetOut | None:
    return await deploy_service.get_target(principal, session, project_id)


@router.put(
    "/projects/{project_id}/deploy-target",
    response_model=DeployTargetOut,
    summary="创建或更新部署目标（端口首次分配后固定）",
)
async def upsert_target(
    project_id: uuid.UUID,
    payload: DeployTargetIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeployTargetOut:
    return await deploy_service.upsert_target(principal, session, project_id, payload)


@router.get(
    "/projects/{project_id}/deployment-plan",
    response_model=DeployPlanOut,
    summary="部署页上下文：目标、可用镜像、已占用端口",
)
async def deployment_plan(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeployPlanOut:
    return await deploy_service.plan(principal, session, project_id)


@router.post(
    "/projects/{project_id}/deployments",
    response_model=DeploymentOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="部署一次构建产物",
)
async def create_deployment(
    project_id: uuid.UUID,
    payload: DeploymentIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeploymentOut:
    return await deploy_service.deploy(principal, session, project_id, payload)


@router.get(
    "/projects/{project_id}/deployments",
    response_model=DeploymentListOut,
    summary="项目部署历史",
)
async def list_deployments(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeploymentListOut:
    items = await deploy_service.list_deployments(
        principal, session, project_id, limit=limit
    )
    return DeploymentListOut(items=items)


@router.get(
    "/deployments/{deployment_id}",
    response_model=DeploymentOut,
    summary="部署详情（含容器日志）",
)
async def get_deployment(
    deployment_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeploymentOut:
    return await deploy_service.get_deployment(principal, session, deployment_id)


@router.post(
    "/deployments/{deployment_id}/stop",
    response_model=DeploymentOut,
    summary="停止已部署的容器",
)
async def stop_deployment(
    deployment_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeploymentOut:
    return await deploy_service.stop_deployment(principal, session, deployment_id)


@router.post(
    "/deployments/{deployment_id}/rollback",
    response_model=DeploymentOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="回滚到该历史版本（用旧镜像新建一条部署）",
)
async def rollback_deployment(
    deployment_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeploymentOut:
    return await deploy_service.rollback(principal, session, deployment_id)


@router.post(
    "/deployments/{deployment_id}/start",
    response_model=DeploymentOut,
    summary="重新启动已停止的容器",
)
async def start_deployment(
    deployment_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DeploymentOut:
    return await deploy_service.start_deployment(principal, session, deployment_id)
