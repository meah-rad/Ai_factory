"""M11 使用分析接口（Day 17）。"""

from __future__ import annotations

import csv
import io
import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m11_analytics.schemas.analytics import (
    BackfillIn,
    BackfillOut,
    IngestResultOut,
    OverviewOut,
    ProjectCostViewOut,
    RetentionIn,
    RetentionOut,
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


@router.post("/analytics/backfill", response_model=BackfillOut)
async def backfill(
    payload: BackfillIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> BackfillOut:
    return await analytics_service.backfill(principal, session, days=payload.days)


@router.post("/analytics/retention", response_model=RetentionOut)
async def retention(
    payload: RetentionIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> RetentionOut:
    return await analytics_service.purge_retention(
        principal, session, days=payload.days
    )


@router.get("/analytics/overview", response_model=OverviewOut)
async def overview(
    range: str = Query(default="7d", pattern="^(24h|7d|30d)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> OverviewOut:
    return await analytics_service.overview(principal, session, range=range)


@router.get("/analytics/overview/export")
async def export_overview(
    range: str = Query(default="7d", pattern="^(24h|7d|30d)$"),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> Response:
    data = await analytics_service.overview(principal, session, range=range)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "slug",
            "name",
            "pv",
            "uv",
            "sessions",
            "errors_5xx",
            "error_rate",
            "p95_ms",
            "ai_cost_usd",
            "cost_per_uv_usd",
            "score",
            "grade",
            "suggestion",
        ]
    )
    for app in data.apps:
        writer.writerow(
            [
                app.slug,
                app.project_name,
                app.pv,
                app.uv,
                app.sessions,
                app.errors_5xx,
                app.error_rate,
                app.p95_ms,
                app.ai_cost_usd,
                app.cost_per_uv_usd if app.cost_per_uv_usd is not None else "",
                app.score,
                app.grade,
                app.suggestion.action if app.suggestion else "",
            ]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="analytics-overview-{range}.csv"'
        },
    )
