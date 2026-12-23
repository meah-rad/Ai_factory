"""API 层公共依赖：把请求解析成 Principal。

每请求固定 2 次查询（用户 + 成员关系），都走主键/索引；
换来的是「角色改动立即生效」，不需要维护 token 黑名单。
"""

from __future__ import annotations

import uuid

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import NotFound, Unauthenticated, ValidationFailed
from app.core.principal import Membership, Principal
from app.core.rbac import Role
from app.core.security import decode_access_token
from app.modules.m01_users.repo import team_repo, user_repo

_bearer = HTTPBearer(auto_error=False, description="Bearer <access_token>")


def client_ip(request: Request) -> str:
    """取真实客户端 IP：优先 X-Forwarded-For 首段（Day 16 起前面有 Traefik）。"""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def get_principal(
    request: Request,
    session: AsyncSession = Depends(get_session),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    x_team_id: str | None = Header(default=None, alias="X-Team-Id"),
) -> Principal:
    if credentials is None or not credentials.credentials:
        raise Unauthenticated()

    user_id = decode_access_token(credentials.credentials)
    user = await user_repo.get_by_id(session, user_id)
    if user is None or not user.is_active:
        raise Unauthenticated()

    rows = await team_repo.list_for_user(session, user.id)
    memberships = tuple(
        Membership(
            team_id=team.id,
            team_name=team.name,
            team_slug=team.slug,
            role=role,  # type: ignore[arg-type]
        )
        for team, role in rows
    )

    active_team_id = _resolve_active_team(x_team_id, memberships, is_superadmin=user.is_superadmin)
    principal = Principal(
        user_id=user.id,
        is_superadmin=user.is_superadmin,
        email=user.email,
        display_name=user.display_name,
        locale=user.locale,
        memberships=memberships,
        active_team_id=active_team_id,
    )
    # Day 26：审计中间件在同一请求里读取，避免重复解码 token。
    request.state.principal = principal
    return principal


def _resolve_active_team(
    header_value: str | None,
    memberships: tuple[Membership, ...],
    *,
    is_superadmin: bool = False,
) -> uuid.UUID | None:
    if header_value:
        try:
            requested = uuid.UUID(header_value)
        except ValueError as exc:
            raise ValidationFailed(
                "X-Team-Id 必须是 UUID", details={"header": "X-Team-Id"}
            ) from exc
        if not any(m.team_id == requested for m in memberships):
            # 超管可以跨团队操作平台级资源，不把浏览器残留的 X-Team-Id 当成阻断条件。
            if is_superadmin:
                return None
            # 不属于该团队 → 404，不确认团队是否存在
            raise NotFound("团队不存在")
        return requested
    return memberships[0].team_id if memberships else None

def role_of(principal: Principal, team_id: uuid.UUID) -> Role | None:
    membership = principal.membership(team_id)
    return membership.role if membership else None
