"""团队服务：平台团队管理、一次性入组与团队角色管理。"""

from __future__ import annotations

import re
import secrets
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import transaction
from app.core.errors import Conflict, NotFound, TeamMemberExists, TeamRoleInsufficient, ValidationFailed
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.rbac import Role, require_permission
from app.modules.m01_users.models.team import Team
from app.modules.m01_users.repo import team_repo, user_repo
from app.modules.m01_users.schemas.team import MemberRow
from app.modules.m01_users.service import locale_service

logger = get_logger(__name__)
_INVITABLE_ROLES: frozenset[Role] = frozenset({"admin", "member", "viewer"})


def _require_superadmin(principal: Principal) -> None:
    if not principal.is_superadmin:
        raise TeamRoleInsufficient("仅平台超管可以管理团队")


def _can_access_team(principal: Principal, team_id: uuid.UUID) -> bool:
    return principal.is_superadmin or principal.membership(team_id) is not None


async def list_teams(principal: Principal) -> list[tuple[Team, str]]:
    from app.core.db import get_session_factory
    async with get_session_factory()() as session:
        if principal.is_superadmin:
            return [(team, "platform_admin") for team in await team_repo.list_all(session)]
        return await team_repo.list_for_user(session, principal.user_id)


async def list_available_teams(*, principal: Principal) -> list[Team]:
    from app.core.db import get_session_factory
    async with get_session_factory()() as session:
        if await team_repo.get_user_membership(session, principal.user_id) is not None:
            return []
        return await team_repo.list_active(session)


async def join_team(*, principal: Principal, team_id: uuid.UUID) -> tuple[Team, Role]:
    async with transaction() as session:
        if await team_repo.get_user_membership(session, principal.user_id) is not None:
            raise Conflict("加入团队后不可更换团队")
        team = await team_repo.get(session, team_id)
        if team is None or not team.is_active:
            raise NotFound("团队不存在或已停用")
        try:
            await team_repo.add_member(session, team_id=team_id, user_id=principal.user_id, role="member")
        except Exception as exc:
            # 数据库唯一约束是并发注册/入组时的最终防线。
            if "uq_m01_team_members_user_id" in str(exc):
                raise Conflict("加入团队后不可更换团队") from exc
            raise
    logger.info("team_joined", extra={"team_id": str(team_id), "user_id": str(principal.user_id)})
    return team, "member"


async def create_team(*, principal: Principal, name: str, default_locale: str | None) -> Team:
    _require_superadmin(principal)
    cleaned = name.strip()
    if not 1 <= len(cleaned) <= 64:
        raise ValidationFailed("团队名称需 1–64 个字符", details={"field": "name"})
    locale_code = await locale_service.assert_locale(default_locale or principal.locale or await locale_service.default_locale())
    async with transaction() as session:
        slug = await _unique_slug(session, cleaned)
        # 新团队不把超管写入成员表；无成员时由超管作为虚拟代管管理员。
        team = await team_repo.create(session, name=cleaned, slug=slug, default_locale=locale_code, created_by=principal.user_id)
    logger.info("team_created", extra={"team_id": str(team.id), "slug": slug, "created_by": str(principal.user_id)})
    return team


async def get_team(*, principal: Principal, team_id: uuid.UUID) -> Team:
    if not _can_access_team(principal, team_id):
        raise NotFound("团队不存在")
    from app.core.db import get_session_factory
    async with get_session_factory()() as session:
        team = await team_repo.get(session, team_id)
    if team is None:
        raise NotFound("团队不存在")
    return team


async def update_team(*, principal: Principal, team_id: uuid.UUID, name: str | None, default_locale: str | None, is_active: bool | None = None) -> Team:
    if principal.is_superadmin:
        pass
    else:
        require_permission(principal, "team:manage", team_id=team_id)
    locale_code = await locale_service.assert_locale(default_locale) if default_locale else None
    cleaned = name.strip() if name is not None else None
    if cleaned is not None and not 1 <= len(cleaned) <= 64:
        raise ValidationFailed("团队名称需 1–64 个字符", details={"field": "name"})
    async with transaction() as session:
        team = await team_repo.get(session, team_id)
        if team is None:
            raise NotFound("团队不存在")
        if cleaned is not None:
            team.name = cleaned
        if locale_code is not None:
            team.default_locale = locale_code
        if is_active is not None:
            team.is_active = is_active
        await session.flush()
    return team


async def delete_team(*, principal: Principal, team_id: uuid.UUID) -> None:
    _require_superadmin(principal)
    async with transaction() as session:
        team = await team_repo.get(session, team_id)
        if team is None:
            raise NotFound("团队不存在")
        team.is_active = False
        await session.flush()
    logger.info("team_disabled", extra={"team_id": str(team_id), "user_id": str(principal.user_id)})


async def list_members(*, principal: Principal, team_id: uuid.UUID) -> list[MemberRow]:
    if not _can_access_team(principal, team_id):
        raise NotFound("团队不存在")
    from app.core.db import get_session_factory
    async with get_session_factory()() as session:
        return await team_repo.list_members(session, team_id)


