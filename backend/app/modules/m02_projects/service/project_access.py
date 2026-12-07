"""项目级访问判定（Day 20）。

团队角色是上限，项目成员行只做收窄：
- 团队 owner/admin 永远旁路，不受项目名单限制；
- 项目**没有成员行**时沿用团队矩阵（向后兼容）；
- 项目**有成员行**时，非 owner/admin 必须在名单里，且项目角色决定能否写：
  `viewer` 只能 `project:read`，`editor` 可以 `project:read/project:write`。
- 不在名单 / 跨团队一律 404，不能暴露项目是否存在。
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProjectNotFound, TeamRequired
from app.core.principal import Principal
from app.core.rbac import Permission, can, require_permission
from app.modules.m02_projects.models.project import Project
from app.modules.m02_projects.repo import project_repo

_BYPASS_ROLES = frozenset({"owner", "admin"})
_PROJECT_ROLE_CAPS: dict[str, frozenset[str]] = {
    "viewer": frozenset({"project:read"}),
    "editor": frozenset({"project:read", "project:write"}),
}


def _team_id(principal: Principal) -> uuid.UUID:
    if principal.active_team_id is None:
        raise TeamRequired()
    return principal.active_team_id


async def require_project_permission(
    session: AsyncSession,
    principal: Principal,
    project_id: uuid.UUID,
    permission: Permission,
) -> Project:
    """校验团队角色 ∩ 项目角色，返回项目；失败抛 404/403。"""
    team_id = _team_id(principal)
    membership = require_permission(principal, permission, team_id=team_id)
    project = await project_repo.get(session, project_id=project_id, team_id=team_id)
    if project is None:
        raise ProjectNotFound()
    if membership.role in _BYPASS_ROLES:
        return project
    if not await project_repo.has_members(session, project_id):
        return project
    row = await project_repo.get_member(session, project_id, principal.user_id)
    if row is None:
        # 名单外 = 看不见；与项目不存在同义
        raise ProjectNotFound()
    if permission not in _PROJECT_ROLE_CAPS.get(row.role, frozenset()):
        from app.core.errors import TeamRoleInsufficient

        raise TeamRoleInsufficient(
            details={
                "required_permission": permission,
                "your_role": membership.role,
                "project_role": row.role,
            }
        )
    return project


async def project_role_for(
    session: AsyncSession, principal: Principal, project: Project
) -> str | None:
    """给前端/详情用：owner/admin 返回团队角色（旁路），否则返回项目角色。"""
    if principal.active_team_id is None:
        return None
    membership = principal.membership(project.team_id)
    if membership is None:
        return None
    if membership.role in _BYPASS_ROLES:
        return membership.role
    row = await project_repo.get_member(session, project.id, principal.user_id)
    return row.role if row is not None else None


__all__ = [
    "can",
    "project_role_for",
    "require_project_permission",
]
