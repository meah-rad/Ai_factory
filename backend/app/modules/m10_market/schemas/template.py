from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class TemplateOut(BaseModel):
    key: str
    name: str
    name_i18n: dict[str, str] = Field(default_factory=dict)
    description_i18n: dict[str, str] = Field(default_factory=dict)
    category: str
    tech_stack: dict[str, Any] = Field(default_factory=dict)
    skills: list[str] = Field(default_factory=list)
    is_builtin: bool
    file_count: int


class TemplateFileOut(BaseModel):
    path: str
    size: int


class TemplateDetailOut(TemplateOut):
    files: list[TemplateFileOut] = Field(default_factory=list)


class TemplateInstantiateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    locale: str | None = Field(default=None, max_length=16)
    locales: list[str] = Field(default_factory=list, max_length=3)
    requirement: str | None = Field(default=None, max_length=20000)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("项目名称不能为空")
        return cleaned


class TemplateInitializeIn(BaseModel):
    project_id: uuid.UUID


class TemplateCopyIn(BaseModel):
    key: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=120)


class TemplateCreateOut(BaseModel):
    """复制出来的团队模板；文件正文不回传，避免一次返回几十 KB。"""

    key: str
    name: str
    category: str
    is_builtin: bool
    file_count: int


class TemplateInstantiateOut(BaseModel):
    project_id: uuid.UUID
    project_slug: str
    template_key: str
    files_written: int
    head: str | None = None
    skills_found: list[str] = Field(default_factory=list)
    skills_missing: list[str] = Field(default_factory=list)


__all__ = [

    "TemplateCopyIn",
    "TemplateCreateOut",
    "TemplateDetailOut",
    "TemplateFileOut",
    "TemplateInstantiateIn",
    "TemplateInstantiateOut",
    "TemplateInitializeIn",
    "TemplateKind",
    "TemplateOut",
]
