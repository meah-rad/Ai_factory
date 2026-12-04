"""M03 接口：Agent 定义、版本、执行与运行历史。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m03_agents.schemas.agent import (
    AgentCreateIn,
    AgentListOut,
    AgentOut,
    AgentPatchIn,
    AgentVersionOut,
    RunIn,
    RunListOut,
    RunOut,
    TemplateListOut,
    TemplateOut,
    ToolListOut,
    ToolOut,
)
from app.modules.m03_agents.service import agent_service
from app.modules.m03_agents.service.templates import list_templates

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/templates", response_model=TemplateListOut)
async def get_templates(
    principal: Principal = Depends(get_principal),  # noqa: ARG001 - 仅需登录
) -> TemplateListOut:
    return TemplateListOut(items=[TemplateOut(**item) for item in list_templates()])


@router.get("/tools", response_model=ToolListOut)
async def get_tools(
    principal: Principal = Depends(get_principal),
) -> ToolListOut:
    """平台内置工具清单：Agent 编辑器用它渲染可勾选的 tools。"""
    return ToolListOut(items=await agent_service.list_tools(principal=principal))


@router.get("", response_model=AgentListOut)
async def get_agents(
    principal: Principal = Depends(get_principal),
    role: str | None = Query(default=None, max_length=32),
    enabled: bool | None = Query(default=None),
) -> AgentListOut:
    return await agent_service.list_agents(principal=principal, role=role, enabled=enabled)


@router.post("", response_model=AgentOut, status_code=201)
async def post_agent(
    payload: AgentCreateIn, principal: Principal = Depends(get_principal)
) -> AgentOut:
    return await agent_service.create_agent(principal=principal, payload=payload)


@router.get("/{agent_id}", response_model=AgentOut)
async def get_agent(
    agent_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> AgentOut:
    return await agent_service.get_agent(principal=principal, agent_id=agent_id)


@router.patch("/{agent_id}", response_model=AgentOut)
async def patch_agent(
    agent_id: uuid.UUID,
    payload: AgentPatchIn,
    principal: Principal = Depends(get_principal),
) -> AgentOut:
    return await agent_service.update_agent(
        principal=principal, agent_id=agent_id, payload=payload
    )


@router.delete("/{agent_id}", status_code=204)
async def remove_agent(agent_id: uuid.UUID, principal: Principal = Depends(get_principal)):
    await agent_service.delete_agent(principal=principal, agent_id=agent_id)


@router.get("/{agent_id}/versions", response_model=list[AgentVersionOut])
async def get_versions(
    agent_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> list[AgentVersionOut]:
    return await agent_service.list_versions(principal=principal, agent_id=agent_id)


@router.post("/{agent_id}/run", response_model=RunOut)
async def run_agent(
    agent_id: uuid.UUID,
    payload: RunIn,
    principal: Principal = Depends(get_principal),
) -> RunOut:
    return await agent_service.run_agent(
        principal=principal, agent_id=agent_id, payload=payload
    )


@router.get("/{agent_id}/runs", response_model=RunListOut)
async def get_runs(
    agent_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    limit: int = Query(default=20, ge=1, le=100),
) -> RunListOut:
    return await agent_service.list_runs(
        principal=principal, agent_id=agent_id, limit=limit
    )
