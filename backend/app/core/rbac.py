"""权限矩阵（API_CONVENTIONS.md §9 的唯一实现）。

放在 core 而不是 M01，是因为权限是**平台契约**：M02–M11 的路由都要判断同一套权限，
如果矩阵住在 M01 的 service 里，别的模块就得跨模块 import，违反模块隔离。

规则：
- 角色有强弱顺序 owner > admin > member > viewer，但矩阵用**显式集合**而不是「>= 某角色」，
  因为 analytics:read 对 viewer 是受限读（只能看 summary）——顺序比较表达不了这种例外。
- 无权限抛 403 `TEAM_ROLE_INSUFFICIENT`；**不属于该团队**抛 404（不能暴露「这个团队存在」）。
"""

from __future__ import annotations

import uuid
from typing import Literal

from app.core.errors import Forbidden, NotFound, TeamRoleInsufficient
from app.core.principal import Membership, Principal
from app.core.roles import ROLE_ORDER, Role, role_rank

Permission = Literal[
    "project:read",
    "project:write",
    "deploy:execute",
    "model:admin",
    "skill:write",
    "analytics:read",
    "analytics:export",
    "team:manage",
]

# 每个权限允许的角色。新增权限时必须同步 API_CONVENTIONS.md §9 表格。
PERMISSION_MATRIX: dict[Permission, frozenset[Role]] = {
    "project:read": frozenset({"owner", "admin", "member", "viewer"}),
    "project:write": frozenset({"owner", "admin", "member"}),
    "deploy:execute": frozenset({"owner", "admin"}),
    "model:admin": frozenset({"owner", "admin"}),
    "skill:write": frozenset({"owner", "admin", "member"}),
    "analytics:read": frozenset({"owner", "admin", "member", "viewer"}),
    "analytics:export": frozenset({"owner", "admin"}),
    "team:manage": frozenset({"owner", "admin"}),
}

Scope = Literal["summary", "detail"]

# viewer 的受限读：只有 summary 级数据（概览卡片、scorecard 的 grade）
_SUMMARY_ONLY: dict[tuple[Permission, Role], bool] = {("analytics:read", "viewer"): True}


def can(
    role: Role | None, permission: Permission, *, scope: Scope = "detail"
) -> bool:
    if role is None:
        return False
    if role not in PERMISSION_MATRIX[permission]:
        return False
    return not (_SUMMARY_ONLY.get((permission, role), False) and scope == "detail")


def require_permission(
    principal: Principal,
    permission: Permission,
    *,
    team_id: uuid.UUID | None = None,
    scope: Scope = "detail",
) -> Membership:
    """校验并返回成员关系。团队不存在/非成员 → 404；权限不足 → 403。"""
    target_team = team_id or principal.active_team_id
    if target_team is None:
        raise NotFound("团队不存在")
    membership = principal.membership(target_team)
    if membership is None:
        # 刻意不区分「团队不存在」与「你不是成员」：跨团队探测一律 404
        raise NotFound("团队不存在")
    if not can(membership.role, permission, scope=scope):
        raise TeamRoleInsufficient(
            details={"required_permission": permission, "your_role": membership.role}
        )
    return membership


__all__ = [
    "PERMISSION_MATRIX",
    "ROLE_ORDER",
    "Forbidden",
    "Permission",
    "Role",
    "Scope",
    "can",
    "require_permission",
    "role_rank",
]
