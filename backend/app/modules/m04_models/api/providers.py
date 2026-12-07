"""M04 接口：供应商管理、连接测试、对话调用、用量汇总。

路由顺序注意：`/providers/usage` 必须定义在 `/providers/{provider_id}` 之前，
否则 `usage` 会被当作 UUID 解析并返回 422（FastAPI 按注册顺序匹配）。
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m04_models.schemas.provider import (
    ChatIn,
    ChatOut,
    ProviderCreateIn,
    ProviderListOut,
    ProviderOut,
    ProviderPatchIn,
    ProviderTestIn,
    ProviderTestOut,
    UsageEventListOut,
    UsageOut,
)
from app.modules.m04_models.service import provider_service
from fastapi import Depends

router = APIRouter(prefix="/providers", tags=["providers"])

PrincipalDep = Depends(get_principal)


@router.get("", response_model=ProviderListOut)
async def list_providers(principal: Principal = PrincipalDep) -> ProviderListOut:
    items = await provider_service.list_providers(principal=principal)
    return ProviderListOut(items=items)


@router.post("", response_model=ProviderOut, status_code=201)
async def create_provider(
    payload: ProviderCreateIn, principal: Principal = PrincipalDep
) -> ProviderOut:
    return await provider_service.create_provider(principal=principal, payload=payload)


@router.get("/usage", response_model=UsageOut)
async def usage_summary(
    provider_id: uuid.UUID | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    since_hours: int = Query(default=24, ge=1, le=720),
    principal: Principal = PrincipalDep,
) -> UsageOut:
    data = await provider_service.usage_summary(
        principal=principal,
        provider_id=provider_id,
        project_id=project_id,
        since_hours=since_hours,
    )
    return UsageOut(**data)


@router.get("/usage/events", response_model=UsageEventListOut)
async def usage_events(
    provider_id: uuid.UUID | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    model: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None, pattern="^(ok|error)$"),
    since_hours: int = Query(default=24, ge=1, le=720),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = PrincipalDep,
) -> UsageEventListOut:
    return await provider_service.list_events(
        principal=principal,
        provider_id=provider_id,
        project_id=project_id,
        model=model,
        status=status,
        since_hours=since_hours,
        limit=limit,
        offset=offset,
    )


@router.get("/{provider_id}", response_model=ProviderOut)
async def get_provider(
    provider_id: uuid.UUID, principal: Principal = PrincipalDep
) -> ProviderOut:
    return await provider_service.get_provider(
        principal=principal, provider_id=provider_id
    )


@router.patch("/{provider_id}", response_model=ProviderOut)
async def update_provider(
    provider_id: uuid.UUID,
    payload: ProviderPatchIn,
    principal: Principal = PrincipalDep,
) -> ProviderOut:
    return await provider_service.update_provider(
        principal=principal, provider_id=provider_id, payload=payload
    )


@router.delete("/{provider_id}", status_code=204)
async def delete_provider(
    provider_id: uuid.UUID, principal: Principal = PrincipalDep
):
    # 不写 `-> None`：`from __future__ import annotations` 下 FastAPI 会把
    # 字符串注解解析成 NoneType，进而认为 204 路由带了响应体并断言失败。
    await provider_service.delete_provider(
        principal=principal, provider_id=provider_id
    )


@router.post("/{provider_id}/test", response_model=ProviderTestOut)
async def test_provider(
    provider_id: uuid.UUID,
    payload: ProviderTestIn | None = None,
    principal: Principal = PrincipalDep,
) -> ProviderTestOut:
    body = payload or ProviderTestIn()
    data: dict[str, Any] = await provider_service.test_provider(
        principal=principal,
        provider_id=provider_id,
        model=body.model,
        prompt=body.prompt,
    )
    return ProviderTestOut(**data)


@router.post("/{provider_id}/chat", response_model=ChatOut)
async def chat(
    provider_id: uuid.UUID, payload: ChatIn, principal: Principal = PrincipalDep
) -> ChatOut:
    data = await provider_service.chat(
        principal=principal, provider_id=provider_id, payload=payload
    )
    return ChatOut(**data)
