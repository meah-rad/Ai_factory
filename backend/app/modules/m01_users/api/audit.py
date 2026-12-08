"""审计日志接口（仅 team:manage）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m01_users.schemas.audit import AuditLogListOut
from app.modules.m01_users.service import audit_service

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=AuditLogListOut)
async def list_audit_logs(
    action: str | None = Query(default=None, max_length=64),
    since_hours: int = Query(default=168, ge=1, le=24 * 365),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> AuditLogListOut:
    """按团队查询审计日志；默认最近 7 天。"""
    return await audit_service.list_logs(
        principal,
        session,
        action=action,
        since_hours=since_hours,
        limit=limit,
        offset=offset,
    )
