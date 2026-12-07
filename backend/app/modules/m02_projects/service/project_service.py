"""M02 项目服务：项目生命周期 + 需求版本栈 + 项目配置。

三条业务规则（都在这里，不散落到路由）：
1. **项目属于团队**：所有入口先取 `principal.active_team_id`，再用 `require_permission`
   判定；跨团队访问与不存在同义（404）。
2. **状态机**：`draft → active → archived`，`archived` 只能被 `active` 恢复，
   归档后一切内容修改返回 409 `PROJECT_ARCHIVED`（删除与恢复除外）。
3. **需求只追加**：`append_requirement()` 是唯一写入口，版本号 = 现有最大 + 1；
   首次落需求时 `draft → active`（有需求才算进入开发）。
"""

from __future__ import annotations

import re
import secrets
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory, transaction
from app.core.errors import (
    NotFound,
    ProjectArchived,
    ProjectNotFound,
    ProjectSlugTaken,
    TeamRequired,
    ValidationFailed,
)
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m01_users.service import locale_service
from app.modules.m01_users.models.user import User
from app.modules.m01_users.repo import team_repo
from app.modules.m02_projects.models.project import (
    Project,
    ProjectMember,
    ProjectRequirement,
)
from app.modules.m02_projects.repo import project_repo
from app.modules.m02_projects.schemas.project import ProjectMemberOut
from app.modules.m02_projects.service import project_access

logger = get_logger(__name__)

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")
_GIT_URL_RE = re.compile(
    r"^(https?://[^\s]+|ssh://[^\s]+|git@[A-Za-z0-9._-]+:[^\s]+)$"
)
_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"active", "archived"}),
    "active": frozenset({"archived"}),
    "archived": frozenset({"active"}),
}


def active_team(principal: Principal) -> uuid.UUID:
    team_id = principal.active_team_id
    if team_id is None:
        raise TeamRequired()
    return team_id


# ------------------------------ 查询 ------------------------------


async def list_projects(
    *, principal: Principal, status: str | None = None, query: str | None = None
) -> list[Project]:
    team_id = active_team(principal)
    membership = require_permission(principal, "project:read", team_id=team_id)
    visible_to = None if membership.role in {"owner", "admin"} else principal.user_id
    async with get_session_factory()() as session:
        return await project_repo.list_for_team(
            session,
            team_id=team_id,
            status=status,
            query=query,
            visible_to_user_id=visible_to,
        )


async def get_project(*, principal: Principal, project_id: uuid.UUID) -> Project:
    async with get_session_factory()() as session:
        return await project_access.require_project_permission(
            session, principal, project_id, "project:read"
        )


# ------------------------------ 写入 ------------------------------


async def create_project(
    *,
    principal: Principal,
    name: str,
    description: str | None,
    locale: str | None,
    locales: list[str],
    tech_stack: dict[str, Any],
    git_url: str | None,
    requirement: str | None,
) -> Project:
    team_id = active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValidationFailed("项目名称不能为空", details={"field": "name"})
    locale_code = await locale_service.assert_locale(
        locale or principal.locale or await locale_service.default_locale()
    )
    locales_codes = await _assert_locales(locales, fallback=[locale_code])
    _assert_git_url(git_url)
    requirement_text = requirement.strip() if requirement else None
    if requirement is not None and not requirement_text:
        raise ValidationFailed("需求内容不能为空", details={"field": "requirement"})

    async with transaction() as session:
        slug = await _unique_slug(session, team_id=team_id, name=cleaned_name)
        project = await project_repo.create(
            session,
            team_id=team_id,
            name=cleaned_name,
            slug=slug,
            description=description,
            locale=locale_code,
            locales=locales_codes,
            tech_stack=tech_stack,
            git_url=git_url,
            created_by=principal.user_id,
        )
        if requirement_text:
            await project_repo.add_requirement(
                session,
                project_id=project.id,
                version=1,
                raw_text=requirement_text,
                source="user",
                created_by=principal.user_id,
            )
            project.status = "active"
            await session.flush()

    logger.info(
        "project_created",
        extra={"project_id": str(project.id), "team_id": str(team_id), "slug": slug},
    )
    return project


