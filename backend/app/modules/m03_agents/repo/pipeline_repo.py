"""M03 流水线仓储：所有读写都带 `team_id`（跨团队一律当作不存在）。"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m03_agents.models.pipeline import Pipeline, PipelineStep


async def list_for_team(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    status: str | None = None,
    limit: int = 50,
) -> list[Pipeline]:
    stmt = (
        select(Pipeline)
        .where(Pipeline.team_id == team_id)
        .order_by(Pipeline.created_at.desc())
        .limit(limit)
    )
    if status:
        stmt = stmt.where(Pipeline.status == status)
    result = await session.execute(stmt)
    return list(result.scalars().unique())


async def get(session: AsyncSession, *, pipeline_id: uuid.UUID, team_id: uuid.UUID) -> Pipeline | None:
    result = await session.execute(
        select(Pipeline).where(Pipeline.id == pipeline_id, Pipeline.team_id == team_id)
    )
    return result.scalar_one_or_none()


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID | None,
    name: str,
    input_text: str,
    max_attempts: int,
    created_by: uuid.UUID | None,
    steps: Sequence[dict[str, Any]],
) -> Pipeline:
    pipeline = Pipeline(
        team_id=team_id,
        project_id=project_id,
        name=name,
        status="pending",
        input_text=input_text,
        max_attempts=max_attempts,
        created_by=created_by,
    )
    session.add(pipeline)
    await session.flush()
    for item in steps:
        session.add(PipelineStep(pipeline_id=pipeline.id, **item))
    await session.flush()
    await session.refresh(pipeline)
    return pipeline


async def set_status(
    session: AsyncSession,
    *,
    pipeline_id: uuid.UUID,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
    output: dict[str, Any] | None = None,
    started: bool = False,
    finished: bool = False,
) -> None:
    from sqlalchemy import update

    from app.core.base import utcnow

    values: dict[str, Any] = {"status": status}
    if error_code is not None:
        values["error_code"] = error_code
    if error_message is not None:
        values["error_message"] = error_message[:512]
    if output is not None:
        values["output"] = output
    if started:
        values["started_at"] = utcnow()
    if finished:
        values["finished_at"] = utcnow()
    await session.execute(update(Pipeline).where(Pipeline.id == pipeline_id).values(**values))


async def update_step(
    session: AsyncSession,
    *,
    step_id: uuid.UUID,
    **values: Any,
) -> None:
    from sqlalchemy import update

    from app.core.base import utcnow

    if values.get("started_at") is True:
        values["started_at"] = utcnow()
    if values.pop("mark_finished", False):
        values["finished_at"] = utcnow()
    await session.execute(update(PipelineStep).where(PipelineStep.id == step_id).values(**values))


async def recover_interrupted(session: AsyncSession) -> int:
    """进程重启后，把还挂在 running/pending 的流水线标成失败。

    没有这一步，重启后的流水线会永远显示「运行中」，用户既不能重试也不知道发生了什么。
    V1.0 不做断点续跑（Day 9 的编排引擎再考虑），但必须**说清楚它是被中断的**。
    """

    from sqlalchemy import update

    from app.core.base import utcnow

    now = utcnow()
    steps = await session.execute(
        update(PipelineStep)
        .where(PipelineStep.status.in_(("running", "pending")))
        .values(
            status="skipped",
            error_code="PIPELINE_INTERRUPTED",
            error_message="backend restarted while this step was pending/running",
            finished_at=now,
        )
    )
    pipelines = await session.execute(
        update(Pipeline)
        .where(Pipeline.status.in_(("running", "pending")))
        .values(
            status="failed",
            error_code="PIPELINE_INTERRUPTED",
            error_message="backend restarted while the pipeline was running",
            finished_at=now,
        )
    )
    return int(pipelines.rowcount or 0) + int(steps.rowcount or 0)
