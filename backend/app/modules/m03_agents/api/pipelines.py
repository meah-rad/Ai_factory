"""M03 流水线接口（Day 8）。

创建接口返回 **202**：流水线是排进后台跑的，不是当场跑完的。
前端拿到 `id` 之后轮询 `GET /pipelines/{id}`，看 `steps[].status` 与
`steps[].attempts` 判断「正在重试」还是「已经失败」。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m03_agents.schemas.pipeline import (
    PipelineCreateIn,
    PipelineFromTemplateIn,
    PipelineListOut,
    PipelineOut,
)
from app.modules.m03_agents.service import pipeline_service

router = APIRouter(prefix="/pipelines", tags=["pipelines"])


@router.get("", response_model=PipelineListOut)
async def list_pipelines(
    status: str | None = Query(default=None, pattern="^(pending|running|succeeded|failed|cancelled)$"),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_principal),
) -> PipelineListOut:
    return await pipeline_service.list_pipelines(principal=principal, status=status, limit=limit)


@router.post("", status_code=202, response_model=PipelineOut)
async def create_pipeline(
    payload: PipelineCreateIn,
    principal: Principal = Depends(get_principal),
) -> PipelineOut:
    return await pipeline_service.create_pipeline(principal=principal, payload=payload)


@router.post("/from-template", status_code=202, response_model=PipelineOut)
async def create_from_template(
    payload: PipelineFromTemplateIn,
    principal: Principal = Depends(get_principal),
) -> PipelineOut:
    return await pipeline_service.create_from_template(principal=principal, payload=payload)


@router.get("/{pipeline_id}", response_model=PipelineOut)
async def get_pipeline(
    pipeline_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
) -> PipelineOut:
    return await pipeline_service.get_pipeline(principal=principal, pipeline_id=pipeline_id)


@router.post("/{pipeline_id}/cancel", status_code=202, response_model=PipelineOut)
async def cancel_pipeline(
    pipeline_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
) -> PipelineOut:
    return await pipeline_service.cancel_pipeline(principal=principal, pipeline_id=pipeline_id)
