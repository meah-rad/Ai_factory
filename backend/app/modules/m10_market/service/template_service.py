"""M10 模板中心（Day 22）。

内置模板在 `catalog.py`（代码常量），团队复制品在 `m10_templates`。
这里只负责：列表、详情、实例化新项目、把模板套到已有空项目、复制成团队模板。
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import transaction
from app.core.errors import TemplateNotFound, ValidationFailed
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m02_projects.models.project import Project
from app.modules.m02_projects.repo import project_repo
from app.modules.m02_projects.service import project_access
from app.modules.m02_projects.service.project_service import active_team
from app.modules.m06_workspace.service import workspace_service
from app.modules.m10_market.repo import template_repo
from app.modules.m10_market.schemas.template import (
    TemplateCopyIn,
    TemplateCreateOut,
    TemplateDetailOut,
    TemplateFileOut,
    TemplateInstantiateIn,
    TemplateInstantiateOut,
    TemplateOut,
)
from app.modules.m10_market.service import catalog


def _spec_out(spec: catalog.TemplateSpec, *, builtin: bool) -> TemplateOut:
    return TemplateOut(
        key=spec.key,
        name=spec.name,
        name_i18n={k: v for k, v in spec.name_i18n.items()},
        description_i18n={k: v for k, v in spec.description_i18n.items()},
        category=spec.category,
        tech_stack=dict(spec.tech_stack),
        skills=list(spec.skills),
        is_builtin=builtin,
        file_count=len(spec.files),
    )


def _row_out(row) -> TemplateOut:
    return TemplateOut(
        key=row.key,
        name=row.name,
        name_i18n=dict(row.name_i18n or {}),
        description_i18n=dict(row.description_i18n or {}),
        category=row.category,
        tech_stack=dict(row.tech_stack or {}),
        skills=list(row.skills or []),
        is_builtin=False,
        file_count=len(row.files or {}),
    )


def _detail_out(
    *, out: TemplateOut, files: dict[str, str]
) -> TemplateDetailOut:
    return TemplateDetailOut(
        **out.model_dump(),
        files=[
            TemplateFileOut(path=path, size=len(content.encode("utf-8")))
            for path, content in sorted(files.items())
        ],
    )


async def _resolve(
    session: AsyncSession, *, team_id: uuid.UUID, key: str
) -> tuple[TemplateOut, dict[str, str], catalog.TemplateSpec | None]:
    spec = catalog.builtin(key)
    if spec is not None:
        return _spec_out(spec, builtin=True), dict(spec.files), spec
    row = await template_repo.get(session, team_id=team_id, key=key)
    if row is None:
        raise TemplateNotFound()
    return _row_out(row), dict(row.files or {}), None


async def list_templates(
    *, principal: Principal, session: AsyncSession, category: str | None = None
) -> list[TemplateOut]:
    team_id = active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    items = [
        _spec_out(spec, builtin=True)
        for spec in catalog.builtin_list()
        if not category or spec.category == category
    ]
    rows = await template_repo.list_for_team(
        session, team_id=team_id, category=category
    )
    items.extend(_row_out(row) for row in rows)
    return items


async def get_template(
    *, principal: Principal, session: AsyncSession, key: str
) -> TemplateDetailOut:
    team_id = active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    out, files, _ = await _resolve(session, team_id=team_id, key=key)
    return _detail_out(out=out, files=files)


async def _resolve_skills(
    session: AsyncSession, *, team_id: uuid.UUID, slugs: list[str]
) -> tuple[list[str], list[str]]:
    from app.modules.m05_skills.repo import skill_repo

    found: list[str] = []
    missing: list[str] = []
    for slug in slugs:
        row = await skill_repo.get_by_slug(session, team_id=team_id, slug=slug)
        (found if row is not None else missing).append(slug)
    return found, missing


async def _write_template_files(
    session: AsyncSession,
    principal: Principal,
    project_id: uuid.UUID,
    *,
    files: dict[str, str],
    message: str,
) -> None:
    for path, content in files.items():
        await workspace_service.write_file(
            session, principal, project_id, path=path, content=content
        )
    await workspace_service.commit(session, principal, project_id, message=message)


async def _remember_template(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    key: str,
    skills: list[str],
) -> None:
    async with transaction() as tx:
        await project_repo.upsert_config(
            tx, project_id, "template", {"key": key, "skills": skills}
        )


async def instantiate(
    *,
    principal: Principal,
    session: AsyncSession,
    key: str,
    payload: TemplateInstantiateIn,
) -> TemplateInstantiateOut:
    team_id = active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)
    out, files, spec = await _resolve(session, team_id=team_id, key=key)

    from app.modules.m02_projects.service import project_service

    project: Project = await project_service.create_project(
        principal=principal,
        name=payload.name,
        description=payload.description
        or (out.description_i18n.get("zh-CN") or out.description_i18n.get("en")),
        locale=payload.locale,
        locales=payload.locales,
        tech_stack=dict(out.tech_stack),
        git_url=None,
        requirement=payload.requirement
        or (spec.default_requirement if spec is not None else None),
    )
    await workspace_service.ensure_workspace(session, principal, project.id)
    await _write_template_files(
        session,
        principal,
        project.id,
        files=files,
        message=f"chore: scaffold from template {out.key}",
    )
    found, missing = await _resolve_skills(
        session, team_id=team_id, slugs=out.skills
    )
    await _remember_template(session, project_id=project.id, key=out.key, skills=found)
    workspace = await workspace_service.get_workspace(session, principal, project.id)
    return TemplateInstantiateOut(
        project_id=project.id,
        project_slug=project.slug,
        template_key=out.key,
        files_written=len(files),
        head=workspace.head,
        skills_found=found,
        skills_missing=missing,
    )


async def initialize(
    *,
    principal: Principal,
    session: AsyncSession,
    key: str,
    project_id: uuid.UUID,
) -> TemplateInstantiateOut:
    team_id = active_team(principal)
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:write"
    )
    out, files, _ = await _resolve(session, team_id=team_id, key=key)
    await workspace_service.ensure_workspace(session, principal, project.id)

    tree = await workspace_service.list_tree(session, principal, project.id)
    existing = {item.path for item in tree.entries if item.path != ".gitignore"}
    if existing:
        raise ValidationFailed(
            "项目工作区已有文件，不能套用模板；请新建项目或先清空工作区",
            details={"files": sorted(existing)[:10]},
        )

    await _write_template_files(
        session,
        principal,
        project.id,
        files=files,
        message=f"chore: apply template {out.key}",
    )
    found, missing = await _resolve_skills(
        session, team_id=team_id, slugs=out.skills
    )
    await _remember_template(session, project_id=project.id, key=out.key, skills=found)
    workspace = await workspace_service.get_workspace(session, principal, project.id)
    return TemplateInstantiateOut(
        project_id=project.id,
        project_slug=project.slug,
        template_key=out.key,
        files_written=len(files),
        head=workspace.head,
        skills_found=found,
        skills_missing=missing,
    )


async def _unique_key(
    session: AsyncSession, *, team_id: uuid.UUID, base: str
) -> str:
    candidate = base
    for suffix in range(2, 100):
        if catalog.builtin(candidate) is None and not await template_repo.key_taken(
            session, team_id=team_id, key=candidate
        ):
            return candidate
        candidate = f"{base[:58]}-{suffix}"
    raise ValidationFailed("同名前缀的团队模板过多，请指定 key")


async def copy_template(
    *,
    principal: Principal,
    session: AsyncSession,
    key: str,
    payload: TemplateCopyIn,
) -> TemplateCreateOut:
    team_id = active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)
    out, files, _ = await _resolve(session, team_id=team_id, key=key)

    default_key = out.key if not out.is_builtin else f"{out.key}-team"
    requested_key = (payload.key or default_key).strip()
    new_key = await _unique_key(session, team_id=team_id, base=requested_key)
    new_name = (payload.name or f"{out.name}（副本）").strip()
    row = await template_repo.create(
        session,
        team_id=team_id,
        key=new_key,
        name=new_name,
        name_i18n=dict(out.name_i18n),
        description_i18n=dict(out.description_i18n),
        category=out.category,
        tech_stack=dict(out.tech_stack),
        skills=list(out.skills),
        files=files,
        created_by=principal.user_id,
    )
    await session.commit()
    return TemplateCreateOut(
        key=row.key,
        name=row.name,
        category=row.category,
        is_builtin=False,
        file_count=len(files),
    )


__all__ = [
    "copy_template",
    "get_template",
    "initialize",
    "instantiate",
    "list_templates",
]
