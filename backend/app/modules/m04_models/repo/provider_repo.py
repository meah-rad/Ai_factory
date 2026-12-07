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
    cost_usd: float = 0.0,
    agent_id: uuid.UUID | None = None,
    agent_name: str | None = None,
) -> UsageEvent:
    event = UsageEvent(
        team_id=team_id,
        provider_id=provider_id,
        project_id=project_id,
        model=model,
        agent_id=agent_id,
        agent_name=agent_name,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        latency_ms=latency_ms,
        cost_usd=cost_usd,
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
    project_id: uuid.UUID | None = None,
    since: datetime | None = None,
) -> dict[str, Any]:
    stmt = select(
        func.count(UsageEvent.id),
        func.count(UsageEvent.id).filter(UsageEvent.status == "ok"),
        func.count(UsageEvent.id).filter(UsageEvent.status == "error"),
        func.coalesce(func.sum(UsageEvent.prompt_tokens), 0),
        func.coalesce(func.sum(UsageEvent.completion_tokens), 0),
        func.coalesce(func.sum(UsageEvent.total_tokens), 0),
        func.coalesce(func.sum(UsageEvent.cost_usd), 0),
    ).where(UsageEvent.team_id == team_id)
    if provider_id is not None:
        stmt = stmt.where(UsageEvent.provider_id == provider_id)
    if project_id is not None:
        stmt = stmt.where(UsageEvent.project_id == project_id)
    if since is not None:
        stmt = stmt.where(UsageEvent.created_at >= since)
    row = (await session.execute(stmt)).one()

    by_model_stmt = (
        select(
            UsageEvent.model,
            func.count(UsageEvent.id),
            func.coalesce(func.sum(UsageEvent.prompt_tokens), 0),
            func.coalesce(func.sum(UsageEvent.completion_tokens), 0),
            func.coalesce(func.sum(UsageEvent.total_tokens), 0),
            func.coalesce(func.sum(UsageEvent.cost_usd), 0),
        )
        .where(UsageEvent.team_id == team_id)
        .group_by(UsageEvent.model)
        .order_by(func.count(UsageEvent.id).desc())
    )
    if provider_id is not None:
        by_model_stmt = by_model_stmt.where(UsageEvent.provider_id == provider_id)
    if project_id is not None:
        by_model_stmt = by_model_stmt.where(UsageEvent.project_id == project_id)
    if since is not None:
        by_model_stmt = by_model_stmt.where(UsageEvent.created_at >= since)
    by_model = {
        model: {
            "requests": int(count),
            "prompt_tokens": int(prompt),
            "completion_tokens": int(completion),
            "total_tokens": int(tokens),
            "cost_usd": round(float(cost or 0), 6),
        }
        for model, count, prompt, completion, tokens, cost in (
            await session.execute(by_model_stmt)
        ).all()
    }

    by_agent_stmt = (
        select(
            UsageEvent.agent_id,
            UsageEvent.agent_name,
            func.count(UsageEvent.id),
            func.coalesce(func.sum(UsageEvent.total_tokens), 0),
            func.coalesce(func.sum(UsageEvent.cost_usd), 0),
        )
        .where(UsageEvent.team_id == team_id, UsageEvent.agent_id.is_not(None))
        .group_by(UsageEvent.agent_id, UsageEvent.agent_name)
        .order_by(func.sum(UsageEvent.cost_usd).desc())
    )
    if project_id is not None:
        by_agent_stmt = by_agent_stmt.where(UsageEvent.project_id == project_id)
    if since is not None:
        by_agent_stmt = by_agent_stmt.where(UsageEvent.created_at >= since)
    by_agent = [
        {
            "agent_id": agent_id,
            "agent_name": agent_name,
            "requests": int(count),
            "total_tokens": int(tokens),
            "cost_usd": round(float(cost or 0), 6),
        }
        for agent_id, agent_name, count, tokens, cost in (
            await session.execute(by_agent_stmt)
        ).all()
    ]

    return {
        "total_requests": int(row[0]),
        "ok_requests": int(row[1]),
        "error_requests": int(row[2]),
        "prompt_tokens": int(row[3]),
        "completion_tokens": int(row[4]),
        "total_tokens": int(row[5]),
        "cost_usd": round(float(row[6] or 0), 6),
        "by_model": by_model,
        "by_agent": by_agent,
    }


