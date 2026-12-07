"""M05 仓储（Day 10）。团队隔离在每个查询里显式带上 team_id。"""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m05_skills.models.skill import ProjectSkill, Skill, SkillVersion


async def list_for_team(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    enabled: bool | None = None,
    category: str | None = None,
    q: str | None = None,
    limit: int = 100,
) -> list[Skill]:
    stmt = select(Skill).where(Skill.team_id == team_id)
    if enabled is not None:
        stmt = stmt.where(Skill.enabled.is_(enabled))
    if category:
        stmt = stmt.where(Skill.category == category)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Skill.name.ilike(pattern),
                Skill.slug.ilike(pattern),
                Skill.description.ilike(pattern),
            )
        )
    stmt = stmt.order_by(Skill.category.asc(), Skill.name.asc()).limit(limit)
    return list((await session.scalars(stmt)).all())


async def get(session: AsyncSession, *, skill_id: uuid.UUID, team_id: uuid.UUID) -> Skill | None:
    """**只按 (id, team_id) 查**：另一个团队的 Skill 与不存在同义。"""
    stmt = select(Skill).where(Skill.id == skill_id, Skill.team_id == team_id)
    return await session.scalar(stmt)


async def get_by_slug(session: AsyncSession, *, team_id: uuid.UUID, slug: str) -> Skill | None:
    stmt = select(Skill).where(Skill.team_id == team_id, Skill.slug == slug)
    return await session.scalar(stmt)


async def list_by_slugs(
    session: AsyncSession, *, team_id: uuid.UUID, slugs: list[str]
) -> list[Skill]:
    if not slugs:
        return []
    stmt = select(Skill).where(Skill.team_id == team_id, Skill.slug.in_(slugs))
    return list((await session.scalars(stmt)).all())


async def create(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    slug: str,
    name: str,
    category: str,
    description: str,
    enabled: bool,
    manifest: dict,
    content: str,
    checksum: str,
    created_by: uuid.UUID | None,
) -> tuple[Skill, SkillVersion]:
    skill = Skill(
        team_id=team_id,
        slug=slug,
        name=name,
        category=category,
        description=description,
        enabled=enabled,
        current_version=1,
        created_by=created_by,
    )
    session.add(skill)
    await session.flush()
    version = SkillVersion(
        skill_id=skill.id,
        version=1,
        manifest=manifest,
        content=content,
        checksum=checksum,
        created_by=created_by,
    )
    session.add(version)
    await session.flush()
    return skill, version


async def latest_version(session: AsyncSession, skill_id: uuid.UUID) -> SkillVersion | None:
    stmt = (
        select(SkillVersion)
        .where(SkillVersion.skill_id == skill_id)
        .order_by(SkillVersion.version.desc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def get_version(session: AsyncSession, *, skill_id: uuid.UUID, version: int) -> SkillVersion | None:
    stmt = select(SkillVersion).where(
        SkillVersion.skill_id == skill_id, SkillVersion.version == version
    )
    return await session.scalar(stmt)


async def find_by_checksum(
    session: AsyncSession, *, skill_id: uuid.UUID, checksum: str
) -> SkillVersion | None:
    """同内容重复发布在服务层应报「已存在」，而不是撞唯一约束变成 500。"""
    stmt = select(SkillVersion).where(
        SkillVersion.skill_id == skill_id, SkillVersion.checksum == checksum
    )
    return await session.scalar(stmt)


async def list_versions(session: AsyncSession, skill_id: uuid.UUID) -> list[SkillVersion]:
    stmt = (
        select(SkillVersion)
        .where(SkillVersion.skill_id == skill_id)
        .order_by(SkillVersion.version.desc())
    )
    return list((await session.scalars(stmt)).all())


async def max_version(session: AsyncSession, skill_id: uuid.UUID) -> int:
    stmt = select(func.max(SkillVersion.version)).where(SkillVersion.skill_id == skill_id)
    return int(await session.scalar(stmt) or 0)


async def add_version(
    session: AsyncSession,
    *,
    skill_id: uuid.UUID,
    version: int,
    manifest: dict,
    content: str,
    checksum: str,
    created_by: uuid.UUID | None,
) -> SkillVersion:
    row = SkillVersion(
        skill_id=skill_id,
        version=version,
        manifest=manifest,
        content=content,
        checksum=checksum,
        created_by=created_by,
    )
    session.add(row)
    await session.flush()
    return row


async def set_meta(
    session: AsyncSession,
    skill: Skill,
    *,
    name: str | None = None,
    category: str | None = None,
    description: str | None = None,
    enabled: bool | None = None,
    current_version: int | None = None,
) -> Skill:
    if name is not None:
        skill.name = name
    if category is not None:
        skill.category = category
    if description is not None:
        skill.description = description
    if enabled is not None:
        skill.enabled = enabled
    if current_version is not None:
        skill.current_version = current_version
    await session.flush()
    return skill


async def delete(session: AsyncSession, skill: Skill) -> None:
    await session.delete(skill)


async def list_project_skills(
    session: AsyncSession, *, project_id: uuid.UUID
) -> list[tuple[ProjectSkill, Skill]]:
    stmt = (
        select(ProjectSkill, Skill)
        .join(Skill, Skill.id == ProjectSkill.skill_id)
        .where(ProjectSkill.project_id == project_id)
        .order_by(Skill.name.asc())
    )
    return [(binding, skill) for binding, skill in (await session.execute(stmt)).all()]


async def get_project_skill(
    session: AsyncSession, *, project_id: uuid.UUID, skill_id: uuid.UUID
) -> ProjectSkill | None:
    stmt = select(ProjectSkill).where(
        ProjectSkill.project_id == project_id, ProjectSkill.skill_id == skill_id
    )
    return (await session.execute(stmt)).scalars().one_or_none()


async def upsert_project_skill(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    skill_id: uuid.UUID,
    pinned_version: int | None,
    enabled: bool,
    created_by: uuid.UUID | None,
) -> ProjectSkill:
    binding = await get_project_skill(
        session, project_id=project_id, skill_id=skill_id
    )
    if binding is None:
        binding = ProjectSkill(
            project_id=project_id,
            skill_id=skill_id,
            pinned_version=pinned_version,
            enabled=enabled,
            created_by=created_by,
        )
        session.add(binding)
    else:
        binding.pinned_version = pinned_version
        binding.enabled = enabled
    await session.flush()
    return binding


async def delete_project_skill(
    session: AsyncSession, *, project_id: uuid.UUID, skill_id: uuid.UUID
) -> bool:
    binding = await get_project_skill(
        session, project_id=project_id, skill_id=skill_id
    )
    if binding is None:
        return False
    await session.delete(binding)
    return True
