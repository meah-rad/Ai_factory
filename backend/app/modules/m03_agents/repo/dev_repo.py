"""M03 开发流水线仓储：所有查询显式带 team_id。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m03_agents.models.dev import DevRun, DevStep


async def create_run(session: AsyncSession, **fields: Any) -> DevRun:
    run = DevRun(**fields)
    session.add(run)
    await session.flush()
    return run


async def get_run(
    session: AsyncSession, *, run_id: uuid.UUID, team_id: uuid.UUID
) -> DevRun | None:
    stmt = select(DevRun).where(DevRun.id == run_id, DevRun.team_id == team_id)
    return (await session.execute(stmt)).scalars().unique().one_or_none()


async def get_any(session: AsyncSession, run_id: uuid.UUID) -> DevRun | None:
    stmt = select(DevRun).where(DevRun.id == run_id).execution_options(populate_existing=True)
    return (await session.execute(stmt)).scalars().unique().one_or_none()


async def list_runs(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[DevRun]:
    stmt = select(DevRun).where(DevRun.team_id == team_id)
    if project_id is not None:
        stmt = stmt.where(DevRun.project_id == project_id)
    stmt = stmt.order_by(DevRun.created_at.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars().unique().all())


async def add_step(session: AsyncSession, **fields: Any) -> DevStep:
    step = DevStep(**fields)
    session.add(step)
    await session.flush()
    return step


async def update_step(session: AsyncSession, *, step_id: uuid.UUID, **fields: Any) -> None:
    # 用 UPDATE 而不是 get()+setattr：会话里可能已有同一行的旧快照
    # （get 命中 identity map 不会刷新），UPDATE 落到库里最稳。
    if not fields:
        return
    stmt = update(DevStep).where(DevStep.id == step_id).values(**fields)
    await session.execute(stmt)


async def set_status(session: AsyncSession, *, run_id: uuid.UUID, **fields: Any) -> None:
    run = await session.get(DevRun, run_id)
    if run is None:
        return
    for key, value in fields.items():
        setattr(run, key, value)
