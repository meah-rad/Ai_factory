"""M10 app market API (Day 23, ADR-039)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.market import (
    MarketAppIn,
    MarketAppListOut,
    MarketAppOut,
    MarketAppPatchIn,
    MarketCloneIn,
    MarketCloneOut,
)
from ..service import market_service

router = APIRouter(prefix="/market", tags=["market"])


@router.get("/apps", response_model=MarketAppListOut)
async def list_apps(
    q: str | None = Query(default=None, max_length=80),
    include_inactive: bool = Query(default=False),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketAppListOut:
    items = await market_service.list_apps(
        principal, session, query=q, include_inactive=include_inactive
    )
    return MarketAppListOut(items=items, total=len(items))


@router.get("/apps/{app_id}", response_model=MarketAppOut)
async def get_app(
    app_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketAppOut:
    return await market_service.get_app(principal, session, app_id)


@router.post("/apps", response_model=MarketAppOut, status_code=status.HTTP_201_CREATED)
async def publish_app(
    payload: MarketAppIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketAppOut:
    return await market_service.publish(principal, session, payload)


@router.patch("/apps/{app_id}", response_model=MarketAppOut)
async def update_app(
    app_id: uuid.UUID,
    payload: MarketAppPatchIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketAppOut:
    return await market_service.update_app(principal, session, app_id, payload)


@router.post("/apps/{app_id}/delist", response_model=MarketAppOut)
async def delist_app(
    app_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketAppOut:
    return await market_service.set_active(principal, session, app_id, active=False)


@router.post("/apps/{app_id}/relist", response_model=MarketAppOut)
async def relist_app(
    app_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketAppOut:
    return await market_service.set_active(principal, session, app_id, active=True)


@router.post("/apps/{app_id}/clone", response_model=MarketCloneOut, status_code=status.HTTP_201_CREATED)
async def clone_app(
    app_id: uuid.UUID,
    payload: MarketCloneIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MarketCloneOut:
    return await market_service.clone(principal, session, app_id, payload)