async def update_project(
    *,
    principal: Principal,
    project_id: uuid.UUID,
    name: str | None,
    description: str | None,
    locale: str | None,
    locales: list[str] | None,
    tech_stack: dict[str, Any] | None,
    git_url: str | None,
    status: str | None,
) -> Project:
    team_id = active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    if name is not None and not name.strip():
        raise ValidationFailed("项目名称不能为空", details={"field": "name"})
    locale_code = await locale_service.assert_locale(locale) if locale else None
    locales_codes = (
        await _assert_locales(locales, fallback=[]) if locales is not None else None
    )
    _assert_git_url(git_url)

    async with transaction() as session:
        project = await project_access.require_project_permission(
            session, principal, project_id, "project:write"
        )

        # 只有「状态流转」和「删除」能在归档后发生
        content_changes = any(
            value is not None
            for value in (name, description, locale, locales, tech_stack, git_url)
        )
        if project.status == "archived" and content_changes:
            raise ProjectArchived()
        if status is not None and status != project.status:
            if status not in _ALLOWED_TRANSITIONS.get(project.status, frozenset()):
                raise ValidationFailed(
                    f"不允许的状态流转：{project.status} → {status}",
                    details={"field": "status", "from": project.status, "to": status},
                )
            project.status = status
        if name is not None:
            project.name = name.strip()
        if description is not None:
            project.description = description
        if locale_code is not None:
            project.locale = locale_code
        if locales_codes is not None:
            project.locales = locales_codes
        if tech_stack is not None:
            project.tech_stack = tech_stack
        if git_url is not None:
            # 传空字符串表示清空
            project.git_url = git_url.strip() or None
        await session.flush()

    logger.info("project_updated", extra={"project_id": str(project_id)})
    return project


async def archive_project(*, principal: Principal, project_id: uuid.UUID) -> Project:
    return await update_project(
        principal=principal,
        project_id=project_id,
        name=None,
        description=None,
        locale=None,
        locales=None,
        tech_stack=None,
        git_url=None,
        status="archived",
    )


async def delete_project(*, principal: Principal, project_id: uuid.UUID) -> None:
    """软删除，仅 owner/admin。

    权限用 `team:manage`：V1.0 的 8 个权限里没有 `project:delete`，
    而删项目是「管理团队资源」级别的破坏性操作，与改团队设置同档。
    """
    team_id = active_team(principal)
    require_permission(principal, "team:manage", team_id=team_id)

    from datetime import datetime, timezone

    async with transaction() as session:
        project = await project_repo.get(
            session, project_id=project_id, team_id=team_id
        )
        if project is None:
            raise ProjectNotFound()
        project.deleted_at = datetime.now(timezone.utc)
        await session.flush()

    logger.info(
        "project_deleted",
        extra={"project_id": str(project_id), "team_id": str(team_id)},
    )


# ------------------------------ 需求 ------------------------------


async def list_requirements(
    *, principal: Principal, project_id: uuid.UUID
) -> list[ProjectRequirement]:
    await get_project(principal=principal, project_id=project_id)
    async with get_session_factory()() as session:
        return await project_repo.list_requirements(session, project_id)


async def latest_requirement(
    *, principal: Principal, project_id: uuid.UUID
) -> ProjectRequirement | None:
    await get_project(principal=principal, project_id=project_id)
    async with get_session_factory()() as session:
        return await project_repo.latest_requirement(session, project_id)


async def append_requirement(
    *,
    principal: Principal,
    project_id: uuid.UUID,
    raw_text: str,
    source: str = "user",
) -> ProjectRequirement:
    team_id = active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)
    text = raw_text.strip()
    if not text:
        raise ValidationFailed("需求内容不能为空", details={"field": "raw_text"})

    async with transaction() as session:
        project = await project_access.require_project_permission(
            session, principal, project_id, "project:write"
        )
        if project.status == "archived":
            raise ProjectArchived()
        version = await project_repo.count_requirements(session, project_id) + 1
        requirement = await project_repo.add_requirement(
            session,
            project_id=project_id,
            version=version,
            raw_text=text,
            source=source,
            created_by=principal.user_id,
        )
        if project.status == "draft":
            project.status = "active"
            await session.flush()

    logger.info(
        "requirement_appended",
        extra={"project_id": str(project_id), "version": requirement.version},
    )
    return requirement


async def set_requirement_prd(
    *, requirement_id: uuid.UUID, prd: dict[str, Any]
) -> bool:
    """把 Planner 产出的 PRD 回填到需求版本（raw_text 仍不可变）。"""
    async with transaction() as session:
        requirement = await project_repo.set_requirement_prd(
            session, requirement_id=requirement_id, prd=prd
        )
    return requirement is not None


# ------------------------------ 配置 ------------------------------


async def get_configs(
    *, principal: Principal, project_id: uuid.UUID
) -> dict[str, Any]:
    await get_project(principal=principal, project_id=project_id)
    async with get_session_factory()() as session:
        rows = await project_repo.list_configs(session, project_id)
    return {row.key: row.value for row in rows}


async def patch_configs(
    *, principal: Principal, project_id: uuid.UUID, values: dict[str, Any]
) -> dict[str, Any]:
    team_id = active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    async with transaction() as session:
        project = await project_access.require_project_permission(
            session, principal, project_id, "project:write"
        )
        if project.status == "archived":
            raise ProjectArchived()
        for key, value in values.items():
            if value is None:
                await project_repo.delete_config(session, project_id, key)
            else:
                await project_repo.upsert_config(session, project_id, key, value)
        rows = await project_repo.list_configs(session, project_id)

    logger.info(
        "project_configs_patched",
        extra={"project_id": str(project_id), "keys": sorted(values)},
    )
    return {row.key: row.value for row in rows}


