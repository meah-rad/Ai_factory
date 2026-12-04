"""M09 运行数据仓库：采样与日志（Day 17）。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m08_release.models.deploy import Deployment
from app.modules.m09_runtime.models.runtime import ContainerStat, LogEntry


async def all_live_deployments(session: AsyncSession, *, limit: int = 200) -> list[Deployment]:
    stmt = (
        select(Deployment)
        .where(Deployment.status == "deployed")
        .order_by(Deployment.created_at.desc())
        .limit(limit)
    )
    result = await session.scalars(stmt)
    return list(result)


async def live_for_project(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID
) -> list[Deployment]:
    stmt = (
        select(Deployment)
        .where(
            Deployment.team_id == team_id,
            Deployment.project_id == project_id,
            Deployment.status == "deployed",
        )
        .order_by(Deployment.created_at.desc())
    )
    result = await session.scalars(stmt)
    return list(result)


async def add_stat(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    deployment_id: uuid.UUID,
    container_name: str,
    cpu_pct: float,
    mem_mb: float,
    net_rx_mb: float,
    net_tx_mb: float,
) -> ContainerStat:
    row = ContainerStat(
        team_id=team_id,
        project_id=project_id,
        deployment_id=deployment_id,
        container_name=container_name,
        cpu_pct=cpu_pct,
        mem_mb=mem_mb,
        net_rx_mb=net_rx_mb,
        net_tx_mb=net_tx_mb,
    )
    session.add(row)
    await session.flush()
    return row


async def latest_stat(
    session: AsyncSession, *, deployment_id: uuid.UUID
) -> ContainerStat | None:
    stmt = (
        select(ContainerStat)
        .where(ContainerStat.deployment_id == deployment_id)
        .order_by(ContainerStat.sampled_at.desc(), ContainerStat.id.desc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def list_stats(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    deployment_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[ContainerStat]:
    stmt = select(ContainerStat).where(
        ContainerStat.team_id == team_id, ContainerStat.project_id == project_id
    )
    if deployment_id is not None:
        stmt = stmt.where(ContainerStat.deployment_id == deployment_id)
    stmt = stmt.order_by(ContainerStat.sampled_at.desc(), ContainerStat.id.desc()).limit(limit)
    result = await session.scalars(stmt)
    return list(result)


async def add_log_entries(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    deployment_id: uuid.UUID,
    container_name: str,
    entries: list[tuple[datetime | None, str, str]],
) -> list[LogEntry]:
    rows = [
        LogEntry(
            team_id=team_id,
            project_id=project_id,
            deployment_id=deployment_id,
            container_name=container_name,
            ts=ts,
            stream=stream,
            message=message,
        )
        for ts, stream, message in entries
    ]
    session.add_all(rows)
    await session.flush()
    return rows


async def list_logs(
    session: AsyncSession, *, deployment_id: uuid.UUID, limit: int = 200
) -> list[LogEntry]:
    stmt = (
        select(LogEntry)
        .where(LogEntry.deployment_id == deployment_id)
        .order_by(LogEntry.id.desc())
        .limit(limit)
    )
    result = await session.scalars(stmt)
    return list(reversed(list(result)))


async def prune(
    session: AsyncSession, *, stat_days: int = 14, log_days: int = 14
) -> tuple[int, int]:
    now = datetime.now(UTC)
    stat_cutoff = now - timedelta(days=stat_days)
    log_cutoff = now - timedelta(days=log_days)
    stats = await session.execute(
        delete(ContainerStat).where(ContainerStat.sampled_at < stat_cutoff)
    )
    logs = await session.execute(delete(LogEntry).where(LogEntry.created_at < log_cutoff))
    return int(stats.rowcount or 0), int(logs.rowcount or 0)
