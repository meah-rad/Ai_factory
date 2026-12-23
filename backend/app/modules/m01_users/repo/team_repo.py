"""团队仓储：所有查询都带 team_id 条件（租户隔离的唯一落点）。"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import Role
from app.modules.m01_users.models.team import Team, TeamMember
from app.modules.m01_users.models.user import User
from app.modules.m01_users.schemas.team import MemberRow


async def list_for_user(session: AsyncSession, user_id: uuid.UUID) -> list[tuple[Team, Role]]:
    stmt = (
        select(Team, TeamMember.role)
        .join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == user_id, Team.is_active.is_(True))
        .order_by(TeamMember.created_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [(row[0], row[1]) for row in rows]


async def list_active(session: AsyncSession) -> list[Team]:
    return list((await session.scalars(select(Team).where(Team.is_active.is_(True)).order_by(Team.name))).all())


async def list_all(session: AsyncSession) -> list[Team]:
    return list((await session.scalars(select(Team).order_by(Team.name))).all())


async def get(session: AsyncSession, team_id: uuid.UUID) -> Team | None:
    return await session.get(Team, team_id)


async def slug_exists(session: AsyncSession, slug: str) -> bool:
    stmt = select(func.count()).select_from(Team).where(Team.slug == slug)
    return bool((await session.execute(stmt)).scalar_one())


async def create(session: AsyncSession, *, name: str, slug: str, default_locale: str, created_by: uuid.UUID) -> Team:
    team = Team(name=name, slug=slug, default_locale=default_locale, created_by=created_by)
    session.add(team)
    await session.flush()
    return team


async def get_membership(session: AsyncSession, team_id: uuid.UUID, user_id: uuid.UUID) -> TeamMember | None:
    stmt = select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_user_membership(session: AsyncSession, user_id: uuid.UUID) -> TeamMember | None:
    stmt = select(TeamMember).where(TeamMember.user_id == user_id).order_by(TeamMember.created_at.asc())
    return (await session.execute(stmt)).scalars().first()


async def add_member(session: AsyncSession, *, team_id: uuid.UUID, user_id: uuid.UUID, role: Role) -> TeamMember:
    member = TeamMember(team_id=team_id, user_id=user_id, role=role)
    session.add(member)
    await session.flush()
    return member


async def set_role(session: AsyncSession, *, team_id: uuid.UUID, user_id: uuid.UUID, role: Role) -> None:
    await session.execute(update(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user_id).values(role=role))


async def remove_member(session: AsyncSession, *, team_id: uuid.UUID, user_id: uuid.UUID) -> None:
    await session.execute(delete(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == user_id))


async def count_owners(session: AsyncSession, team_id: uuid.UUID) -> int:
    stmt = select(func.count()).select_from(TeamMember).where(TeamMember.team_id == team_id, TeamMember.role == "owner")
    return int((await session.execute(stmt)).scalar_one())


async def count_members(session: AsyncSession, team_id: uuid.UUID) -> int:
    stmt = select(func.count()).select_from(TeamMember).where(TeamMember.team_id == team_id)
    return int((await session.execute(stmt)).scalar_one())


async def owner_id(session: AsyncSession, team_id: uuid.UUID) -> uuid.UUID | None:
    stmt = select(TeamMember.user_id).where(TeamMember.team_id == team_id, TeamMember.role == "owner").limit(1)
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_members(session: AsyncSession, team_id: uuid.UUID) -> list[MemberRow]:
    stmt = (
        select(TeamMember.user_id, User.email, User.display_name, User.locale, TeamMember.role, TeamMember.created_at)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team_id)
        .order_by(TeamMember.created_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [MemberRow(user_id=r[0], email=r[1], display_name=r[2], locale=r[3], role=r[4], joined_at=r[5]) for r in rows]
