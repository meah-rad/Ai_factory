"""M08 发布中心 API（Day 15，ADR-031）。

构建是异步的：POST 返回 202 与 pending 记录，前端轮询 `GET /builds/{id}`；
`GET .../dockerfile` 让用户在触发构建前先看平台会用什么 Dockerfile。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.release import BuildImageOut, BuildListOut, DockerfilePreviewOut
from ..service import release_service

router = APIRouter(tags=["m08-release"])


@router.get(
    "/projects/{project_id}/builds",
    response_model=BuildListOut,
    summary="项目镜像构建历史",
)
async def list_builds(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> BuildListOut:
    items = await release_service.list_builds(session, principal, project_id, limit=limit)
    return BuildListOut(items=items)


@router.post(
    "/projects/{project_id}/builds",
    response_model=BuildImageOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="按当前工作区构建镜像",
)
async def start_build(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> BuildImageOut:
    return await release_service.start_build(session, principal, project_id)


@router.get(
    "/projects/{project_id}/builds/dockerfile",
    response_model=DockerfilePreviewOut,
    summary="预览将要使用的 Dockerfile",
)
async def preview_dockerfile(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> DockerfilePreviewOut:
    return await release_service.dockerfile_preview(session, principal, project_id)


@router.get(
    "/builds/{build_id}",
    response_model=BuildImageOut,
    summary="构建详情（含日志）",
)
async def get_build(
    build_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> BuildImageOut:
    return await release_service.get_build(session, principal, build_id)
