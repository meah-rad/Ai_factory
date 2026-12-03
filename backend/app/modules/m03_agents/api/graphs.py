"""M03 任务编排接口（Day 9）。

所有创建接口返回 **202**：图在后台执行，调用方拿 id 轮询 `GET /graphs/{id}`。
这里不再有「等 60 秒拿结果」的同步接口 —— 那是 Day 8 的架构债。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m03_agents.schemas.graph import (
    GraphActionOut,
    GraphCreateIn,
    GraphEventListOut,
    GraphEventOut,
    GraphFromTemplateIn,
    GraphListOut,
    GraphOut,
)
from app.modules.m03_agents.service import graph_service
from app.modules.m03_agents.repo import graph_repo

router = APIRouter(prefix="/graphs", tags=["graphs"])

_STATUSES = "^(pending|running|paused|succeeded|failed|cancelled)$"


@router.get("", response_model=GraphListOut)
async def list_graphs(
    status_filter: str | None = Query(default=None, alias="status", pattern=_STATUSES),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphListOut:
    items = await graph_service.list_graphs(
        principal, session, status=status_filter, limit=limit
    )
    return GraphListOut(items=items)


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=GraphOut)
async def create_graph(
    payload: GraphCreateIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphOut:
    return await graph_service.create_graph(principal, session, payload)


@router.post(
    "/from-template", status_code=status.HTTP_202_ACCEPTED, response_model=GraphOut
)
async def create_from_template(
    payload: GraphFromTemplateIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphOut:
    return await graph_service.create_from_template(principal, session, payload)


@router.get("/{graph_id}", response_model=GraphOut)
async def get_graph(
    graph_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphOut:
    return await graph_service.get_graph(principal, session, graph_id)


@router.get("/{graph_id}/events", response_model=GraphEventListOut)
async def list_events(
    graph_id: uuid.UUID,
    limit: int = Query(default=200, ge=1, le=1000),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphEventListOut:
    await graph_service.get_graph(principal, session, graph_id)
    events = await graph_repo.list_events(session, graph_id, limit=limit)
    return GraphEventListOut(
        items=[GraphEventOut.model_validate(event, from_attributes=True) for event in events]
    )


@router.post("/{graph_id}/pause", response_model=GraphActionOut)
async def pause_graph(
    graph_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphActionOut:
    graph = await graph_service.pause_graph(principal, session, graph_id)
    return GraphActionOut(graph=graph, message="已暂停：正在执行的节点执行完后不再启动新节点")


@router.post("/{graph_id}/resume", response_model=GraphActionOut)
async def resume_graph(
    graph_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphActionOut:
    graph = await graph_service.resume_graph(principal, session, graph_id)
    return GraphActionOut(graph=graph, message="已恢复执行")


@router.post("/{graph_id}/cancel", response_model=GraphActionOut)
async def cancel_graph(
    graph_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphActionOut:
    graph = await graph_service.cancel_graph(principal, session, graph_id)
    return GraphActionOut(graph=graph, message="已取消：后续节点不会再启动")


@router.post("/{graph_id}/nodes/{node_id}/retry", response_model=GraphActionOut)
async def retry_node(
    graph_id: uuid.UUID,
    node_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> GraphActionOut:
    graph = await graph_service.retry_node(principal, session, graph_id, node_id)
    return GraphActionOut(graph=graph, message="已重试该节点：其它已成功的节点不会重跑")


@router.delete("/{graph_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_graph(
    graph_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    await graph_service.delete_graph(principal, session, graph_id)
