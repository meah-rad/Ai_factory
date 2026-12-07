"""M02 请求/响应模型。

`tech_stack` 限制为已知键而不是任意 JSON：M15 起构建系统会把它当输入，
任意键只会变成没人读的垃圾数据。新增技术栈维度时改这里一处 + 前端一处。
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SLUG_PATTERN = r"^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$"
_LOCALE_PATTERN = r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$"
_STATUS_PATTERN = r"^(draft|active|archived)$"

TECH_STACK_KEYS = ("frontend", "backend", "database", "runtime", "notes")


def _validate_tech_stack(value: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(value) - set(TECH_STACK_KEYS))
    if unknown:
        raise ValueError(f"不支持的 tech_stack 字段：{', '.join(unknown)}")
    for key, item in value.items():
        if not isinstance(item, str):
            raise ValueError(f"tech_stack.{key} 必须是字符串")
        if len(item) > 120:
            raise ValueError(f"tech_stack.{key} 不能超过 120 个字符")
    return value


class ProjectCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=4000)
    locale: str | None = Field(default=None, pattern=_LOCALE_PATTERN)
    locales: list[str] = Field(default_factory=list, max_length=8)
    tech_stack: dict[str, Any] = Field(default_factory=dict)
    git_url: str | None = Field(default=None, max_length=255)
    # 可选：创建时直接写下第一版需求，省一次往返
    requirement: str | None = Field(default=None, max_length=20000)

    @field_validator("tech_stack")
    @classmethod
    def _check_tech(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_tech_stack(value)

    @field_validator("locales")
    @classmethod
    def _check_locales(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for code in value:
            if not re.match(_LOCALE_PATTERN, code):
                raise ValueError(f"语言代码不合法：{code}")
            if code not in seen:
                seen.append(code)
        return seen


class ProjectPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=4000)
    locale: str | None = Field(default=None, pattern=_LOCALE_PATTERN)
    locales: list[str] | None = Field(default=None, max_length=8)
    tech_stack: dict[str, Any] | None = None
    git_url: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, pattern=_STATUS_PATTERN)

    @field_validator("tech_stack")
    @classmethod
    def _check_tech(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return _validate_tech_stack(value) if value is not None else None

    @field_validator("locales")
    @classmethod
    def _check_locales(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return ProjectCreateIn._check_locales(value)  # type: ignore[attr-defined]


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    locale: str
    locales: list[str]
    status: str
    tech_stack: dict[str, Any]
    git_url: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ProjectListOut(BaseModel):
    items: list[ProjectOut]
    next_cursor: None = None
    has_more: bool = False


class RequirementCreateIn(BaseModel):
    raw_text: str = Field(min_length=1, max_length=20000)
    source: str = Field(default="user", pattern=r"^(user|agent|import)$")


class RequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    raw_text: str
    prd: dict[str, Any] | None
    source: str
    created_by: uuid.UUID | None
    created_at: datetime


class RequirementListOut(BaseModel):
    items: list[RequirementOut]
    next_cursor: None = None
    has_more: bool = False


class ConfigOut(BaseModel):
    """项目配置以整块 JSON 读写：`{"model.default": {...}, "build.args": {...}}`。"""

    project_id: uuid.UUID
    values: dict[str, Any]


class ConfigPatchIn(BaseModel):
    # 值为 null 表示删除该 key；这是 PATCH 合并语义，不是整块覆盖
    values: dict[str, Any] = Field(default_factory=dict)

    @field_validator("values")
    @classmethod
    def _check_keys(cls, value: dict[str, Any]) -> dict[str, Any]:
        for key in value:
            if not 1 <= len(key) <= 64:
                raise ValueError(f"配置键长度不合法：{key}")
            if not all(part.replace("-", "").replace("_", "").isalnum() for part in key.split(".")):
                raise ValueError(f"配置键只能是点分的字母数字：{key}")
        return value


class ProjectMemberAddIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: Literal["editor", "viewer"] = "viewer"


class ProjectMemberPatchIn(BaseModel):
    role: Literal["editor", "viewer"]


class ProjectMemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    created_at: datetime


class ProjectMemberListOut(BaseModel):
    items: list[ProjectMemberOut]
