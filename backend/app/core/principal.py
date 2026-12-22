"""请求主体（Principal）：一次请求里「我是谁、我在哪些团队、什么角色」。

只读值对象，不持有 ORM 对象、不碰数据库 —— 由 `app/api/deps.py` 每请求查一次成员关系后构造。
角色**不进 access token**：成员被降权/移出团队必须立即生效，而不是等 15 分钟 token 过期。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.roles import Role


@dataclass(frozen=True, slots=True)
class Membership:
    team_id: uuid.UUID
    team_name: str
    team_slug: str
    role: Role


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: uuid.UUID
    email: str
    display_name: str
    locale: str
    memberships: tuple[Membership, ...]
    # 当前团队：来自 X-Team-Id，缺省取第一个团队（按加入时间）。没有团队时为 None。
    active_team_id: uuid.UUID | None
    is_superadmin: bool = False

    @property
    def team_ids(self) -> tuple[uuid.UUID, ...]:
        return tuple(m.team_id for m in self.memberships)

    def membership(self, team_id: uuid.UUID | None = None) -> Membership | None:
        target = team_id or self.active_team_id
        if target is None:
            return None
        for item in self.memberships:
            if item.team_id == target:
                return item
        return None

    def role_in(self, team_id: uuid.UUID | None = None) -> Role | None:
        item = self.membership(team_id)
        return item.role if item else None
