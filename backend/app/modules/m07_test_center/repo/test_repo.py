"""M07 仓储：测试运行与用例。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.test_run import TestCase, TestRun


async def create_run(session: AsyncSession, **fields: Any) -> TestRun:
    run = TestRun(**fields)
    session.add(run)
    await session.flush()
    return run


async def get_run(session: AsyncSession, *, team_id: uuid.UUID, run_id: uuid.UUID) -> TestRun | None:
    result = await session.execute(
        select(TestRun).where(TestRun.id == run_id, TestRun.team_id == team_id)
    )
    return result.scalar_one_or_none()


async def list_for_project(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID, limit: int = 20
) -> list[TestRun]:
    result = await session.execute(
        select(TestRun)
        .where(TestRun.team_id == team_id, TestRun.project_id == project_id)
        .order_by(TestRun.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    return list(result.scalars().all())


async def add_cases(session: AsyncSession, *, run_id: uuid.UUID, cases: list[dict[str, Any]]) -> None:
    for payload in cases:
        session.add(TestCase(run_id=run_id, **payload))
    await session.flush()


async def update_run(session: AsyncSession, *, run: TestRun, **fields: Any) -> None:
    for key, value in fields.items():
        setattr(run, key, value)
    await session.flush()


async def count_runs(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID
) -> int:
    result = await session.execute(
        select(func.count(TestRun.id)).where(
            TestRun.team_id == team_id, TestRun.project_id == project_id
        )
    )
    return int(result.scalar_one())


async def last_runs(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID, limit: int = 20
) -> list[TestRun]:
    result = await session.execute(
        select(TestRun)
        .where(TestRun.team_id == team_id, TestRun.project_id == project_id)
        .order_by(TestRun.created_at.desc())
        .limit(max(1, min(limit, 50)))
    )
    return list(result.scalars().all())
