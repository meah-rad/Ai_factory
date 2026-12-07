"""项目接口（/api/v1/projects）。

团队上下文来自 `Principal.active_team_id`（`X-Team-Id` 头或第一个团队），
路由本身不接收 team_id —— 避免出现「路径里的团队」与「令牌里的团队」不一致时
还要额外判定的分支。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m02_projects.schemas.project import (
    ConfigOut,
    ConfigPatchIn,
    ProjectCreateIn,
    ProjectListOut,
    ProjectMemberAddIn,
    ProjectMemberListOut,
    ProjectMemberOut,
    ProjectMemberPatchIn,
    ProjectOut,
    ProjectPatchIn,
    RequirementCreateIn,
    RequirementListOut,
    RequirementOut,
)
from app.modules.m02_projects.service import project_service

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=ProjectListOut)
async def list_projects(
    status_filter: str | None = Query(default=None, alias="status", pattern=r"^(draft|active|archived)$"),
    q: str | None = Query(default=None, max_length=80),
    principal: Principal = Depends(get_principal),
) -> ProjectListOut:
    projects = await project_service.list_projects(
        principal=principal, status=status_filter, query=q
    )
    return ProjectListOut(items=[ProjectOut.model_validate(p) for p in projects])


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateIn,
    principal: Principal = Depends(get_principal),
) -> ProjectOut:
    project = await project_service.create_project(
        principal=principal,
        name=payload.name,
        description=payload.description,
        locale=payload.locale,
        locales=payload.locales,
        tech_stack=payload.tech_stack,
        git_url=payload.git_url,
        requirement=payload.requirement,
    )
    return ProjectOut.model_validate(project)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> ProjectOut:
    project = await project_service.get_project(
        principal=principal, project_id=project_id
    )
    return ProjectOut.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectPatchIn,
    principal: Principal = Depends(get_principal),
) -> ProjectOut:
    project = await project_service.update_project(
        principal=principal,
        project_id=project_id,
        name=payload.name,
        description=payload.description,
        locale=payload.locale,
        locales=payload.locales,
        tech_stack=payload.tech_stack,
        git_url=payload.git_url,
        status=payload.status,
    )
    return ProjectOut.model_validate(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> Response:
    await project_service.delete_project(principal=principal, project_id=project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/requirements", response_model=RequirementListOut)
async def list_requirements(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> RequirementListOut:
    rows = await project_service.list_requirements(
        principal=principal, project_id=project_id
    )
    return RequirementListOut(
        items=[RequirementOut.model_validate(r) for r in rows]
    )


@router.get("/{project_id}/requirements/latest", response_model=RequirementOut | None)
async def latest_requirement(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> RequirementOut | None:
    row = await project_service.latest_requirement(
        principal=principal, project_id=project_id
    )
    return RequirementOut.model_validate(row) if row else None


@router.post(
    "/{project_id}/requirements",
    response_model=RequirementOut,
    status_code=status.HTTP_201_CREATED,
)
async def append_requirement(
    project_id: uuid.UUID,
    payload: RequirementCreateIn,
    principal: Principal = Depends(get_principal),
) -> RequirementOut:
    row = await project_service.append_requirement(
        principal=principal,
        project_id=project_id,
        raw_text=payload.raw_text,
        source=payload.source,
    )
    return RequirementOut.model_validate(row)


@router.get("/{project_id}/configs", response_model=ConfigOut)
async def get_configs(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> ConfigOut:
    values = await project_service.get_configs(
        principal=principal, project_id=project_id
    )
    return ConfigOut(project_id=project_id, values=values)


@router.patch("/{project_id}/configs", response_model=ConfigOut)
async def patch_configs(
    project_id: uuid.UUID,
    payload: ConfigPatchIn,
    principal: Principal = Depends(get_principal),
) -> ConfigOut:
    values = await project_service.patch_configs(
        principal=principal, project_id=project_id, values=payload.values
    )
    return ConfigOut(project_id=project_id, values=values)


@router.get("/{project_id}/members", response_model=ProjectMemberListOut)
async def list_members(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> ProjectMemberListOut:
    items = await project_service.list_project_members(
        principal=principal, project_id=project_id
    )
    return ProjectMemberListOut(items=items)


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    project_id: uuid.UUID,
    payload: ProjectMemberAddIn,
    principal: Principal = Depends(get_principal),
) -> ProjectMemberOut:
    return await project_service.add_project_member(
        principal=principal,
        project_id=project_id,
        email=payload.email,
        role=payload.role,
    )


@router.patch("/{project_id}/members/{user_id}", response_model=ProjectMemberOut)
async def update_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ProjectMemberPatchIn,
    principal: Principal = Depends(get_principal),
) -> ProjectMemberOut:
    return await project_service.update_project_member(
        principal=principal,
        project_id=project_id,
        user_id=user_id,
        role=payload.role,
    )


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
) -> Response:
    await project_service.remove_project_member(
        principal=principal, project_id=project_id, user_id=user_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
