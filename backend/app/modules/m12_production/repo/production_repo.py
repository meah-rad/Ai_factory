"""M12 完整生产流水线仓储。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.base import utcnow
from app.modules.m12_production.models.production import ProductionRun, ProductionStep

ACTIVE_STATUSES = ("pending", "running")


async def get(session: AsyncSession, run_id: uuid.UUID) -> ProductionRun | None:
    stmt = (
        select(ProductionRun)
        .options(selectinload(ProductionRun.steps))
        .where(ProductionRun.id == run_id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_for_project(
    session: AsyncSession, *, project_id: uuid.UUID, limit: int = 30
) -> list[ProductionRun]:
    stmt = (
        select(ProductionRun)
        .options(selectinload(ProductionRun.steps))
        .where(ProductionRun.project_id == project_id)
        .order_by(ProductionRun.created_at.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars())


async def active_for_project(
    session: AsyncSession, *, project_id: uuid.UUID
) -> ProductionRun | None:
    stmt = (
        select(ProductionRun)
        .where(
            ProductionRun.project_id == project_id,
            ProductionRun.status.in_(ACTIVE_STATUSES),
        )
        .order_by(ProductionRun.created_at.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_run(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID | None,
    requirement_text: str,
    max_fix_rounds: int,
    agent_ids: dict[str, Any] | None,
    created_by: uuid.UUID | None,
    stages: list[str],
) -> ProductionRun:
    run = ProductionRun(
        team_id=team_id,
        project_id=project_id,
        requirement_id=requirement_id,
        requirement_text=requirement_text,
        max_fix_rounds=max_fix_rounds,
        agent_ids=agent_ids,
        created_by=created_by,
        status="pending",
        stage=stages[0],
    )
    session.add(run)
    await session.flush()
    for seq, stage in enumerate(stages):
        session.add(
            ProductionStep(run_id=run.id, stage=stage, seq=seq, status="pending")
        )
    await session.flush()
    return run


async def get_step(
    session: AsyncSession, *, run_id: uuid.UUID, stage: str
) -> ProductionStep | None:
    stmt = select(ProductionStep).where(
        ProductionStep.run_id == run_id, ProductionStep.stage == stage
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def update_run(session: AsyncSession, run: ProductionRun, **fields: Any) -> None:
    for key, value in fields.items():
        setattr(run, key, value)
    await session.flush()


async def update_step(
    session: AsyncSession, step: ProductionStep, **fields: Any
) -> None:
    for key, value in fields.items():
        setattr(step, key, value)
    await session.flush()


async def recover_interrupted(session: AsyncSession) -> int:
    """把上次进程遗留的生产运行标成中断；运行中的步骤失败，未开始的跳过。"""
    now = utcnow()
    runs = (
        await session.execute(
            select(ProductionRun.id).where(ProductionRun.status.in_(ACTIVE_STATUSES))
        )
    ).scalars().all()
    if not runs:
        return 0
    await session.execute(
        update(ProductionStep)
        .where(
            ProductionStep.run_id.in_(runs),
            ProductionStep.status == "running",
        )
        .values(
            status="failed",
            error_code="PRODUCTION_INTERRUPTED",
            error_message="后端重启导致步骤中断",
            finished_at=now,
        )
    )
    await session.execute(
        update(ProductionStep)
        .where(
            ProductionStep.run_id.in_(runs),
            ProductionStep.status == "pending",
        )
        .values(
            status="skipped",
            error_code="PRODUCTION_INTERRUPTED",
            error_message="后端重启，未开始的步骤已跳过",
            finished_at=now,
        )
    )
    await session.execute(
        update(ProductionRun)
        .where(ProductionRun.id.in_(runs))
        .values(
            status="failed",
            error_code="PRODUCTION_INTERRUPTED",
            error_message="后端重启导致执行中断，可重试",
            finished_at=now,
        )
    )
    return len(runs)
