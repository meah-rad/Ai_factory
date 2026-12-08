"""团队服务：创建、成员管理、角色变更。

权限与 404 语义：
- 所有函数先 `require_permission(..., "team:manage")` → 非成员一律 404，权限不足一律 403。
- 角色升降有两条硬规则（防止团队变成没人能管）：
  1. **只有 owner 能授予/收回 owner**；
  2. **最后一名 owner 不能被降级或移出**。
- admin 只能管理 member/viewer，不能动 owner 和另一个 admin —— 否则 admin 可以互相拆台。
"""

from __future__ import annotations

import re
import secrets
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import transaction
from app.core.errors import (
    NotFound,
    TeamMemberExists,
    TeamRoleInsufficient,
    ValidationFailed,
)
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.rbac import Role, require_permission, role_rank
from app.modules.m01_users.models.team import Team
from app.modules.m01_users.repo import team_repo, user_repo
from app.modules.m01_users.schemas.team import MemberRow
from app.modules.m01_users.service import locale_service

logger = get_logger(__name__)

_INVITABLE_ROLES: frozenset[Role] = frozenset({"admin", "member", "viewer"})


async def list_teams(principal: Principal) -> list[tuple[Team, Role]]:
    from app.core.db import get_session_factory

    async with get_session_factory()() as session:
        return await team_repo.list_for_user(session, principal.user_id)


async def create_team(
    *, principal: Principal, name: str, default_locale: str | None
) -> Team:
    cleaned = name.strip()
    if not 1 <= len(cleaned) <= 64:
        raise ValidationFailed("团队名称需 1–64 个字符", details={"field": "name"})
    locale_code = await locale_service.assert_locale(
        default_locale or principal.locale or await locale_service.default_locale()
    )

    async with transaction() as session:
        slug = await _unique_slug(session, cleaned)
        team = await team_repo.create(
            session,
            name=cleaned,
            slug=slug,
            default_locale=locale_code,
            created_by=principal.user_id,
        )
        await team_repo.add_member(
            session, team_id=team.id, user_id=principal.user_id, role="owner"
        )

    logger.info("team_created", extra={"team_id": str(team.id), "slug": slug})
    return team


async def get_team(*, principal: Principal, team_id: uuid.UUID) -> Team:
    """任何成员都能看团队信息；非成员 404。"""
    membership = principal.membership(team_id)
    if membership is None:
        raise NotFound("团队不存在")
    from app.core.db import get_session_factory

    async with get_session_factory()() as session:
        team = await team_repo.get(session, team_id)
    if team is None:
        raise NotFound("团队不存在")
    return team


async def update_team(
    *,
    principal: Principal,
    team_id: uuid.UUID,
    name: str | None,
    default_locale: str | None,
) -> Team:
    """改名/改默认语言需要 team:manage。slug 不可改（未来会被应用域名引用）。"""
    require_permission(principal, "team:manage", team_id=team_id)
    locale_code = (
        await locale_service.assert_locale(default_locale) if default_locale else None
    )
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
        await session.flush()

    return team


async def list_members(
    *, principal: Principal, team_id: uuid.UUID
) -> list[MemberRow]:
    if principal.membership(team_id) is None:
        raise NotFound("团队不存在")
    from app.core.db import get_session_factory

    async with get_session_factory()() as session:
        return await team_repo.list_members(session, team_id)


async def add_member(
    *, principal: Principal, team_id: uuid.UUID, email: str, role: str
) -> MemberRow:
    actor = require_permission(principal, "team:manage", team_id=team_id)
    target_role = _parse_role(role)
    if target_role == "owner":
        if actor.role != "owner":
            raise TeamRoleInsufficient("只有 owner 可以授予 owner", details={"role": role})
    elif target_role not in _INVITABLE_ROLES:
        raise ValidationFailed("角色不合法", details={"field": "role"})

    normalized = email.strip().lower()
    async with transaction() as session:
        user = await user_repo.get_by_email(session, normalized)
        if user is None:
            # V1.0 只支持「已注册用户直接加入团队」，邀请链接留到 V1.1
            raise NotFound(
                "该邮箱尚未注册，请让对方先注册后再添加",
                details={"email": normalized, "hint": "MEMBER_NOT_REGISTERED"},
            )
        existing = await team_repo.get_membership(session, team_id, user.id)
        if existing is not None:
            raise TeamMemberExists(details={"user_id": str(user.id)})
        await team_repo.add_member(
            session, team_id=team_id, user_id=user.id, role=target_role
        )
        members = await team_repo.list_members(session, team_id)
        added = next(m for m in members if m.user_id == user.id)

    logger.info(
        "team_member_added",
        extra={"team_id": str(team_id), "user_id": str(user.id), "role": target_role},
    )
    return added


