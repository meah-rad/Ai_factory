"""M03 任务图的持久化（Day 9）。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import utcnow
from app.modules.m03_agents.models.graph import TaskEdge, TaskEvent, TaskGraph, TaskNode


async def list_for_team(
    session: AsyncSession, *, team_id: uuid.UUID, status: str | None = None, limit: int = 50
) -> list[TaskGraph]:
    stmt = select(TaskGraph).where(TaskGraph.team_id == team_id)
    if status:
        stmt = stmt.where(TaskGraph.status == status)
    stmt = stmt.order_by(TaskGraph.created_at.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars().all())


async def get(session: AsyncSession, *, graph_id: uuid.UUID, team_id: uuid.UUID) -> TaskGraph | None:
    stmt = select(TaskGraph).where(TaskGraph.id == graph_id, TaskGraph.team_id == team_id)
    return (await session.execute(stmt)).scalars().first()


async def get_any(session: AsyncSession, graph_id: uuid.UUID) -> TaskGraph | None:
    """执行器用：后台任务手里只有 graph_id，没有 Principal。"""
    stmt = select(TaskGraph).where(TaskGraph.id == graph_id)
    return (await session.execute(stmt)).scalars().first()


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID | None,
    name: str,
    input_text: str,
    max_attempts: int,
    max_parallelism: int,
    step_timeout_seconds: int,
    created_by: uuid.UUID | None,
    nodes: list[dict[str, Any]],
    edges: list[tuple[str, str]],
) -> TaskGraph:
    graph = TaskGraph(
        team_id=team_id,
        project_id=project_id,
        name=name,
        input_text=input_text,
        max_attempts=max_attempts,
        max_parallelism=max_parallelism,
        step_timeout_seconds=step_timeout_seconds,
        created_by=created_by,
    )
    session.add(graph)
    await session.flush()

    by_key: dict[str, TaskNode] = {}
    for spec in nodes:
        node = TaskNode(graph_id=graph.id, **spec)
        session.add(node)
        by_key[node.node_key] = node
    await session.flush()

    for from_key, to_key in edges:
        session.add(
            TaskEdge(
                graph_id=graph.id,
                from_node_id=by_key[from_key].id,
                to_node_id=by_key[to_key].id,
            )
        )
    await session.flush()
    await session.refresh(graph)
    return graph


async def set_status(
    session: AsyncSession,
    *,
    graph_id: uuid.UUID,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
    output: Any | None = None,
    started: bool = False,
    finished: bool = False,
) -> None:
    values: dict[str, Any] = {
        "status": status,
        "error_code": error_code,
        "error_message": error_message,
    }
    if output is not None:
        values["output"] = output
    if started:
        values["started_at"] = utcnow()
    if finished:
        values["finished_at"] = utcnow()
    await session.execute(update(TaskGraph).where(TaskGraph.id == graph_id).values(**values))


async def update_node(session: AsyncSession, *, node_id: uuid.UUID, **values: Any) -> None:
    if values.pop("started_at", False):
        values["started_at"] = utcnow()
    if values.pop("mark_finished", False):
        values["finished_at"] = utcnow()
    if values:
        await session.execute(update(TaskNode).where(TaskNode.id == node_id).values(**values))


async def add_event(
    session: AsyncSession,
    *,
    graph_id: uuid.UUID,
    kind: str,
    to_status: str,
    node_id: uuid.UUID | None = None,
    from_status: str | None = None,
    detail: Any | None = None,
) -> None:
    session.add(
        TaskEvent(
            graph_id=graph_id,
            node_id=node_id,
            kind=kind,
            from_status=from_status,
            to_status=to_status,
            detail=detail,
        )
    )


async def list_events(
    session: AsyncSession, graph_id: uuid.UUID, limit: int = 200
) -> list[TaskEvent]:
    stmt = (
        select(TaskEvent)
        .where(TaskEvent.graph_id == graph_id)
        .order_by(TaskEvent.id.asc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def counts_by_status(session: AsyncSession, graph_id: uuid.UUID) -> dict[str, int]:
    rows = (
        await session.execute(
            select(TaskNode.status, func.count())
            .where(TaskNode.graph_id == graph_id)
            .group_by(TaskNode.status)
        )
    ).all()
    return {str(status): int(count) for status, count in rows}


async def recover_interrupted(db_session: AsyncSession) -> int:
    """启动时把上一次进程遗留的 running/paused 图与 running 节点标成中断。

    返回受影响的图数量。
    """
    now = utcnow()
    graphs = (
        await db_session.execute(
            select(TaskGraph.id).where(TaskGraph.status.in_(("running", "paused", "pending")))
        )
    ).scalars().all()
    if not graphs:
        return 0

    await db_session.execute(
        update(TaskNode)
        .where(TaskNode.graph_id.in_(graphs), TaskNode.status == "running")
        .values(status="failed", error_code="GRAPH_INTERRUPTED", finished_at=now)
    )
    await db_session.execute(
        update(TaskGraph)
        .where(TaskGraph.id.in_(graphs))
        .values(
            status="failed",
            error_code="GRAPH_INTERRUPTED",
            error_message="后端重启导致执行中断，请重新发起",
            finished_at=now,
        )
    )
    return len(graphs)


