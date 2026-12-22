"""M08 部署的数据访问层（Day 16）。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m08_release.models.deploy import ACTIVE_DEPLOY_STATUSES, Deployment, DeployTarget


async def get_target_for_project(
    session: AsyncSession, *, project_id: uuid.UUID, team_id: uuid.UUID, lock: bool = False
) -> DeployTarget | None:
    stmt = select(DeployTarget).where(
        DeployTarget.project_id == project_id, DeployTarget.team_id == team_id
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return await session.scalar(stmt)


async def get_target_any(session: AsyncSession, *, target_id: uuid.UUID) -> DeployTarget | None:
    stmt = select(DeployTarget).where(DeployTarget.id == target_id)
    return await session.scalar(stmt)


async def host_taken(
    session: AsyncSession, *, app_host: str, exclude_project_id: uuid.UUID | None = None
) -> bool:
    stmt = select(DeployTarget.id).where(DeployTarget.app_host == app_host)
    if exclude_project_id is not None:
        stmt = stmt.where(DeployTarget.project_id != exclude_project_id)
    return await session.scalar(stmt) is not None


async def used_ports(session: AsyncSession) -> list[int]:
    result = await session.scalars(select(DeployTarget.host_port).where(
        DeployTarget.host_port.is_not(None)
    ).order_by(DeployTarget.host_port))
    return list(result)


async def create_target(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    kind: str,
    app_host: str,
    host_port: int,
    port: int,
    image_ref: str | None,
    env: dict[str, str],
    enabled: bool,
    created_by: uuid.UUID | None,
) -> DeployTarget:
    target = DeployTarget(
        team_id=team_id,
        project_id=project_id,
        kind=kind,
        app_host=app_host,
        host_port=host_port,
        port=port,
        image_ref=image_ref,
        env=dict(env),
        enabled=enabled,
        created_by=created_by,
    )
    session.add(target)
    await session.flush()
    return target


async def update_target(
    session: AsyncSession, target_id: uuid.UUID, **fields: object
) -> None:
    await session.execute(
        update(DeployTarget).where(DeployTarget.id == target_id).values(**fields)
    )


async def create_deployment(
    session: AsyncSession,
    *,
    target_id: uuid.UUID,
    project_id: uuid.UUID,
    team_id: uuid.UUID,
    revision: int,
    image_ref: str,
    container_name: str,
    port: int,
    created_by: uuid.UUID | None,
    rolled_back_from: uuid.UUID | None = None,
) -> Deployment:
    deployment = Deployment(
        target_id=target_id,
        project_id=project_id,
        team_id=team_id,
        revision=revision,
        image_ref=image_ref,
        container_name=container_name,
        port=port,
        url="",
        status="pending",
        log="",
        rolled_back_from=rolled_back_from,
        created_by=created_by,
    )
    session.add(deployment)
    await session.flush()
    return deployment


async def get_deployment(
    session: AsyncSession, *, deployment_id: uuid.UUID, team_id: uuid.UUID
) -> Deployment | None:
    stmt = select(Deployment).where(
        Deployment.id == deployment_id, Deployment.team_id == team_id
    )
    return await session.scalar(stmt)


async def get_deployment_any(
    session: AsyncSession, *, deployment_id: uuid.UUID
) -> Deployment | None:
    stmt = select(Deployment).where(Deployment.id == deployment_id)
    return await session.scalar(stmt)


async def list_for_project(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    limit: int = 20,
) -> list[Deployment]:
    stmt = (
        select(Deployment)
        .where(Deployment.team_id == team_id, Deployment.project_id == project_id)
        .order_by(Deployment.created_at.desc())
        .limit(limit)
    )
    result = await session.scalars(stmt)
    return list(result)


async def latest_revision(session: AsyncSession, *, target_id: uuid.UUID) -> int:
    stmt = select(func.max(Deployment.revision)).where(Deployment.target_id == target_id)
    value = await session.scalar(stmt)
    return int(value or 0)


async def active_deployment(
    session: AsyncSession, *, project_id: uuid.UUID
) -> Deployment | None:
    stmt = (
        select(Deployment)
        .where(
            Deployment.project_id == project_id,
            Deployment.status.in_(ACTIVE_DEPLOY_STATUSES),
        )
        .order_by(Deployment.created_at.desc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def live_deployments(
    session: AsyncSession, *, project_id: uuid.UUID
) -> list[Deployment]:
    stmt = select(Deployment).where(
        Deployment.project_id == project_id, Deployment.status == "deployed"
    )
    result = await session.scalars(stmt)
    return list(result)


async def update_deployment(
    session: AsyncSession, deployment_id: uuid.UUID, **fields: object
) -> None:
    await session.execute(
        update(Deployment).where(Deployment.id == deployment_id).values(**fields)
    )


async def recover_interrupted(session: AsyncSession) -> int:
    """把上次进程遗留的 pending/deploying 部署标成失败，返回数量。"""
    from app.core.base import utcnow

    result = await session.execute(
        update(Deployment)
        .where(Deployment.status.in_(ACTIVE_DEPLOY_STATUSES))
        .values(
            status="failed",
            error_code="DEPLOY_INTERRUPTED",
            log="后端重启导致部署中断，请重新部署",
            finished_at=utcnow(),
        )
    )
    return int(result.rowcount or 0)
