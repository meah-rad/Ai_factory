"""团队接口（/api/v1/teams）。

约定（API_CONVENTIONS.md §9）：
- 非成员访问任何团队级资源 → 404，不确认团队是否存在；
- 成员但权限不足 → 403 `TEAM_ROLE_INSUFFICIENT`；
- 列表走 `{items, next_cursor, has_more}`，V1.0 团队/成员量小，不分页但仍保持形状。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m01_users.schemas.team import (
    MemberAddIn,
    MemberListOut,
    MemberOut,
    MemberRolePatchIn,
    MemberRow,
    TeamCreateIn,
    TeamListOut,
    TeamOut,
    TeamPatchIn,
    TeamWithRoleOut,
)
from app.modules.m01_users.service import team_service

router = APIRouter(prefix="/teams", tags=["teams"])


def _member_out(row: MemberRow) -> MemberOut:
    return MemberOut(
        user_id=row.user_id,
        email=row.email,
        display_name=row.display_name,
        locale=row.locale,
        role=row.role,
        joined_at=row.joined_at,  # type: ignore[arg-type]
    )


@router.get("", response_model=list[TeamWithRoleOut])
async def list_teams(
    principal: Principal = Depends(get_principal),
) -> list[TeamWithRoleOut]:
    rows = await team_service.list_teams(principal)
    return [
        TeamWithRoleOut(
            id=team.id,
            name=team.name,
            slug=team.slug,
            default_locale=team.default_locale,
            is_active=team.is_active,
            created_at=team.created_at,
            role=role,
        )
        for team, role in rows
    ]


@router.post("", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
async def create_team(
    payload: TeamCreateIn,
    principal: Principal = Depends(get_principal),
) -> TeamOut:
    team = await team_service.create_team(
        principal=principal, name=payload.name, default_locale=payload.default_locale
    )
    return TeamOut.model_validate(team)


@router.get("/{team_id}", response_model=TeamOut)
async def get_team(
    team_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> TeamOut:
    team = await team_service.get_team(principal=principal, team_id=team_id)
    return TeamOut.model_validate(team)


@router.patch("/{team_id}", response_model=TeamOut)
async def update_team(
    team_id: uuid.UUID,
    payload: TeamPatchIn,
    principal: Principal = Depends(get_principal),
) -> TeamOut:
    team = await team_service.update_team(
        principal=principal,
        team_id=team_id,
        name=payload.name,
        default_locale=payload.default_locale,
    )
    return TeamOut.model_validate(team)


@router.get("/{team_id}/members", response_model=MemberListOut)
async def list_members(
    team_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> MemberListOut:
    rows = await team_service.list_members(principal=principal, team_id=team_id)
    return MemberListOut(items=[_member_out(r) for r in rows])


@router.post(
    "/{team_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    team_id: uuid.UUID,
    payload: MemberAddIn,
    principal: Principal = Depends(get_principal),
) -> MemberOut:
    row = await team_service.add_member(
        principal=principal, team_id=team_id, email=payload.email, role=payload.role
    )
    return _member_out(row)


@router.patch("/{team_id}/members/{user_id}", response_model=MemberOut)
async def change_member_role(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MemberRolePatchIn,
    principal: Principal = Depends(get_principal),
) -> MemberOut:
    row = await team_service.change_role(
        principal=principal, team_id=team_id, target_user_id=user_id, role=payload.role
    )
    return _member_out(row)


@router.delete("/{team_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
) -> Response:
    await team_service.remove_member(
        principal=principal, team_id=team_id, target_user_id=user_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
