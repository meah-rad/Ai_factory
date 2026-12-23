"""团队与成员请求/响应模型。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

_SLUG_PATTERN = r"^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$"
_ROLE_PATTERN = r"^(owner|admin|member|viewer)$"


@dataclass(frozen=True, slots=True)
class MemberRow:
    user_id: uuid.UUID
    email: str
    display_name: str
    locale: str
    role: str
    joined_at: datetime


class TeamCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    default_locale: str | None = Field(default=None, max_length=16)


class TeamPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    default_locale: str | None = Field(default=None, max_length=16)
    is_active: bool | None = None


class TeamJoinIn(BaseModel):
    team_id: uuid.UUID


class TransferAdminIn(BaseModel):
    user_id: uuid.UUID


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    default_locale: str
    is_active: bool
    created_at: datetime


class TeamListOut(BaseModel):
    items: list[TeamOut]
    next_cursor: None = None
    has_more: bool = False


class TeamWithRoleOut(TeamOut):
    role: str


class TeamAdminOut(TeamOut):
    admin_user_id: uuid.UUID | None = None
    member_count: int = 0


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    locale: str
    role: str
    joined_at: datetime


class MemberListOut(BaseModel):
    items: list[MemberOut]
    next_cursor: None = None
    has_more: bool = False


class MemberAddIn(BaseModel):
    email: str = Field(
        min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    )
    role: str = Field(default="member", pattern=_ROLE_PATTERN)


class MemberRolePatchIn(BaseModel):
    role: str = Field(pattern=_ROLE_PATTERN)
