"""M10 团队模板仓储（内置模板不在这里，见 service/catalog.py）。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m10_market.models.template import ProjectTemplate


async def list_for_team(
    session: AsyncSession, *, team_id: uuid.UUID, category: str | None = None
) -> list[ProjectTemplate]:
    stmt = select(ProjectTemplate).where(ProjectTemplate.team_id == team_id)
    if category:
        stmt = stmt.where(ProjectTemplate.category == category)
    stmt = stmt.order_by(ProjectTemplate.created_at.desc())
    return list((await session.execute(stmt)).scalars().all())


async def get(
    session: AsyncSession, *, team_id: uuid.UUID, key: str
) -> ProjectTemplate | None:
    stmt = select(ProjectTemplate).where(
        ProjectTemplate.team_id == team_id, ProjectTemplate.key == key
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def key_taken(
    session: AsyncSession, *, team_id: uuid.UUID, key: str
) -> bool:
    return await get(session, team_id=team_id, key=key) is not None


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    key: str,
    name: str,
    name_i18n: dict[str, Any],
    description_i18n: dict[str, Any],
    category: str,
    tech_stack: dict[str, Any],
    skills: list[str],
    files: dict[str, str],
    repo_ref: str | None = None,
    created_by: uuid.UUID | None = None,
) -> ProjectTemplate:
    row = ProjectTemplate(
        team_id=team_id,
        key=key,
        name=name,
        name_i18n=name_i18n,
        description_i18n=description_i18n,
        category=category,
        tech_stack=tech_stack,
        skills=skills,
        files=files,
        repo_ref=repo_ref,
        created_by=created_by,
    )
    session.add(row)
    await session.flush()
    return row
