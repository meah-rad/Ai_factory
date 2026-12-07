"""M05 的接口模型（Day 10）。

列表返回 `{items, next_cursor, has_more}`，单资源不包 `data`（API_CONVENTIONS §4）。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SkillVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version: int
    #: SKILL.md front-matter 的原始解析结果（key/name/version/category/tags/tools）
    manifest: dict[str, Any]
    checksum: str
    #: 正文（去掉 front-matter）的字符数：UI 用它展示「注入会占多少上下文」
    body_chars: int = 0
    created_at: datetime


class SkillVersionDetailOut(SkillVersionOut):
    """单个版本详情带原文，供导出/对比/审计。"""

    content: str


class SkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    slug: str
    name: str
    category: str
    description: str
    enabled: bool
    current_version: int
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime | None
    version: SkillVersionOut | None = None


class SkillListOut(BaseModel):
    items: list[SkillOut]
    next_cursor: str | None = None
    has_more: bool = False


class ProjectSkillIn(BaseModel):
    skill_id: uuid.UUID
    pinned_version: int | None = Field(default=None, ge=1)
    enabled: bool = True


class ProjectSkillPatchIn(BaseModel):
    pinned_version: int | None = Field(default=None, ge=1)
    enabled: bool | None = None


class ProjectSkillOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    skill_id: uuid.UUID
    slug: str
    name: str
    category: str
    current_version: int
    pinned_version: int | None = None
    #: 实际会注入的版本：固定版本或当前版本。
    effective_version: int
    enabled: bool
    skill_enabled: bool
    updated_at: datetime | None = None


class ProjectSkillListOut(BaseModel):
    items: list[ProjectSkillOut]


class SkillImportIn(BaseModel):
    """导入一份 SKILL.md（整份文本，含 front-matter）。"""

    content: str = Field(min_length=1, max_length=100_000)
    enabled: bool = True


class SkillContentIn(BaseModel):
    """新增一个版本：内容必须是完整 SKILL.md。"""

    content: str = Field(min_length=1, max_length=100_000)


class SkillPatchIn(BaseModel):
    enabled: bool


class SkillValidateOut(BaseModel):
    """只解析、不落库：前端在提交前就能知道哪一项不合法。"""

    manifest: dict[str, Any]
    checksum: str
    body_chars: int


class SkillResolveOut(BaseModel):
    """绑定解析结果：某个 Agent 当前会加载哪些 Skill 的哪个版本。"""

    slug: str
    name: str
    version: int
    semver: str
    enabled: bool
    checksum: str
    found: bool


class SkillPreviewIn(BaseModel):
    slugs: list[str] = Field(default_factory=list, max_length=32)


class SkillPreviewOut(BaseModel):
    items: list[SkillResolveOut]
    missing: list[str] = Field(default_factory=list)
    prompt: str
    prompt_chars: int
    limit: int
    over_limit: bool


class SkillResolveListOut(BaseModel):
    items: list[SkillResolveOut]
    missing: list[str] = Field(default_factory=list)
    prompt_chars: int
