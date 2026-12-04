"""M08 发布中心的数据访问层。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m08_release.models.image import BuildImage


async def create_image(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    version: int,
    tag: str,
    commit_sha: str | None,
    dockerfile: str,
    status: str,
    created_by: uuid.UUID | None,
) -> BuildImage:
    image = BuildImage(
        team_id=team_id,
        project_id=project_id,
        version=version,
        tag=tag,
        commit_sha=commit_sha,
        dockerfile=dockerfile,
        status=status,
        build_log="",
        size_bytes=0,
        duration_ms=0,
        created_by=created_by,
    )
    session.add(image)
    await session.flush()
    return image


async def get_any(session: AsyncSession, *, image_id: uuid.UUID) -> BuildImage | None:
    stmt = select(BuildImage).where(BuildImage.id == image_id)
    return await session.scalar(stmt)


async def get_image(
    session: AsyncSession, *, image_id: uuid.UUID, team_id: uuid.UUID
) -> BuildImage | None:
    stmt = select(BuildImage).where(
        BuildImage.id == image_id, BuildImage.team_id == team_id
    )
    return await session.scalar(stmt)


async def get_by_tag(
    session: AsyncSession, *, team_id: uuid.UUID, tag: str
) -> BuildImage | None:
    stmt = select(BuildImage).where(BuildImage.team_id == team_id, BuildImage.tag == tag)
    return await session.scalar(stmt)


async def list_for_project(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID, limit: int = 20
) -> list[BuildImage]:
    stmt = (
        select(BuildImage)
        .where(BuildImage.team_id == team_id, BuildImage.project_id == project_id)
        .order_by(BuildImage.created_at.desc())
        .limit(limit)
    )
    result = await session.scalars(stmt)
    return list(result)


async def latest_version(
    session: AsyncSession, *, project_id: uuid.UUID
) -> int:
    stmt = select(func.max(BuildImage.version)).where(BuildImage.project_id == project_id)
    value = await session.scalar(stmt)
    return int(value or 0)


async def active_build(
    session: AsyncSession, *, project_id: uuid.UUID
) -> BuildImage | None:
    stmt = (
        select(BuildImage)
        .where(
            BuildImage.project_id == project_id,
            BuildImage.status.in_(("pending", "building")),
        )
        .order_by(BuildImage.created_at.desc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def update_image(
    session: AsyncSession, build_id: uuid.UUID, **fields: object
) -> None:
    await session.execute(
        update(BuildImage).where(BuildImage.id == build_id).values(**fields)
    )
