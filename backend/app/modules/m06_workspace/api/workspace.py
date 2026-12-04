"""M06 工作区 HTTP 接口（Day 5）。

路由都挂在 `/projects/{project_id}/workspace` 下：团队由 `X-Team-Id` 决定，
项目归属在 service 层校验 —— 跨团队一律 404，不泄漏「项目是否存在」。
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.workspace import (
    CommitIn,
    CommitOut,
    ExecIn,
    ExecOut,
    FileOut,
    FileWriteIn,
    GitDiffOut,
    GitLogOut,
    GitStatusOut,
    TreeOut,
    WorkspaceOut,
)
from ..service import workspace_service

router = APIRouter(prefix="/projects/{project_id}/workspace", tags=["workspace"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
PrincipalDep = Annotated[Principal, Depends(get_principal)]
ProjectId = uuid.UUID


@router.post("", response_model=WorkspaceOut, status_code=201)
async def ensure_workspace(
    project_id: ProjectId, session: SessionDep, principal: PrincipalDep
) -> WorkspaceOut:
    """创建工作区（幂等）：目录 + git 仓库 + .gitignore + 首个提交。"""
    return await workspace_service.ensure_workspace(session, principal, project_id)


@router.get("", response_model=WorkspaceOut)
async def get_workspace(
    project_id: ProjectId, session: SessionDep, principal: PrincipalDep
) -> WorkspaceOut:
    return await workspace_service.get_workspace(session, principal, project_id)


@router.get("/tree", response_model=TreeOut)
async def list_tree(
    project_id: ProjectId,
    session: SessionDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(max_length=512)] = "",
) -> TreeOut:
    return await workspace_service.list_tree(session, principal, project_id, path)


@router.get("/file", response_model=FileOut)
async def read_file(
    project_id: ProjectId,
    session: SessionDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(min_length=1, max_length=512)],
) -> FileOut:
    return await workspace_service.read_file(session, principal, project_id, path)


@router.put("/file", response_model=FileOut)
async def write_file(
    project_id: ProjectId,
    payload: FileWriteIn,
    session: SessionDep,
    principal: PrincipalDep,
) -> FileOut:
    return await workspace_service.write_file(
        session,
        principal,
        project_id,
        path=payload.path,
        content=payload.content,
        commit_message=payload.commit_message,
    )


@router.delete("/file", status_code=204)
async def delete_file(
    project_id: ProjectId,
    session: SessionDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(min_length=1, max_length=512)],
) -> Response:
    await workspace_service.delete_file(session, principal, project_id, path)
    return Response(status_code=204)


@router.get("/git/status", response_model=GitStatusOut)
async def git_status(
    project_id: ProjectId, session: SessionDep, principal: PrincipalDep
) -> GitStatusOut:
    return await workspace_service.git_status(session, principal, project_id)


@router.get("/git/diff", response_model=GitDiffOut)
async def git_diff(
    project_id: ProjectId,
    session: SessionDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(max_length=512)] = "",
) -> GitDiffOut:
    """未提交变更的 unified diff；不传 path 返回整个工作区。"""
    return await workspace_service.git_diff(session, principal, project_id, path=path)


@router.get("/git/log", response_model=GitLogOut)
async def git_log(
    project_id: ProjectId,
    session: SessionDep,
    principal: PrincipalDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> GitLogOut:
    return await workspace_service.git_log(session, principal, project_id, limit=limit)


@router.post("/git/commit", response_model=CommitOut)
async def git_commit(
    project_id: ProjectId,
    payload: CommitIn,
    session: SessionDep,
    principal: PrincipalDep,
) -> CommitOut:
    return await workspace_service.commit(
        session, principal, project_id, message=payload.message
    )


@router.post("/exec", response_model=ExecOut)
async def exec_command(
    project_id: ProjectId,
    payload: ExecIn,
    session: SessionDep,
    principal: PrincipalDep,
) -> ExecOut:
    """在沙箱里执行一条白名单命令（`git status`、`npm test`、`pytest` ……）。"""
    return await workspace_service.exec_command(session, principal, project_id, payload=payload)
