"""审计日志服务：动作归类、写入、团队查询。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m01_users.repo import audit_repo
from app.modules.m01_users.schemas.audit import AuditLogListOut, AuditLogOut

# 只记录会改变状态的方法；GET 不进审计，避免把浏览行为也写成账单。
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

_ACTIONS = {
    "POST": "create",
    "PUT": "update",
    "PATCH": "update",
    "DELETE": "delete",
}

_RESOURCES = (
    ("/console/apps", "deploy"),
    ("/auth", "auth"),
    ("/teams", "team"),
    ("/projects", "project"),
    ("/production-runs", "production"),
    ("/dev-runs", "develop"),
    ("/deploy-target", "deploy"),
    ("/deployments", "deploy"),
    ("/skills", "skill"),
    ("/providers", "model"),
    ("/models", "model"),
    ("/analytics", "analytics"),
    ("/market", "market"),
    ("/audit-logs", "audit"),
)

_VERBS = {
    "rollback": "rollback",
    "stop": "stop",
    "start": "start",
    "cancel": "cancel",
    "retry": "retry",
    "delist": "delist",
    "relist": "relist",
    "clone": "clone",
    "initialize": "initialize",
    "instantiate": "instantiate",
    "export": "export",
}


def classify(method: str, path: str) -> str:
    """把 `POST /deployments/{id}/rollback` 归类成 `deploy.rollback`。"""
    resource = "system"
    for prefix, name in _RESOURCES:
        if path == prefix or path.startswith(prefix + "/"):
            resource = name
            break
    verb = _ACTIONS.get(method, method.lower())
    for keyword, action in _VERBS.items():
        if keyword in path.rstrip("/").rsplit("/", 1)[-1]:
            verb = action
            break
    return f"{resource}.{verb}"


async def record(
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
) -> None:
    await audit_repo.create(
        session,
        team_id=team_id,
        user_id=user_id,
        user_email=user_email,
        action=action,
        method=method,
        path=path,
        status_code=status_code,
        ip=ip,
        detail=detail,
    )


async def record_login(
    session: AsyncSession,
    *,
    email: str,
    ip: str | None,
    success: bool,
    team_id: uuid.UUID | None = None,
) -> None:
    await record(
        session,
        team_id=team_id,
        user_id=None,
        user_email=email[:255],
        action="auth.login" if success else "auth.login_failed",
        method="POST",
        path="/auth/login",
        status_code=200 if success else 401,
        ip=ip,
    )


async def list_logs(
    principal: Principal,
    session: AsyncSession,
    *,
    action: str | None = None,
    since_hours: int = 168,
    limit: int = 100,
    offset: int = 0,
) -> AuditLogListOut:
    require_permission(principal, "team:manage")
    since = datetime.now(UTC) - timedelta(hours=since_hours)
    rows, total = await audit_repo.list_for_team(
        session,
        team_id=principal.active_team_id,
        action=action,
        since=since,
        limit=limit,
        offset=offset,
    )
    return AuditLogListOut(
        items=[AuditLogOut.model_validate(row) for row in rows], total=total
    )
