"""团队接口（/api/v1/teams）。"""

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
    TeamAdminOut,
    TeamCreateIn,
    TeamJoinIn,
    TeamListOut,
    TeamOut,
    TeamPatchIn,
    TeamWithRoleOut,
    TransferAdminIn,
)
from app.modules.m01_users.service import team_service

router = APIRouter(prefix="/teams", tags=["teams"])


def _member_out(row: MemberRow) -> MemberOut:
    return MemberOut(user_id=row.user_id, email=row.email, display_name=row.display_name, locale=row.locale, role=row.role, joined_at=row.joined_at)


def _team_out(team) -> TeamOut:
    return TeamOut.model_validate(team)


@router.get("", response_model=list[TeamWithRoleOut])
async def list_teams(principal: Principal = Depends(get_principal)) -> list[TeamWithRoleOut]:
    rows = await team_service.list_teams(principal)
    return [TeamWithRoleOut(id=team.id, name=team.name, slug=team.slug, default_locale=team.default_locale, is_active=team.is_active, created_at=team.created_at, role=role) for team, role in rows]


@router.get("/available", response_model=list[TeamOut])
async def available_teams(principal: Principal = Depends(get_principal)) -> list[TeamOut]:
    return [_team_out(team) for team in await team_service.list_available_teams(principal=principal)]


@router.post("/join", response_model=TeamWithRoleOut, status_code=status.HTTP_201_CREATED)
async def join_team(payload: TeamJoinIn, principal: Principal = Depends(get_principal)) -> TeamWithRoleOut:
    team, role = await team_service.join_team(principal=principal, team_id=payload.team_id)
    return TeamWithRoleOut(id=team.id, name=team.name, slug=team.slug, default_locale=team.default_locale, is_active=team.is_active, created_at=team.created_at, role=role)


# 平台团队管理接口：只允许 is_superadmin，普通用户不能创建团队。
@router.get("/platform", response_model=list[TeamAdminOut])
async def platform_teams(principal: Principal = Depends(get_principal)) -> list[TeamAdminOut]:
    return [TeamAdminOut(id=team.id, name=team.name, slug=team.slug, default_locale=team.default_locale, is_active=team.is_active, created_at=team.created_at, admin_user_id=admin_id, member_count=count) for team, admin_id, count in await team_service.platform_teams(principal=principal)]


@router.post("/platform", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
async def platform_create_team(payload: TeamCreateIn, principal: Principal = Depends(get_principal)) -> TeamOut:
    return _team_out(await team_service.create_team(principal=principal, name=payload.name, default_locale=payload.default_locale))


@router.patch("/platform/{team_id}", response_model=TeamOut)
async def platform_update_team(team_id: uuid.UUID, payload: TeamPatchIn, principal: Principal = Depends(get_principal)) -> TeamOut:
    return _team_out(await team_service.update_team(principal=principal, team_id=team_id, name=payload.name, default_locale=payload.default_locale, is_active=payload.is_active))


@router.delete("/platform/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def platform_delete_team(team_id: uuid.UUID, principal: Principal = Depends(get_principal)) -> Response:
    await team_service.delete_team(principal=principal, team_id=team_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/platform/{team_id}/members", response_model=MemberListOut)
async def platform_members(team_id: uuid.UUID, principal: Principal = Depends(get_principal)) -> MemberListOut:
    rows = await team_service.list_members(principal=principal, team_id=team_id)
    return MemberListOut(items=[_member_out(row) for row in rows])


@router.post("/platform/{team_id}/transfer-admin", response_model=MemberOut)
async def platform_transfer_admin(team_id: uuid.UUID, payload: TransferAdminIn, principal: Principal = Depends(get_principal)) -> MemberOut:
    return _member_out(await team_service.transfer_admin(principal=principal, team_id=team_id, target_user_id=payload.user_id))


@router.post("", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
async def create_team(payload: TeamCreateIn, principal: Principal = Depends(get_principal)) -> TeamOut:
    return _team_out(await team_service.create_team(principal=principal, name=payload.name, default_locale=payload.default_locale))


@router.get("/{team_id}", response_model=TeamOut)
async def get_team(team_id: uuid.UUID, principal: Principal = Depends(get_principal)) -> TeamOut:
    return _team_out(await team_service.get_team(principal=principal, team_id=team_id))


@router.patch("/{team_id}", response_model=TeamOut)
async def update_team(team_id: uuid.UUID, payload: TeamPatchIn, principal: Principal = Depends(get_principal)) -> TeamOut:
    return _team_out(await team_service.update_team(principal=principal, team_id=team_id, name=payload.name, default_locale=payload.default_locale))


@router.get("/{team_id}/members", response_model=MemberListOut)
async def list_members(team_id: uuid.UUID, principal: Principal = Depends(get_principal)) -> MemberListOut:
    rows = await team_service.list_members(principal=principal, team_id=team_id)
    return MemberListOut(items=[_member_out(row) for row in rows])


@router.post("/{team_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def add_member(team_id: uuid.UUID, payload: MemberAddIn, principal: Principal = Depends(get_principal)) -> MemberOut:
    return _member_out(await team_service.add_member(principal=principal, team_id=team_id, email=payload.email, role=payload.role))


@router.patch("/{team_id}/members/{user_id}", response_model=MemberOut)
async def change_member_role(team_id: uuid.UUID, user_id: uuid.UUID, payload: MemberRolePatchIn, principal: Principal = Depends(get_principal)) -> MemberOut:
    return _member_out(await team_service.change_role(principal=principal, team_id=team_id, target_user_id=user_id, role=payload.role))


@router.delete("/{team_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(team_id: uuid.UUID, user_id: uuid.UUID, principal: Principal = Depends(get_principal)) -> Response:
    await team_service.remove_member(principal=principal, team_id=team_id, target_user_id=user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
