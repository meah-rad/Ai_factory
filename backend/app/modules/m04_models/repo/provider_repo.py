"""M04 仓储：所有查询都带 `team_id`（供应商是团队级资源）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m04_models.models.provider import Provider, UsageEvent


async def list_for_team(session: AsyncSession, *, team_id: uuid.UUID) -> list[Provider]:
    stmt = (
        select(Provider)
        .where(Provider.team_id == team_id)
        .order_by(Provider.created_at.asc())
    )
    return list((await session.execute(stmt)).scalars())


async def get(
    session: AsyncSession, *, provider_id: uuid.UUID, team_id: uuid.UUID
) -> Provider | None:
    stmt = select(Provider).where(
        Provider.id == provider_id, Provider.team_id == team_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_by_name(
    session: AsyncSession, *, team_id: uuid.UUID, name: str
) -> Provider | None:
    stmt = select(Provider).where(
        Provider.team_id == team_id, Provider.name == name
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    name: str,
    kind: str,
    base_url: str,
    api_key_cipher: str,
    api_key_last4: str,
    models: list[dict[str, Any]],
    enabled: bool,
    created_by: uuid.UUID,
    resolve_ips: str | None = None,
) -> Provider:
    provider = Provider(
        team_id=team_id,
        name=name,
        kind=kind,
        base_url=base_url,
        resolve_ips=resolve_ips,
        api_key_cipher=api_key_cipher,
        api_key_last4=api_key_last4,
        models=models,
        enabled=enabled,
        created_by=created_by,
    )
    session.add(provider)
    await session.flush()
    return provider


async def add_usage(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    provider_id: uuid.UUID,
    project_id: uuid.UUID | None,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    latency_ms: int,
    status: str,
    error_code: str | None,
) -> UsageEvent:
    event = UsageEvent(
        team_id=team_id,
        provider_id=provider_id,
        project_id=project_id,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        latency_ms=latency_ms,
        status=status,
        error_code=error_code,
    )
    session.add(event)
    await session.flush()
    return event


async def usage_summary(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    provider_id: uuid.UUID | None = None,
    since: datetime | None = None,
) -> dict[str, Any]:
    stmt = select(
        func.count(UsageEvent.id),
        func.count(UsageEvent.id).filter(UsageEvent.status == "ok"),
        func.count(UsageEvent.id).filter(UsageEvent.status == "error"),
        func.coalesce(func.sum(UsageEvent.prompt_tokens), 0),
        func.coalesce(func.sum(UsageEvent.completion_tokens), 0),
        func.coalesce(func.sum(UsageEvent.total_tokens), 0),
    ).where(UsageEvent.team_id == team_id)
    if provider_id is not None:
        stmt = stmt.where(UsageEvent.provider_id == provider_id)
    if since is not None:
        stmt = stmt.where(UsageEvent.created_at >= since)
    row = (await session.execute(stmt)).one()

    by_model_stmt = (
        select(
            UsageEvent.model,
            func.count(UsageEvent.id),
            func.coalesce(func.sum(UsageEvent.total_tokens), 0),
        )
        .where(UsageEvent.team_id == team_id)
        .group_by(UsageEvent.model)
        .order_by(func.count(UsageEvent.id).desc())
    )
    if provider_id is not None:
        by_model_stmt = by_model_stmt.where(UsageEvent.provider_id == provider_id)
    if since is not None:
        by_model_stmt = by_model_stmt.where(UsageEvent.created_at >= since)
    by_model = {
        model: {"requests": int(count), "total_tokens": int(tokens)}
        for model, count, tokens in (await session.execute(by_model_stmt)).all()
    }

    return {
        "total_requests": int(row[0]),
        "ok_requests": int(row[1]),
        "error_requests": int(row[2]),
        "prompt_tokens": int(row[3]),
        "completion_tokens": int(row[4]),
        "total_tokens": int(row[5]),
        "by_model": by_model,
    }
