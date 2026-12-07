"""M10 应用市场仓储。"""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m02_projects.models.project import Project
from app.modules.m10_market.models.market import MarketApp


async def list_for_team(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    include_inactive: bool = False,
    query: str | None = None,
    limit: int = 100,
) -> list[tuple[MarketApp, str, str]]:
    """返回 (市场条目, 项目名, 项目 slug)；项目软删除后自然消失。"""
    stmt = (
        select(MarketApp, Project.name, Project.slug)
        .join(Project, Project.id == MarketApp.project_id)
        .where(MarketApp.team_id == team_id, Project.deleted_at.is_(None))
    )
    if not include_inactive:
        stmt = stmt.where(MarketApp.is_active.is_(True))
    if query:
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(
            sa.or_(
                Project.name.ilike(pattern),
                sa.cast(MarketApp.title_i18n, sa.Text).ilike(pattern),
                sa.cast(MarketApp.summary_i18n, sa.Text).ilike(pattern),
            )
        )
    stmt = stmt.order_by(MarketApp.published_at.desc()).limit(limit)
    return list((await session.execute(stmt)).all())


async def get(
    session: AsyncSession, *, team_id: uuid.UUID, app_id: uuid.UUID
) -> MarketApp | None:
    stmt = select(MarketApp).where(
        MarketApp.id == app_id, MarketApp.team_id == team_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_by_project(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID
) -> MarketApp | None:
    stmt = select(MarketApp).where(
        MarketApp.team_id == team_id, MarketApp.project_id == project_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    deployment_id: uuid.UUID | None,
    title_i18n: dict[str, Any],
    summary_i18n: dict[str, Any],
    visibility: str,
    published_by: uuid.UUID | None,
) -> MarketApp:
    row = MarketApp(
        team_id=team_id,
        project_id=project_id,
        deployment_id=deployment_id,
        title_i18n=title_i18n,
        summary_i18n=summary_i18n,
        visibility=visibility,
        published_by=published_by,
        is_active=True,
    )
    session.add(row)
    await session.flush()
    return row


async def increment_view(session: AsyncSession, row: MarketApp) -> None:
    row.view_count = int(row.view_count or 0) + 1
    await session.flush()


async def increment_install(session: AsyncSession, row: MarketApp) -> None:
    row.install_count = int(row.install_count or 0) + 1
    await session.flush()