async def change_role(
    *,
    principal: Principal,
    team_id: uuid.UUID,
    target_user_id: uuid.UUID,
    role: str,
) -> MemberRow:
    actor = require_permission(principal, "team:manage", team_id=team_id)
    new_role = _parse_role(role)

    async with transaction() as session:
        target = await team_repo.get_membership(session, team_id, target_user_id)
        if target is None:
            raise NotFound("成员不存在")
        _assert_can_manage(actor.role, target.role, new_role)
        if target.role == "owner" and new_role != "owner":
            if await team_repo.count_owners(session, team_id) <= 1:
                raise TeamRoleInsufficient(
                    "团队至少保留一名 owner", details={"team_id": str(team_id)}
                )
        await team_repo.set_role(
            session, team_id=team_id, user_id=target_user_id, role=new_role
        )
        members = await team_repo.list_members(session, team_id)
        updated = next(m for m in members if m.user_id == target_user_id)

    logger.info(
        "team_role_changed",
        extra={
            "team_id": str(team_id),
            "user_id": str(target_user_id),
            "from": target.role,
            "to": new_role,
        },
    )
    return updated


async def remove_member(
    *, principal: Principal, team_id: uuid.UUID, target_user_id: uuid.UUID
) -> None:
    is_self = target_user_id == principal.user_id
    actor = require_permission(principal, "team:manage", team_id=team_id) if not is_self else principal.membership(team_id)
    if actor is None:
        raise NotFound("团队不存在")

    async with transaction() as session:
        target = await team_repo.get_membership(session, team_id, target_user_id)
        if target is None:
            raise NotFound("成员不存在")
        if not is_self:
            _assert_can_manage(actor.role, target.role, None)
        if target.role == "owner":
            if await team_repo.count_owners(session, team_id) <= 1:
                raise TeamRoleInsufficient(
                    "团队至少保留一名 owner", details={"team_id": str(team_id)}
                )
        await team_repo.remove_member(session, team_id=team_id, user_id=target_user_id)

    logger.info(
        "team_member_removed",
        extra={"team_id": str(team_id), "user_id": str(target_user_id), "self": is_self},
    )


# ------------------------------ 内部 ------------------------------


def _parse_role(value: str) -> Role:
    if value not in {"owner", "admin", "member", "viewer"}:
        raise ValidationFailed("角色不合法", details={"field": "role"})
    return value  # type: ignore[return-value]


def _assert_can_manage(actor: Role, target: Role, new_role: Role | None) -> None:
    """admin 不能动 owner / 另一个 admin；只有 owner 能产生 owner。"""
    if actor == "owner":
        return
    if role_rank(actor) <= role_rank("admin"):
        if target in {"owner", "admin"} and target != actor:
            raise TeamRoleInsufficient("admin 不能管理 owner 或其他 admin")
        if new_role == "owner":
            raise TeamRoleInsufficient("只有 owner 可以授予 owner")


_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def _slugify(name: str) -> str:
    ascii_part = (
        name.lower().replace("_", "-").replace(" ", "-").encode("ascii", "ignore").decode()
    )
    slug = _SLUG_CLEAN_RE.sub("-", ascii_part).strip("-")
    return slug[:48] or "team"


async def _unique_slug(session: AsyncSession, name: str) -> str:
    base = _slugify(name)
    for _ in range(5):
        candidate = f"{base}-{secrets.token_hex(3)}" if base == "team" else f"{base}-{secrets.token_hex(2)}"
        if not await team_repo.slug_exists(session, candidate):
            return candidate
    raise ValidationFailed("无法生成团队标识，请换一个名称")


async def build_principal(*, user_id: uuid.UUID, team_id: uuid.UUID) -> Principal:
    """后台任务重建 Principal：后台没有请求上下文，但下游服务仍要查权限。

    只按数据库里的真实成员关系构造，降权/移出团队会立即反映到下一次调用。
    """
    from app.core.db import get_session_factory
    from app.core.principal import Membership

    async with get_session_factory()() as session:
        user = await user_repo.get_by_id(session, user_id)
        if user is None or not user.is_active:
            raise NotFound("用户不存在")
        rows = await team_repo.list_for_user(session, user_id)

    memberships = tuple(
        Membership(
            team_id=team.id,
            team_name=team.name,
            team_slug=team.slug,
            role=role,
        )
        for team, role in rows
    )
    if not any(item.team_id == team_id for item in memberships):
        raise NotFound("团队不存在")
    return Principal(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        locale=user.locale,
        memberships=memberships,
        active_team_id=team_id,
    )

async def first_team_id(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    """登录审计用：该用户所属的第一个团队。"""
    rows = await team_repo.list_for_user(session, user_id)
    return rows[0][0].id if rows else None
