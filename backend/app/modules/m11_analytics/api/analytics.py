"""M11 使用分析接口（Day 17）。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m11_analytics.schemas.analytics import (
    IngestResultOut,
    ProjectCostViewOut,
    ScorecardOut,
    TeamUsageOut,
    UsageSummaryOut,
)
from app.modules.m11_analytics.service import analytics_service

router = APIRouter(tags=["m11-analytics"])


@router.get("/projects/{project_id}/usage", response_model=UsageSummaryOut)
async def project_usage(
    project_id: uuid.UUID,
    range: str = Query(default="7d", pattern="^(24h|7d|30d)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> UsageSummaryOut:
    return await analytics_service.project_usage(
        principal, session, project_id, range=range
    )


@router.get("/projects/{project_id}/cost-view", response_model=ProjectCostViewOut)
async def project_cost_view(
    project_id: uuid.UUID,
    range: str = Query(default="7d", pattern="^(24h|7d|30d)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ProjectCostViewOut:
    return await analytics_service.project_cost_view(
        principal, session, project_id, range=range
    )


@router.get("/projects/{project_id}/scorecard", response_model=ScorecardOut)
async def project_scorecard(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> ScorecardOut:
    return await analytics_service.scorecard(principal, session, project_id)


@router.get("/projects/{project_id}/usage/export")
async def export_usage(
    project_id: uuid.UUID,
    range: str = Query(default="7d", pattern="^(24h|7d|30d)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> Response:
    content = await analytics_service.export_usage_csv(
        principal, session, project_id, range=range
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="usage-{project_id}-{range}.csv"'
        },
    )


@router.get("/analytics/apps", response_model=TeamUsageOut)
async def team_usage(
    range: str = Query(default="7d", pattern="^(24h|7d|30d)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TeamUsageOut:
    return await analytics_service.team_usage(principal, session, range=range)


@router.post("/analytics/ingest", response_model=IngestResultOut)
async def ingest(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> IngestResultOut:
    return await analytics_service.ingest_now(principal, session)
