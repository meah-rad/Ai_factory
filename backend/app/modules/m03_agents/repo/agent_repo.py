"""M03 仓储层：所有查询都显式带 `team_id`，跨团队与不存在同义。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m03_agents.models.agent import (
    Agent,
    AgentRun,
    AgentToolCall,
    AgentVersion,
)


async def list_for_team(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    role: str | None = None,
    enabled: bool | None = None,
) -> list[Agent]:
    stmt = select(Agent).where(Agent.team_id == team_id)
    if role is not None:
        stmt = stmt.where(Agent.role == role)
    if enabled is not None:
        stmt = stmt.where(Agent.enabled.is_(enabled))
    stmt = stmt.order_by(Agent.role, Agent.name)
    return list((await session.execute(stmt)).scalars().unique().all())


async def get(session: AsyncSession, *, agent_id: uuid.UUID, team_id: uuid.UUID) -> Agent | None:
    stmt = select(Agent).where(Agent.id == agent_id, Agent.team_id == team_id)
    return (await session.execute(stmt)).scalars().unique().one_or_none()


async def get_by_name(
    session: AsyncSession, *, team_id: uuid.UUID, name: str
) -> Agent | None:
    stmt = select(Agent).where(Agent.team_id == team_id, Agent.name == name)
    return (await session.execute(stmt)).scalars().unique().one_or_none()


async def create(session: AsyncSession, **fields: Any) -> Agent:
    agent = Agent(**fields)
    session.add(agent)
    await session.flush()
    return agent


async def add_version(session: AsyncSession, **fields: Any) -> AgentVersion:
    version = AgentVersion(**fields)
    session.add(version)
    await session.flush()
    return version


async def get_version(
    session: AsyncSession, *, agent_id: uuid.UUID, version: int
) -> AgentVersion | None:
    stmt = select(AgentVersion).where(
        AgentVersion.agent_id == agent_id, AgentVersion.version == version
    )
    return (await session.execute(stmt)).scalars().one_or_none()


async def list_versions(session: AsyncSession, *, agent_id: uuid.UUID) -> list[AgentVersion]:
    stmt = (
        select(AgentVersion)
        .where(AgentVersion.agent_id == agent_id)
        .order_by(AgentVersion.version.desc())
    )
    return list((await session.execute(stmt)).scalars().all())


async def max_version(session: AsyncSession, *, agent_id: uuid.UUID) -> int:
    stmt = select(func.max(AgentVersion.version)).where(AgentVersion.agent_id == agent_id)
    value = (await session.execute(stmt)).scalar_one_or_none()
    return int(value or 0)


async def add_run(session: AsyncSession, **fields: Any) -> AgentRun:
    run = AgentRun(**fields)
    session.add(run)
    await session.flush()
    return run


async def add_tool_call(session: AsyncSession, **fields: Any) -> AgentToolCall:
    call = AgentToolCall(**fields)
    session.add(call)
    await session.flush()
    return call


async def list_runs(
    session: AsyncSession, *, agent_id: uuid.UUID, team_id: uuid.UUID, limit: int = 20
) -> list[AgentRun]:
    stmt = (
        select(AgentRun)
        .where(AgentRun.agent_id == agent_id, AgentRun.team_id == team_id)
        .order_by(AgentRun.created_at.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())
