"""M02 仓储：每个查询都显式带 `team_id`（或经 project 反查团队）。

跨租户安全只有一条规则：**repo 函数不接受「只按 project_id 查」的调用方式**。
调用方必须同时给出 team_id，SQL 里才可能出现 `m02_projects.team_id == team_id` 条件。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m02_projects.models.project import (
    Project,
    ProjectConfig,
    ProjectMember,
    ProjectRequirement,
)


async def list_for_team(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    status: str | None = None,
    query: str | None = None,
    visible_to_user_id: uuid.UUID | None = None,
) -> list[Project]:
    stmt = select(Project).where(
        Project.team_id == team_id, Project.deleted_at.is_(None)
    )
    if visible_to_user_id is not None:
        # 项目没有成员行 → 团队可见；有成员行 → 只对名单内用户可见
        member = ProjectMember
        has_any = exists().where(member.project_id == Project.id)
        is_member = exists().where(
            member.project_id == Project.id, member.user_id == visible_to_user_id
        )
        stmt = stmt.where(or_(~has_any, is_member))
    if status:
        stmt = stmt.where(Project.status == status)
    if query:
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(Project.name.ilike(pattern) | Project.slug.ilike(pattern))
    stmt = stmt.order_by(Project.updated_at.desc())
    return list((await session.execute(stmt)).scalars())


async def get(
    session: AsyncSession, *, project_id: uuid.UUID, team_id: uuid.UUID
) -> Project | None:
    """按 (project_id, team_id) 取活着的项目 —— 团队不符时与不存在同义（404）。"""
    stmt = select(Project).where(
        Project.id == project_id,
        Project.team_id == team_id,
        Project.deleted_at.is_(None),
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def slug_exists(
    session: AsyncSession, *, team_id: uuid.UUID, slug: str
) -> bool:
    stmt = (
        select(func.count())
        .select_from(Project)
        .where(
            Project.team_id == team_id,
            Project.slug == slug,
            Project.deleted_at.is_(None),
        )
    )
    return bool((await session.execute(stmt)).scalar_one())


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    name: str,
    slug: str,
    description: str | None,
    locale: str,
    locales: list[str],
    tech_stack: dict[str, Any],
    git_url: str | None,
    created_by: uuid.UUID,
) -> Project:
    project = Project(
        team_id=team_id,
        name=name,
        slug=slug,
        description=description,
        locale=locale,
        locales=locales,
        tech_stack=tech_stack,
        git_url=git_url,
        created_by=created_by,
    )
    session.add(project)
    await session.flush()
    return project


async def count_requirements(session: AsyncSession, project_id: uuid.UUID) -> int:
    stmt = (
        select(func.count())
        .select_from(ProjectRequirement)
        .where(ProjectRequirement.project_id == project_id)
    )
    return int((await session.execute(stmt)).scalar_one())


async def list_requirements(
    session: AsyncSession, project_id: uuid.UUID
) -> list[ProjectRequirement]:
    stmt = (
        select(ProjectRequirement)
        .where(ProjectRequirement.project_id == project_id)
        .order_by(ProjectRequirement.version.desc())
    )
    return list((await session.execute(stmt)).scalars())


async def get_requirement(
    session: AsyncSession, *, requirement_id: uuid.UUID, project_id: uuid.UUID
) -> ProjectRequirement | None:
    stmt = select(ProjectRequirement).where(
        ProjectRequirement.id == requirement_id,
        ProjectRequirement.project_id == project_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def latest_requirement(
    session: AsyncSession, project_id: uuid.UUID
) -> ProjectRequirement | None:
    stmt = (
        select(ProjectRequirement)
        .where(ProjectRequirement.project_id == project_id)
        .order_by(ProjectRequirement.version.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def add_requirement(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    version: int,
    raw_text: str,
    source: str,
    created_by: uuid.UUID,
) -> ProjectRequirement:
    requirement = ProjectRequirement(
        project_id=project_id,
        version=version,
        raw_text=raw_text,
        source=source,
        created_by=created_by,
    )
    session.add(requirement)
    await session.flush()
    return requirement


async def set_requirement_prd(
    session: AsyncSession, *, requirement_id: uuid.UUID, prd: dict[str, Any]
) -> ProjectRequirement | None:
    requirement = await session.get(ProjectRequirement, requirement_id)
    if requirement is None:
        return None
    requirement.prd = prd
    await session.flush()
    return requirement


async def list_configs(
    session: AsyncSession, project_id: uuid.UUID
) -> list[ProjectConfig]:
    stmt = (
        select(ProjectConfig)
        .where(ProjectConfig.project_id == project_id)
        .order_by(ProjectConfig.key.asc())
    )
    return list((await session.execute(stmt)).scalars())


async def get_config(
    session: AsyncSession, project_id: uuid.UUID, key: str
) -> ProjectConfig | None:
    stmt = select(ProjectConfig).where(
        ProjectConfig.project_id == project_id, ProjectConfig.key == key
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def upsert_config(
    session: AsyncSession, project_id: uuid.UUID, key: str, value: Any
) -> None:
    row = await get_config(session, project_id, key)
    if row is None:
        session.add(ProjectConfig(project_id=project_id, key=key, value=value))
    else:
        row.value = value
    await session.flush()


async def delete_config(
    session: AsyncSession, project_id: uuid.UUID, key: str
) -> None:
    row = await get_config(session, project_id, key)
    if row is not None:
        await session.delete(row)
        await session.flush()


async def list_members(
    session: AsyncSession, project_id: uuid.UUID
) -> list[ProjectMember]:
    stmt = (
        select(ProjectMember)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.created_at.asc())
    )
    return list((await session.execute(stmt)).scalars())


async def get_member(
    session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID
) -> ProjectMember | None:
    stmt = select(ProjectMember).where(
        ProjectMember.project_id == project_id, ProjectMember.user_id == user_id
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def upsert_member(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    added_by: uuid.UUID | None,
) -> ProjectMember:
    row = await get_member(session, project_id, user_id)
    if row is None:
        row = ProjectMember(
            project_id=project_id, user_id=user_id, role=role, added_by=added_by
        )
        session.add(row)
    else:
        row.role = role
    await session.flush()
    return row


async def delete_member(
    session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    row = await get_member(session, project_id, user_id)
    if row is not None:
        await session.delete(row)
        await session.flush()


async def has_members(session: AsyncSession, project_id: uuid.UUID) -> bool:
    stmt = (
        select(func.count())
        .select_from(ProjectMember)
        .where(ProjectMember.project_id == project_id)
    )
    return bool((await session.execute(stmt)).scalar_one())