async def list_events(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    provider_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    model: str | None = None,
    status: str | None = None,
    since: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    filters = [UsageEvent.team_id == team_id]
    if provider_id is not None:
        filters.append(UsageEvent.provider_id == provider_id)
    if project_id is not None:
        filters.append(UsageEvent.project_id == project_id)
    if model:
        filters.append(UsageEvent.model == model)
    if status:
        filters.append(UsageEvent.status == status)
    if since is not None:
        filters.append(UsageEvent.created_at >= since)

    stmt = (
        select(UsageEvent, Provider.name)
        .join(Provider, Provider.id == UsageEvent.provider_id)
        .where(*filters)
        .order_by(UsageEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    total = int(
        (
            await session.execute(select(func.count(UsageEvent.id)).where(*filters))
        ).scalar_one()
    )
    items = [
        {
            "id": event.id,
            "created_at": event.created_at,
            "provider_id": event.provider_id,
            "provider_name": provider_name,
            "model": event.model,
            "project_id": event.project_id,
            "agent_id": event.agent_id,
            "agent_name": event.agent_name,
            "prompt_tokens": event.prompt_tokens,
            "completion_tokens": event.completion_tokens,
            "total_tokens": event.total_tokens,
            "latency_ms": event.latency_ms,
            "status": event.status,
            "error_code": event.error_code,
            "cost_usd": round(float(event.cost_usd or 0), 6),
        }
        for event, provider_name in rows
    ]
    return items, total


async def project_cost(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
    since: datetime,
) -> dict[str, Any]:
    """单项目 AI 成本（M11 交叉视图调用；权限由调用方校验）。"""
    filters = [
        UsageEvent.team_id == team_id,
        UsageEvent.project_id == project_id,
        UsageEvent.created_at >= since,
    ]
    row = (
        await session.execute(
            select(
                func.count(UsageEvent.id),
                func.count(UsageEvent.id).filter(UsageEvent.status == "error"),
                func.coalesce(func.sum(UsageEvent.total_tokens), 0),
                func.coalesce(func.sum(UsageEvent.cost_usd), 0),
            ).where(*filters)
        )
    ).one()
    by_model_rows = (
        await session.execute(
            select(
                UsageEvent.model,
                func.count(UsageEvent.id),
                func.coalesce(func.sum(UsageEvent.total_tokens), 0),
                func.coalesce(func.sum(UsageEvent.cost_usd), 0),
            )
            .where(*filters)
            .group_by(UsageEvent.model)
            .order_by(func.sum(UsageEvent.cost_usd).desc())
        )
    ).all()
    return {
        "requests": int(row[0]),
        "errors": int(row[1]),
        "total_tokens": int(row[2]),
        "cost_usd": round(float(row[3] or 0), 6),
        "by_model": [
            {
                "model": model,
                "requests": int(count),
                "total_tokens": int(tokens),
                "cost_usd": round(float(cost or 0), 6),
            }
            for model, count, tokens, cost in by_model_rows
        ],
    }


async def metrics_by_model(
    session: AsyncSession, *, since: datetime
) -> list[dict[str, Any]]:
    """Prometheus 用：全平台按模型的 24h 汇总（无团队维度）。"""
    rows = (
        await session.execute(
            select(
                UsageEvent.model,
                func.count(UsageEvent.id),
                func.coalesce(func.sum(UsageEvent.total_tokens), 0),
                func.coalesce(func.sum(UsageEvent.cost_usd), 0),
            )
            .where(UsageEvent.created_at >= since)
            .group_by(UsageEvent.model)
        )
    ).all()
    return [
        {
            "model": model,
            "requests": int(count),
            "total_tokens": int(tokens),
            "cost_usd": float(cost or 0),
        }
        for model, count, tokens, cost in rows
    ]


async def team_cost_by_project(
    session: AsyncSession, *, team_id: uuid.UUID, since: datetime
) -> dict[uuid.UUID, dict[str, Any]]:
    """团队项目成本映射（M11 运营看板一次查完，避免 N+1）。"""
    rows = (
        await session.execute(
            select(
                UsageEvent.project_id,
                func.count(UsageEvent.id),
                func.count(UsageEvent.id).filter(UsageEvent.status == "error"),
                func.coalesce(func.sum(UsageEvent.total_tokens), 0),
                func.coalesce(func.sum(UsageEvent.cost_usd), 0),
            )
            .where(
                UsageEvent.team_id == team_id,
                UsageEvent.created_at >= since,
                UsageEvent.project_id.is_not(None),
            )
            .group_by(UsageEvent.project_id)
        )
    ).all()
    return {
        project_id: {
            "requests": int(count),
            "errors": int(errors),
            "total_tokens": int(tokens),
            "cost_usd": round(float(cost or 0), 6),
        }
        for project_id, count, errors, tokens, cost in rows
    }