async def assert_project_in_team(
    session: AsyncSession, *, project_id: uuid.UUID, team_id: uuid.UUID
) -> Project:
    """给 M03/M06/M08 用的单一入口：跨团队与不存在都抛 404。"""
    project = await project_repo.get(session, project_id=project_id, team_id=team_id)
    if project is None:
        raise NotFound("项目不存在")
    return project


# ------------------------------ 内部 ------------------------------


async def _assert_locales(codes: list[str], *, fallback: list[str]) -> list[str]:
    if not codes:
        return list(fallback)
    resolved: list[str] = []
    for code in codes:
        canonical = await locale_service.assert_locale(code)
        if canonical not in resolved:
            resolved.append(canonical)
    return resolved


def _assert_git_url(git_url: str | None) -> None:
    if git_url is None:
        return
    value = git_url.strip()
    if not value:
        return
    if not _GIT_URL_RE.match(value):
        raise ValidationFailed(
            "Git 地址需为 https://、ssh:// 或 git@host:path 形式",
            details={"field": "git_url"},
        )


def _slugify(name: str) -> str:
    ascii_part = (
        name.lower().replace("_", "-").replace(" ", "-").encode("ascii", "ignore").decode()
    )
    slug = _SLUG_CLEAN_RE.sub("-", ascii_part).strip("-")
    return slug[:48] or "project"


async def _unique_slug(
    session: AsyncSession, *, team_id: uuid.UUID, name: str
) -> str:
    base = _slugify(name)
    for _ in range(5):
        suffix = secrets.token_hex(2)
        candidate = f"{base}-{suffix}"
        if not await project_repo.slug_exists(session, team_id=team_id, slug=candidate):
            return candidate
    raise ValidationFailed("无法生成项目标识，请换一个名称")


# ------------------------------ 项目成员白名单（Day 20） ------------------------------


def _member_out(row: ProjectMember, user: User) -> ProjectMemberOut:
    return ProjectMemberOut(
        user_id=row.user_id,
        email=user.email,
        display_name=user.display_name,
        role=row.role,
        created_at=row.created_at,
    )


async def list_project_members(
    *, principal: Principal, project_id: uuid.UUID
) -> list[ProjectMemberOut]:
    async with get_session_factory()() as session:
        await project_access.require_project_permission(
            session, principal, project_id, "project:read"
        )
        rows = await project_repo.list_members(session, project_id)
        out: list[ProjectMemberOut] = []
        for row in rows:
            user = await session.get(User, row.user_id)
            if user is not None:
                out.append(_member_out(row, user))
        return out


async def _team_user(
    session: AsyncSession, team_id: uuid.UUID, email: str
) -> User:
    from sqlalchemy import func, select

    normalized = email.strip().lower()
    user = (
        await session.execute(
            select(User).where(func.lower(User.email) == normalized)
        )
    ).scalar_one_or_none()
    if user is None or await team_repo.get_membership(session, team_id, user.id) is None:
        raise NotFound("该用户不在当前团队，请先邀请加入团队")
    return user


async def add_project_member(
    *,
    principal: Principal,
    project_id: uuid.UUID,
    email: str,
    role: str,
) -> ProjectMemberOut:
    team_id = active_team(principal)
    require_permission(principal, "team:manage", team_id=team_id)
    async with transaction() as session:
        project = await project_repo.get(
            session, project_id=project_id, team_id=team_id
        )
        if project is None:
            raise ProjectNotFound()
        user = await _team_user(session, team_id, email)
        if user.id == principal.user_id:
            raise ValidationFailed("项目所有者无需加入白名单")
        row = await project_repo.upsert_member(
            session,
            project_id=project_id,
            user_id=user.id,
            role=role,
            added_by=principal.user_id,
        )
        return _member_out(row, user)


async def update_project_member(
    *,
    principal: Principal,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> ProjectMemberOut:
    team_id = active_team(principal)
    require_permission(principal, "team:manage", team_id=team_id)
    async with transaction() as session:
        project = await project_repo.get(
            session, project_id=project_id, team_id=team_id
        )
        if project is None:
            raise ProjectNotFound()
        user = await session.get(User, user_id)
        if user is None:
            raise NotFound("项目成员不存在")
        row = await project_repo.get_member(session, project_id, user_id)
        if row is None:
            raise NotFound("项目成员不存在")
        row.role = role
        await session.flush()
        return _member_out(row, user)


async def remove_project_member(
    *, principal: Principal, project_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    team_id = active_team(principal)
    require_permission(principal, "team:manage", team_id=team_id)
    async with transaction() as session:
        project = await project_repo.get(
            session, project_id=project_id, team_id=team_id
        )
        if project is None:
            raise ProjectNotFound()
        if await project_repo.get_member(session, project_id, user_id) is None:
            raise NotFound("项目成员不存在")
        await project_repo.delete_member(session, project_id, user_id)
