"""审计日志读写（只追加）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m01_users.models.audit import AuditLog


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    user_email: str | None,
    action: str,
    method: str,
    path: str,
    status_code: int,
    ip: str | None,
    detail: dict | None = None,
) -> AuditLog:
    row = AuditLog(
        team_id=team_id,
        user_id=user_id,
        user_email=user_email,
        action=action,
        method=method,
        path=path,
        status_code=status_code,
        ip=ip,
        detail=detail or {},
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def list_for_team(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    action: str | None = None,
    since: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    clauses = [AuditLog.team_id == team_id]
    if action:
        clauses.append(AuditLog.action == action)
    if since:
        clauses.append(AuditLog.created_at >= since)

    total = (
        await session.execute(select(func.count()).select_from(AuditLog).where(*clauses))
    ).scalar_one()
    rows = (
        (
            await session.execute(
                select(AuditLog)
                .where(*clauses)
                .order_by(AuditLog.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total)
