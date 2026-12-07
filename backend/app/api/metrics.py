"""Prometheus 抓取入口（Day 21）。

放在根路径 `/metrics`，不挂在 `/api/v1` 下：Prometheus 的默认约定就是根路径，
且这里的指标不含用户数据，只有容器资源与按模型的聚合消耗。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.modules.m09_runtime.service import metrics_service

router = APIRouter()


@router.get("/metrics", response_class=PlainTextResponse, include_in_schema=False)
async def metrics(session: AsyncSession = Depends(get_session)) -> Response:
    settings = get_settings()
    if not settings.metrics_enabled:
        return PlainTextResponse("metrics disabled\n", status_code=404)
    lines = await metrics_service.container_metrics(session)
    lines.extend(await metrics_service.model_metrics())
    lines.append("# EOF")
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
