"""认证相关请求/响应模型。

约束写在 schema 上（长度、格式），业务规则（邮箱是否已注册、密码强度策略）留给 service ——
这样 OpenAPI 能自动反映入参约束，而错误码仍是业务语义。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=_EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=64)
    # 留空则用平台默认语言；非法值由 locale_service 抛 LOCALE_UNSUPPORTED
    locale: str | None = Field(default=None, max_length=16)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=_EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=128)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=256)


class LogoutIn(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    access_expires_in: int
    refresh_token: str
    refresh_expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    locale: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class AuthOut(BaseModel):
    """登录/注册响应：用户信息 + 令牌。"""

    user: UserOut
    tokens: TokenOut


class TeamBrief(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: str
    default_locale: str


class MeOut(BaseModel):
    timezone: str
    is_superadmin: bool
    user: UserOut
    teams: list[TeamBrief]
    current_team_id: uuid.UUID | None = None