async def transfer_admin(*, principal: Principal, team_id: uuid.UUID, target_user_id: uuid.UUID) -> MemberRow:
    _require_superadmin(principal)
    async with transaction() as session:
        team = await team_repo.get(session, team_id)
        if team is None:
            raise NotFound("团队不存在")
        target = await team_repo.get_membership(session, team_id, target_user_id)
        if target is None:
            raise NotFound("目标用户不是该团队成员")
        current_owner = await team_repo.owner_id(session, team_id)
        if current_owner and current_owner != target_user_id:
            await team_repo.set_role(session, team_id=team_id, user_id=current_owner, role="member")
        await team_repo.set_role(session, team_id=team_id, user_id=target_user_id, role="owner")
        updated = next(row for row in await team_repo.list_members(session, team_id) if row.user_id == target_user_id)
    logger.info("team_admin_transferred", extra={"team_id": str(team_id), "from_user_id": str(current_owner) if current_owner else None, "to_user_id": str(target_user_id)})
    return updated


async def add_member(*, principal: Principal, team_id: uuid.UUID, email: str, role: str) -> MemberRow:
    actor = require_permission(principal, "team:manage", team_id=team_id)
    if role == "owner":
        raise TeamRoleInsufficient("团队管理员只能由平台超管转让")
    if role not in _INVITABLE_ROLES:
        raise ValidationFailed("角色不合法", details={"field": "role"})
    normalized = email.strip().lower()
    async with transaction() as session:
        user = await user_repo.get_by_email(session, normalized)
        if user is None:
            raise NotFound("用户不存在，请让对方先注册")
        if await team_repo.get_user_membership(session, user.id) is not None:
            raise TeamMemberExists()
        await team_repo.add_member(session, team_id=team_id, user_id=user.id, role=role)  # type: ignore[arg-type]
        updated = next(row for row in await team_repo.list_members(session, team_id) if row.user_id == user.id)
    logger.info("team_member_added", extra={"team_id": str(team_id), "user_id": str(user.id), "role": role, "actor": str(principal.user_id), "actor_role": actor.role})
    return updated


async def change_role(*, principal: Principal, team_id: uuid.UUID, target_user_id: uuid.UUID, role: str) -> MemberRow:
    actor = require_permission(principal, "team:manage", team_id=team_id)
    if role == "owner":
        raise TeamRoleInsufficient("团队管理员只能由平台超管转让")
    if role not in _INVITABLE_ROLES:
        raise ValidationFailed("角色不合法", details={"field": "role"})
    async with transaction() as session:
        target = await team_repo.get_membership(session, team_id, target_user_id)
        if target is None:
            raise NotFound("成员不存在")
        if target.role == "owner":
            raise TeamRoleInsufficient("团队管理员只能由平台超管转让")
        if actor.role != "owner" and role == "admin" and target.role == "admin":
            raise TeamRoleInsufficient("admin 不能管理其他 admin")
        await team_repo.set_role(session, team_id=team_id, user_id=target_user_id, role=role)  # type: ignore[arg-type]
        updated = next(row for row in await team_repo.list_members(session, team_id) if row.user_id == target_user_id)
    return updated


async def remove_member(*, principal: Principal, team_id: uuid.UUID, target_user_id: uuid.UUID) -> None:
    # 入组是一次性选择，任何普通用户（包括团队管理员）都不能通过退出再换团队。
    if not principal.is_superadmin:
        require_permission(principal, "team:manage", team_id=team_id)
    raise Conflict("加入团队后不可退出或更换团队")


_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def _slugify(name: str) -> str:
    ascii_part = name.lower().replace("_", "-").replace(" ", "-").encode("ascii", "ignore").decode()
    return _SLUG_CLEAN_RE.sub("-", ascii_part).strip("-")[:48] or "team"


async def _unique_slug(session: AsyncSession, name: str) -> str:
    base = _slugify(name)
    for _ in range(5):
        candidate = f"{base}-{secrets.token_hex(3)}" if base == "team" else f"{base}-{secrets.token_hex(2)}"
        if not await team_repo.slug_exists(session, candidate):
            return candidate
    raise ValidationFailed("无法生成团队标识，请换一个名称")


async def platform_teams(*, principal: Principal) -> list[tuple[Team, uuid.UUID | None, int]]:
    _require_superadmin(principal)
    from app.core.db import get_session_factory
    async with get_session_factory()() as session:
        teams = await team_repo.list_all(session)
        return [(team, await team_repo.owner_id(session, team.id), await team_repo.count_members(session, team.id)) for team in teams]


async def build_principal(*, user_id: uuid.UUID, team_id: uuid.UUID) -> Principal:
    from app.core.db import get_session_factory
    from app.core.principal import Membership
    async with get_session_factory()() as session:
        user = await user_repo.get_by_id(session, user_id)
        if user is None or not user.is_active:
            raise NotFound("用户不存在")
        rows = await team_repo.list_for_user(session, user_id)
    memberships = tuple(Membership(team_id=team.id, team_name=team.name, team_slug=team.slug, role=role) for team, role in rows)
    if not any(item.team_id == team_id for item in memberships):
        raise NotFound("团队不存在")
    return Principal(user_id=user.id, email=user.email, display_name=user.display_name, locale=user.locale, memberships=memberships, active_team_id=team_id)


async def first_team_id(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    rows = await team_repo.list_for_user(session, user_id)
    return rows[0][0].id if rows else None
