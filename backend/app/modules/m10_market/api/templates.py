"""M10 模板中心 API（Day 22，ADR-038）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.template import (
    TemplateCopyIn,
    TemplateCreateOut,
    TemplateDetailOut,
    TemplateInstantiateIn,
    TemplateInstantiateOut,
    TemplateInitializeIn,
    TemplateOut,
)
from ..service import template_service

router = APIRouter(tags=["m10-templates"])


@router.get("/templates", response_model=list[TemplateOut])
async def list_templates(
    category: str | None = Query(default=None, max_length=64),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> list[TemplateOut]:
    return await template_service.list_templates(
        principal=principal, session=session, category=category
    )


@router.get("/templates/{key}", response_model=TemplateDetailOut)
async def get_template(
    key: str,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TemplateDetailOut:
    return await template_service.get_template(
        principal=principal, session=session, key=key
    )


@router.post(
    "/templates/{key}/instantiate",
    response_model=TemplateInstantiateOut,
    status_code=201,
)
async def instantiate_template(
    key: str,
    payload: TemplateInstantiateIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TemplateInstantiateOut:
    return await template_service.instantiate(
        principal=principal, session=session, key=key, payload=payload
    )


@router.post(
    "/templates/{key}/initialize",
    response_model=TemplateInstantiateOut,
)
async def initialize_template(
    key: str,
    payload: TemplateInitializeIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TemplateInstantiateOut:
    return await template_service.initialize(
        principal=principal,
        session=session,
        key=key,
        project_id=payload.project_id,
    )


@router.post(
    "/templates/{key}/copy",
    response_model=TemplateCreateOut,
    status_code=201,
)
async def copy_template(
    key: str,
    payload: TemplateCopyIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TemplateCreateOut:
    return await template_service.copy_template(
        principal=principal, session=session, key=key, payload=payload
    )
