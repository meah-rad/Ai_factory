"""M03 任务编排服务（Day 9）：建图、模板、暂停/恢复/取消/重试。

校验顺序（越早失败越省钱）
--------------------------
1. 团队与权限（`project:write` / `project:read`）
2. 每个节点引用一个属于本团队、启用中、有供应商的 Agent
3. 边引用的 key 必须存在；**图不能有环**（Kahn 拓扑排序）
4. 落库后把执行交给 `graph_runner.schedule()`

为什么环检测放在服务层而不是数据库
----------------------------------
PostgreSQL 没有内置的「无环」约束；触发器能写，但错误信息会变成
数据库异常，无法给用户「哪几个节点构成环」这种可操作的信息。
Kahn 排序顺手就能给出剩下的节点集合。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import transaction
from app.core.errors import (
    AgentDisabled,
    AgentNotFound,
    AgentProviderMissing,
    GraphInvalidState,
    GraphNotFound,
    GraphRoleMissing,
    TeamRequired,
    ValidationFailed,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m03_agents.models.graph import TaskGraph
from app.modules.m03_agents.repo import agent_repo, graph_repo
from app.modules.m03_agents.schemas.graph import (
    GRAPH_ROLES,
    EdgeOut,
    GraphCreateIn,
    GraphEventOut,
    GraphFromTemplateIn,
    GraphOut,
    NodeOut,
)
from app.modules.m03_agents.service import graph_runner

#: 允许「暂停 / 恢复 / 取消」的状态。
_ACTIVE = ("pending", "running", "paused")
_TERMINAL = ("succeeded", "failed", "cancelled")


def _active_team(principal: Principal) -> uuid.UUID:
    team_id = principal.active_team_id
    if team_id is None:
        raise TeamRequired()
    return team_id


def _to_out(graph: TaskGraph) -> GraphOut:
    deps: dict[uuid.UUID, list[str]] = {}
    by_id: dict[uuid.UUID, str] = {node.id: node.node_key for node in graph.nodes}
    for edge in graph.edges:
        if edge.to_node_id in by_id and edge.from_node_id in by_id:
            deps.setdefault(edge.to_node_id, []).append(by_id[edge.from_node_id])

    nodes = [
        NodeOut(
            id=node.id,
            node_key=node.node_key,
            name=node.name,
            role=node.role,
            agent_name=node.agent_name,
            agent_version=node.agent_version,
            model=node.model,
            status=node.status,
            attempts=node.attempts,
            input_text=node.input_text,
            output=node.output,
            prompt_tokens=node.prompt_tokens,
            completion_tokens=node.completion_tokens,
            total_tokens=node.total_tokens,
            latency_ms=node.latency_ms,
            error_code=node.error_code,
            error_message=node.error_message,
            started_at=node.started_at,
            finished_at=node.finished_at,
            depends_on=sorted(deps.get(node.id, [])),
        )
        for node in graph.nodes
    ]
    edges = [
        EdgeOut(from_key=by_id[edge.from_node_id], to_key=by_id[edge.to_node_id])
        for edge in graph.edges
        if edge.from_node_id in by_id and edge.to_node_id in by_id
    ]
    return GraphOut(
        id=graph.id,
        team_id=graph.team_id,
        project_id=graph.project_id,
        name=graph.name,
        status=graph.status,
        input_text=graph.input_text,
        output=graph.output,
        error_code=graph.error_code,
        error_message=graph.error_message,
        max_attempts=graph.max_attempts,
        max_parallelism=graph.max_parallelism,
        step_timeout_seconds=graph.step_timeout_seconds,
        total_tokens=sum(node.total_tokens for node in graph.nodes),
        nodes=nodes,
        edges=edges,
        started_at=graph.started_at,
        finished_at=graph.finished_at,
        created_at=graph.created_at,
    )


async def _assert_agent_usable(
    session: AsyncSession, *, team_id: uuid.UUID, agent_id: uuid.UUID
) -> Any:
    agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
    if agent is None:
        raise AgentNotFound(details={"agent_id": str(agent_id)})
    if not agent.enabled:
        raise AgentDisabled(details={"agent": agent.name})
    if agent.provider_id is None:
        raise AgentProviderMissing(details={"agent": agent.name})
    version = await agent_repo.get_version(session, agent_id=agent_id, version=agent.current_version)
    if version is None:
        raise ValidationFailed("Agent 缺少可用版本", details={"agent": agent.name})
    return agent, version


def _node_spec(agent: Any, version: Any, *, node_key: str, name: str) -> dict[str, Any]:
    return {
        "node_key": node_key,
        "name": name or agent.name,
        "agent_id": agent.id,
        "agent_name": agent.name,
        "role": agent.role,
        "agent_version": version.version,
        "model": agent.model,
    }


def _assert_acyclic(node_keys: list[str], edges: list[tuple[str, str]]) -> None:
    indegree = {key: 0 for key in node_keys}
    children: dict[str, list[str]] = {key: [] for key in node_keys}
    for from_key, to_key in edges:
        if from_key not in indegree or to_key not in indegree:
            raise ValidationFailed("边引用了不存在的节点", details={"from": from_key, "to": to_key})
        indegree[to_key] += 1
        children[from_key].append(to_key)

    queue = [key for key, degree in indegree.items() if degree == 0]
    visited = 0
    while queue:
        key = queue.pop()
        visited += 1
        for child in children[key]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)

    if visited != len(node_keys):
        remaining = sorted(key for key, degree in indegree.items() if degree > 0)
        raise ValidationFailed("任务图存在环", details={"nodes": remaining})


async def list_graphs(
    principal: Principal,
    session: AsyncSession,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[GraphOut]:
    team_id = _active_team(principal)
    require_permission(principal, "project:read")
    graphs = await graph_repo.list_for_team(
        session, team_id=team_id, status=status, limit=limit
    )
    return [_to_out(graph) for graph in graphs]


async def get_graph(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID
) -> GraphOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read")
    graph = await graph_repo.get(session, graph_id=graph_id, team_id=team_id)
    if graph is None:
        raise GraphNotFound()
    return _to_out(graph)


async def list_events(
    principal: Principal,
    session: AsyncSession,
    graph_id: uuid.UUID,
    *,
    limit: int = 200,
) -> list[GraphEventOut]:
    """任务图事件流。

    api 层不允许直接 import repo（import-linter 契约），所以这里承担
    「先做团队隔离与权限校验，再读事件」的职责。
    """
    await get_graph(principal, session, graph_id)
    events = await graph_repo.list_events(session, graph_id, limit=limit)
    return [
        GraphEventOut.model_validate(event, from_attributes=True) for event in events
    ]


async def create_graph(
    principal: Principal, session: AsyncSession, payload: GraphCreateIn
) -> GraphOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:write")

    node_keys = [node.node_key for node in payload.nodes]
    edge_pairs = [(edge.from_key, edge.to_key) for edge in payload.edges]
    _assert_acyclic(node_keys, edge_pairs)

    specs: list[dict[str, Any]] = []
    for node in payload.nodes:
        agent, version = await _assert_agent_usable(
            session, team_id=team_id, agent_id=node.agent_id
        )
        specs.append(_node_spec(agent, version, node_key=node.node_key, name=node.name))

    name = payload.name.strip() or "任务图"
    async with transaction() as tx:
        graph = await graph_repo.create(
            tx,
            team_id=team_id,
            project_id=payload.project_id,
            name=name,
            input_text=payload.input,
            max_attempts=payload.max_attempts,
            max_parallelism=payload.max_parallelism,
            step_timeout_seconds=payload.step_timeout_seconds,
            created_by=principal.user_id,
            nodes=specs,
            edges=edge_pairs,
        )
        graph_id = graph.id

    graph_runner.schedule(graph_id)
    refreshed = await graph_repo.get_any(session, graph_id)
    if refreshed is None:  # pragma: no cover - 刚建出来的行不会消失
        raise GraphNotFound()
    return _to_out(refreshed)


async def create_from_template(
    principal: Principal, session: AsyncSession, payload: GraphFromTemplateIn
) -> GraphOut:
    """四角色线性链。Day 8 的「流水线」现在只是这个模板的一种形状。"""

    team_id = _active_team(principal)
    require_permission(principal, "project:write")

    agents = await agent_repo.list_for_team(session, team_id=team_id)
    missing = [
        role
        for role in GRAPH_ROLES
        if not any(a.role == role and a.enabled and a.provider_id for a in agents)
    ]
    if missing:
        raise GraphRoleMissing(
            "团队缺少这些角色的 Agent：" + "、".join(missing),
            details={"missing": missing, "required": list(GRAPH_ROLES)},
        )

    specs: list[dict[str, Any]] = []
    for role in GRAPH_ROLES:
        agent = next(a for a in agents if a.role == role and a.enabled and a.provider_id)
        version = await agent_repo.get_version(
            session, agent_id=agent.id, version=agent.current_version
        )
        if version is None:
            raise ValidationFailed("Agent 缺少可用版本", details={"agent": agent.name})
        specs.append(_node_spec(agent, version, node_key=role, name=agent.name))

    edges = [(GRAPH_ROLES[i], GRAPH_ROLES[i + 1]) for i in range(len(GRAPH_ROLES) - 1)]
    async with transaction() as tx:
        graph = await graph_repo.create(
            tx,
            team_id=team_id,
            project_id=payload.project_id,
            name=payload.name.strip() or "四角色流水线",
            input_text=payload.input,
            max_attempts=payload.max_attempts,
            max_parallelism=payload.max_parallelism,
            step_timeout_seconds=payload.step_timeout_seconds,
            created_by=principal.user_id,
            nodes=specs,
            edges=edges,
        )
        graph_id = graph.id

    graph_runner.schedule(graph_id)
    refreshed = await graph_repo.get_any(session, graph_id)
    if refreshed is None:  # pragma: no cover
        raise GraphNotFound()
    return _to_out(refreshed)


async def _load_active(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID
) -> TaskGraph:
    team_id = _active_team(principal)
    require_permission(principal, "project:write")
    graph = await graph_repo.get(session, graph_id=graph_id, team_id=team_id)
    if graph is None:
        raise GraphNotFound()
    return graph


async def pause_graph(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID
) -> GraphOut:
    graph = await _load_active(principal, session, graph_id)
    if graph.status not in ("running", "pending"):
        raise GraphInvalidState(
            "只有运行中的任务图可以暂停",
            details={"status": graph.status, "allowed": ["running", "pending"]},
        )
    async with transaction() as tx:
        await graph_repo.set_status(tx, graph_id=graph_id, status="paused")
        await graph_repo.add_event(
            tx, graph_id=graph_id, kind="graph_status", from_status=graph.status, to_status="paused"
        )
    await session.refresh(graph)
    return _to_out(graph)


async def resume_graph(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID
) -> GraphOut:
    graph = await _load_active(principal, session, graph_id)
    if graph.status != "paused":
        raise GraphInvalidState(
            "只有暂停中的任务图可以恢复", details={"status": graph.status}
        )
    async with transaction() as tx:
        await graph_repo.set_status(tx, graph_id=graph_id, status="running")
        await graph_repo.add_event(
            tx, graph_id=graph_id, kind="graph_status", from_status="paused", to_status="running"
        )
    await session.refresh(graph)
    return _to_out(graph)


async def cancel_graph(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID
) -> GraphOut:
    graph = await _load_active(principal, session, graph_id)
    if graph.status not in _ACTIVE:
        raise GraphInvalidState(
            "任务图已结束，无法取消", details={"status": graph.status}
        )
    async with transaction() as tx:
        await graph_repo.set_status(
            tx, graph_id=graph_id, status="cancelled", finished=True
        )
        await graph_repo.add_event(
            tx,
            graph_id=graph_id,
            kind="graph_status",
            from_status=graph.status,
            to_status="cancelled",
        )
    await session.refresh(graph)
    return _to_out(graph)


async def retry_node(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID, node_id: uuid.UUID
) -> GraphOut:
    """把失败节点放回队列：同一张图里其它已成功的节点不会被重跑。"""

    graph = await _load_active(principal, session, graph_id)
    node = next((item for item in graph.nodes if item.id == node_id), None)
    if node is None:
        raise GraphNotFound("节点不存在", details={"node_id": str(node_id)})
    if graph.status in ("succeeded", "cancelled"):
        raise GraphInvalidState(
            "任务图已结束，无法重试单个节点", details={"status": graph.status}
        )
    if node.status != "failed":
        raise GraphInvalidState(
            "只有失败的节点可以重试", details={"node": node.node_key, "status": node.status}
        )

    async with transaction() as tx:
        await graph_repo.update_node(
            tx,
            node_id=node.id,
            status="pending",
            attempts=0,
            error_code=None,
            error_message=None,
            started_at=None,
            finished_at=None,
        )
        await graph_repo.add_event(
            tx,
            graph_id=graph_id,
            node_id=node.id,
            kind="node_status",
            from_status="failed",
            to_status="pending",
            detail={"reason": "manual_retry"},
        )
        await graph_repo.set_status(tx, graph_id=graph_id, status="running")

    graph_runner.schedule(graph_id)
    refreshed = await graph_repo.get_any(session, graph_id)
    if refreshed is None:  # pragma: no cover
        raise GraphNotFound()
    return _to_out(refreshed)


async def delete_graph(
    principal: Principal, session: AsyncSession, graph_id: uuid.UUID
) -> None:
    graph = await _load_active(principal, session, graph_id)
    if graph.status not in _TERMINAL:
        raise GraphInvalidState(
            "任务图还在执行，先取消再删除", details={"status": graph.status}
        )
    async with transaction() as tx:
        from sqlalchemy import delete

        from app.modules.m03_agents.models.graph import TaskGraph as Model

        await tx.execute(delete(Model).where(Model.id == graph_id))
