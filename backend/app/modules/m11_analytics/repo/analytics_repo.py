"""M11 使用分析的数据访问（Day 17）。"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m08_release.models.deploy import Deployment
from app.modules.m09_runtime.models.runtime import ContainerStat
from app.modules.m11_analytics.models.analytics import (
    AppMetricsDaily,
    AppScorecard,
    IngestCursor,
    VisitEvent,
)
from app.modules.m02_projects.models.project import Project


async def get_cursor(session: AsyncSession, source: str) -> IngestCursor | None:
    result = await session.execute(select(IngestCursor).where(IngestCursor.source == source))
    return result.scalar_one_or_none()


async def upsert_cursor(
    session: AsyncSession, *, source: str, inode: int, offset: int
) -> None:
    statement = (
        pg_insert(IngestCursor)
        .values(source=source, inode=inode, offset=offset)
        .on_conflict_do_update(
            index_elements=["source"],
            set_={"inode": inode, "offset": offset, "updated_at": sa.func.now()},
        )
    )
    await session.execute(statement)


async def deployment_map(
    session: AsyncSession,
) -> dict[str, tuple[uuid.UUID, uuid.UUID, uuid.UUID]]:
    """router/容器名 -> (deployment_id, project_id, team_id)。"""
    result = await session.execute(
        select(Deployment.container_name, Deployment.id, Deployment.project_id, Deployment.team_id)
    )
    return {name: (dep_id, project_id, team_id) for name, dep_id, project_id, team_id in result}


async def add_events(session: AsyncSession, events: list[VisitEvent]) -> None:
    session.add_all(events)
    await session.flush()


async def range_stats(
    session: AsyncSession, *, project_id: uuid.UUID, team_id: uuid.UUID, start: datetime
) -> dict:
    stmt = (
        select(
            sa.func.count().label("pv"),
            sa.func.count(sa.distinct(VisitEvent.ip_hash)).label("uv"),
            sa.func.count(sa.distinct(VisitEvent.session_id)).label("sessions"),
            sa.func.count()
            .filter(VisitEvent.status >= 500)
            .label("errors_5xx"),
            sa.func.coalesce(
                sa.cast(
                    sa.func.percentile_cont(0.95).within_group(VisitEvent.duration_ms),
                    sa.Integer(),
                ),
                0,
            ).label("p95_ms"),
            sa.func.coalesce(sa.func.sum(VisitEvent.bytes_out), 0).label("bytes_out"),
        ).where(
            VisitEvent.project_id == project_id,
            VisitEvent.team_id == team_id,
            VisitEvent.ts >= start,
        )
    )
    row = (await session.execute(stmt)).one()
    return {
        "pv": int(row.pv or 0),
        "uv": int(row.uv or 0),
        "sessions": int(row.sessions or 0),
        "errors_5xx": int(row.errors_5xx or 0),
        "p95_ms": int(row.p95_ms or 0),
        "bytes_out": int(row.bytes_out or 0),
    }


async def daily_rows(
    session: AsyncSession, *, project_id: uuid.UUID, start_day: date
) -> list[tuple[AppMetricsDaily, AppScorecard | None]]:
    metrics = (
        await session.execute(
            select(AppMetricsDaily)
            .where(AppMetricsDaily.project_id == project_id, AppMetricsDaily.day >= start_day)
            .order_by(AppMetricsDaily.day)
        )
    ).scalars().all()
    scores = (
        await session.execute(
            select(AppScorecard)
            .where(AppScorecard.project_id == project_id, AppScorecard.day >= start_day)
            .order_by(AppScorecard.day)
        )
    ).scalars().all()
    by_day = {row.day: row for row in scores}
    return [(row, by_day.get(row.day)) for row in metrics]


async def day_rows(session: AsyncSession, *, day: date) -> list[tuple]:
    """返回某天按项目聚合的原始行，供 rollup 使用。"""
    day_start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    stmt = (
        select(
            VisitEvent.project_id,
            VisitEvent.team_id,
            sa.func.count().label("pv"),
            sa.func.count(sa.distinct(VisitEvent.ip_hash)).label("uv"),
            sa.func.count(sa.distinct(VisitEvent.session_id)).label("sessions"),
            sa.func.count().filter(VisitEvent.status >= 500).label("errors_5xx"),
            sa.func.coalesce(
                sa.cast(
                    sa.func.percentile_cont(0.95).within_group(VisitEvent.duration_ms),
                    sa.Integer(),
                ),
                0,
            ).label("p95_ms"),
            sa.func.coalesce(sa.func.sum(VisitEvent.bytes_out), 0).label("bytes_out"),
        )
        .where(VisitEvent.ts >= day_start, VisitEvent.ts < day_end)
        .group_by(VisitEvent.project_id, VisitEvent.team_id)
    )
    return list((await session.execute(stmt)).all())


async def upsert_daily(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    team_id: uuid.UUID,
    day: date,
    pv: int,
    uv: int,
    sessions: int,
    errors_5xx: int,
    p95_ms: int,
    bytes_out: int,
) -> None:
    statement = (
        pg_insert(AppMetricsDaily)
        .values(
            project_id=project_id,
            team_id=team_id,
            day=day,
            pv=pv,
            uv=uv,
            sessions=sessions,
            errors_5xx=errors_5xx,
            p95_ms=p95_ms,
            bytes_out=bytes_out,
            cpu_seconds=0.0,
            mem_mb_hours=0.0,
        )
        .on_conflict_do_update(
            index_elements=["project_id", "day"],
            set_={
                "pv": pv,
                "uv": uv,
                "sessions": sessions,
                "errors_5xx": errors_5xx,
                "p95_ms": p95_ms,
                "bytes_out": bytes_out,
                "updated_at": sa.func.now(),
            },
        )
    )
    await session.execute(statement)


async def upsert_scorecard(
    session: AsyncSession, *, project_id: uuid.UUID, day: date, score: int, grade: str, factors: dict
) -> None:
    statement = (
        pg_insert(AppScorecard)
        .values(project_id=project_id, day=day, score=score, grade=grade, factors=factors)
        .on_conflict_do_update(
            index_elements=["project_id", "day"],
            set_={"score": score, "grade": grade, "factors": factors, "computed_at": sa.func.now()},
        )
    )
    await session.execute(statement)


async def latest_scorecard(session: AsyncSession, *, project_id: uuid.UUID) -> AppScorecard | None:
    result = await session.execute(
        select(AppScorecard)
        .where(AppScorecard.project_id == project_id)
        .order_by(AppScorecard.day.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def team_stats(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    start: datetime,
    end: datetime | None = None,
) -> list[tuple[uuid.UUID, str, str, int, int, int, int, int]]:
    stmt = (
        select(
            VisitEvent.project_id,
            Project.name,
            Project.slug,
            sa.func.count().label("pv"),
            sa.func.count(sa.distinct(VisitEvent.ip_hash)).label("uv"),
            sa.func.count(sa.distinct(VisitEvent.session_id)).label("sessions"),
            sa.func.count().filter(VisitEvent.status >= 500).label("errors_5xx"),
            sa.func.coalesce(
                sa.cast(
                    sa.func.percentile_cont(0.95).within_group(VisitEvent.duration_ms),
                    sa.Integer(),
                ),
                0,
            ).label("p95_ms"),
        )
        .join(Project, Project.id == VisitEvent.project_id)
        .where(
            VisitEvent.team_id == team_id,
            VisitEvent.ts >= start,
            Project.deleted_at.is_(None),
        )
        .group_by(VisitEvent.project_id, Project.name, Project.slug)
        .order_by(sa.func.count().desc())
    )
    if end is not None:
        stmt = stmt.where(VisitEvent.ts < end)
    return list((await session.execute(stmt)).all())


async def has_events(session: AsyncSession, *, project_id: uuid.UUID) -> bool:
    result = await session.execute(
        select(sa.func.count()).select_from(VisitEvent).where(VisitEvent.project_id == project_id)
    )
    return int(result.scalar_one() or 0) > 0


async def purge_before(session: AsyncSession, *, cutoff: datetime) -> int:
    result = await session.execute(sa.delete(VisitEvent).where(VisitEvent.ts < cutoff))
    return int(result.rowcount or 0)


async def latest_project_resources(
    session: AsyncSession, *, team_id: uuid.UUID
) -> dict[uuid.UUID, tuple[float | None, float | None]]:
    """每个项目最新一次容器采样（cpu%、内存 MB）。没有采样的项目不在结果里。"""
    ranked = (
        select(
            Deployment.project_id.label("project_id"),
            ContainerStat.cpu_pct.label("cpu_pct"),
            ContainerStat.mem_mb.label("mem_mb"),
            sa.func.row_number()
            .over(
                partition_by=Deployment.project_id,
                order_by=ContainerStat.sampled_at.desc(),
            )
            .label("rn"),
        )
        .join(Deployment, Deployment.id == ContainerStat.deployment_id)
        .where(Deployment.team_id == team_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(ranked.c.project_id, ranked.c.cpu_pct, ranked.c.mem_mb).where(
                ranked.c.rn == 1
            )
        )
    ).all()
    return {
        project_id: (
            float(cpu) if cpu is not None else None,
            float(mem) if mem is not None else None,
        )
        for project_id, cpu, mem in rows
    }
