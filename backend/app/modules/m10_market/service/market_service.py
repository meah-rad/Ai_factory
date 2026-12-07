"""M10 应用市场服务（Day 23，ADR-039）。

边界：M10 只存“上架了什么”，不算指标。卡片上的本周 UV / 周环比 / 潜力评分
由 M11 的 `/analytics/team` 提供，前端按 project_id 合并（M10 不反向依赖 M11）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import MarketAppNotFound, ValidationFailed
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m02_projects.service import project_access, project_service
from app.modules.m06_workspace.service import workspace_service
from app.modules.m08_release.repo import deploy_repo
from app.modules.m10_market.repo import market_repo
from app.modules.m10_market.schemas.market import (
    MarketAppIn,
    MarketAppOut,
    MarketAppPatchIn,
    MarketCloneIn,
    MarketCloneOut,
)


def _url(deployment) -> str | None:
    if deployment is None:
        return None
    return deployment.url


def _out(row, name: str, slug: str, deployment) -> MarketAppOut:
    return MarketAppOut(
        id=row.id,
        project_id=row.project_id,
        project_name=name,
        project_slug=slug,
        deployment_id=row.deployment_id,
        url=_url(deployment),
        title_i18n=dict(row.title_i18n or {}),
        summary_i18n=dict(row.summary_i18n or {}),
        visibility=row.visibility,
        is_active=row.is_active,
        view_count=row.view_count,
        install_count=row.install_count,
        published_at=row.published_at,
        updated_at=row.updated_at,
    )


def _is_manager(principal: Principal, team_id: uuid.UUID) -> bool:
    membership = principal.membership(team_id)
    return membership is not None and membership.role in ("owner", "admin")


def _can_see(principal: Principal, row, team_id: uuid.UUID) -> bool:
    if row.visibility == "team":
        return True
    return row.published_by == principal.user_id or _is_manager(principal, team_id)


async def _deployment_for(session: AsyncSession, row) -> Any:
    if row.deployment_id is None:
        return None
    return await deploy_repo.get_deployment(
        session, deployment_id=row.deployment_id, team_id=row.team_id
    )


async def _latest_deployed(session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID):
    rows = await deploy_repo.list_for_project(
        session, team_id=team_id, project_id=project_id, limit=20
    )
    for item in rows:
        if item.status == "deployed":
            return item
    return rows[0] if rows else None


async def list_apps(
    principal: Principal,
    session: AsyncSession,
    *,
    query: str | None = None,
    include_inactive: bool = False,
) -> list[MarketAppOut]:
    if principal.active_team_id is None:
        raise ValidationFailed("请先选择团队")
    team_id = principal.active_team_id
    require_permission(principal, "project:read", team_id=team_id)
    manager = _is_manager(principal, team_id)
    rows = await market_repo.list_for_team(
        session,
        team_id=team_id,
        include_inactive=include_inactive and manager,
        query=query,
    )
    result: list[MarketAppOut] = []
    for row, name, slug in rows:
        if not _can_see(principal, row, team_id):
            continue
        result.append(_out(row, name, slug, await _deployment_for(session, row)))
    return result


async def get_app(
    principal: Principal,
    session: AsyncSession,
    app_id: uuid.UUID,
    *,
    count_view: bool = True,
) -> MarketAppOut:
    team_id = _team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    row = await market_repo.get(session, team_id=team_id, app_id=app_id)
    if row is None:
        raise MarketAppNotFound()
    if not row.is_active:
        raise MarketAppNotFound()
    if not _can_see(principal, row, team_id):
        raise MarketAppNotFound()
    if count_view:
        await market_repo.increment_view(session, row)
        await session.commit()
    project = await project_access.require_project_permission(
        session, principal, row.project_id, "project:read"
    )
    return _out(row, project.name, project.slug, await _deployment_for(session, row))


async def publish(
    principal: Principal, session: AsyncSession, payload: MarketAppIn
) -> MarketAppOut:
    team_id = _team(principal)
    project = await project_access.require_project_permission(
        session, principal, payload.project_id, "project:write"
    )
    if project.team_id != team_id:
        raise MarketAppNotFound()
    deployment = None
    if payload.deployment_id is not None:
        deployment = await deploy_repo.get_deployment(
            session, deployment_id=payload.deployment_id, team_id=team_id
        )
        if deployment is None or deployment.project_id != project.id:
            raise ValidationFailed("部署不属于该项目")
    else:
        deployment = await _latest_deployed(
            session, team_id=team_id, project_id=project.id
        )
    existing = await market_repo.get_by_project(
        session, team_id=team_id, project_id=project.id
    )
    if existing is None:
        row = await market_repo.create(
            session,
            team_id=team_id,
            project_id=project.id,
            deployment_id=deployment.id if deployment else None,
            title_i18n=payload.title_i18n,
            summary_i18n=payload.summary_i18n,
            visibility=payload.visibility,
            published_by=principal.user_id,
        )
    else:
        row = existing
        row.title_i18n = payload.title_i18n
        row.summary_i18n = payload.summary_i18n
        row.visibility = payload.visibility
        row.deployment_id = deployment.id if deployment else None
        row.is_active = True
        row.published_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(row)
    return _out(row, project.name, project.slug, deployment)


async def update_app(
    principal: Principal,
    session: AsyncSession,
    app_id: uuid.UUID,
    payload: MarketAppPatchIn,
) -> MarketAppOut:
    team_id = _team(principal)
    row = await market_repo.get(session, team_id=team_id, app_id=app_id)
    if row is None:
        raise MarketAppNotFound()
    await project_access.require_project_permission(
        session, principal, row.project_id, "project:write"
    )
    if payload.title_i18n is not None:
        row.title_i18n = payload.title_i18n
    if payload.summary_i18n is not None:
        row.summary_i18n = payload.summary_i18n
    if payload.visibility is not None:
        row.visibility = payload.visibility
    await session.commit()
    await session.refresh(row)
    project = await project_access.require_project_permission(
        session, principal, row.project_id, "project:read"
    )
    return _out(row, project.name, project.slug, await _deployment_for(session, row))


async def set_active(
    principal: Principal, session: AsyncSession, app_id: uuid.UUID, *, active: bool
) -> MarketAppOut:
    team_id = _team(principal)
    row = await market_repo.get(session, team_id=team_id, app_id=app_id)
    if row is None:
        raise MarketAppNotFound()
    project = await project_access.require_project_permission(
        session, principal, row.project_id, "project:write"
    )
    row.is_active = active
    await session.commit()
    await session.refresh(row)
    return _out(row, project.name, project.slug, await _deployment_for(session, row))


async def clone(
    principal: Principal,
    session: AsyncSession,
    app_id: uuid.UUID,
    payload: MarketCloneIn,
) -> MarketCloneOut:
    team_id = _team(principal)
    row = await market_repo.get(session, team_id=team_id, app_id=app_id)
    if row is None or not row.is_active or not _can_see(principal, row, team_id):
        raise MarketAppNotFound()
    require_permission(principal, "project:write", team_id=team_id)
    source = await project_access.require_project_permission(
        session, principal, row.project_id, "project:read"
    )
    source_tree = await workspace_service.list_tree(session, principal, source.id)
    files: list[tuple[str, str]] = []
    skipped = 0
    for entry in source_tree.entries:
        if entry.kind != "file":
            continue
        try:
            item = await workspace_service.read_file(session, principal, source.id, entry.path)
        except Exception:
            skipped += 1
            continue
        files.append((entry.path, item.content))
        if len(files) >= 200:
            break

    title = payload.name or dict(row.title_i18n).get("zh-CN") or source.name
    name = f"{title}（副本）"
    project = await project_service.create_project(
        principal=principal,
        name=name,
        description=payload.description,
        locale=None,
        locales=[],
        tech_stack=dict(source.tech_stack or {}),
        git_url=None,
        requirement=None,
    )
    await workspace_service.ensure_workspace(session, principal, project.id)
    for path, content in files:
        await workspace_service.write_file(
            session, principal, project.id, path=path, content=content
        )
    if files:
        await workspace_service.commit(
            session,
            principal,
            project.id,
            message=f"chore: copy app files from market entry {row.id}",
        )
    await market_repo.increment_install(session, row)
    await session.commit()
    return MarketCloneOut(
        project_id=project.id,
        project_slug=project.slug,
        files_copied=len(files),
    )


def _team(principal: Principal) -> uuid.UUID:
    if principal.active_team_id is None:
        raise ValidationFailed("请先选择团队")
    return principal.active_team_id
