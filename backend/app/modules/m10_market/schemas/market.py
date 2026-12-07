"""M10 应用市场接口模型。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Visibility = Literal["team", "private"]


def _check_i18n(value: dict[str, str], *, limit: int, label: str) -> dict[str, str]:
    cleaned = {str(key): str(text).strip() for key, text in value.items()}
    cleaned = {key: text for key, text in cleaned.items() if text}
    if not cleaned:
        raise ValueError(f"{label}至少需要一种语言")
    if len(cleaned) > 3:
        raise ValueError(f"{label}最多三种语言")
    for key, text in cleaned.items():
        if len(text) > limit:
            raise ValueError(f"{label}[{key}] 超过 {limit} 字")
    return cleaned


class MarketAppIn(BaseModel):
    project_id: uuid.UUID
    deployment_id: uuid.UUID | None = None
    title_i18n: dict[str, str] = Field(default_factory=dict)
    summary_i18n: dict[str, str] = Field(default_factory=dict)
    visibility: Visibility = "team"

    @model_validator(mode="after")
    def _validate(self) -> "MarketAppIn":
        self.title_i18n = _check_i18n(self.title_i18n, limit=120, label="标题")
        self.summary_i18n = _check_i18n(self.summary_i18n, limit=500, label="简介")
        return self


class MarketAppPatchIn(BaseModel):
    title_i18n: dict[str, str] | None = None
    summary_i18n: dict[str, str] | None = None
    visibility: Visibility | None = None

    @model_validator(mode="after")
    def _validate(self) -> "MarketAppPatchIn":
        if self.title_i18n is not None:
            self.title_i18n = _check_i18n(self.title_i18n, limit=120, label="标题")
        if self.summary_i18n is not None:
            self.summary_i18n = _check_i18n(self.summary_i18n, limit=500, label="简介")
        return self


class MarketCloneIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)


class MarketAppOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    project_slug: str
    deployment_id: uuid.UUID | None = None
    url: str | None = None
    title_i18n: dict[str, str] = Field(default_factory=dict)
    summary_i18n: dict[str, str] = Field(default_factory=dict)
    visibility: str = "team"
    is_active: bool = True
    view_count: int = 0
    install_count: int = 0
    published_at: datetime
    updated_at: datetime


class MarketAppListOut(BaseModel):
    items: list[MarketAppOut] = Field(default_factory=list)
    total: int = 0


class MarketCloneOut(BaseModel):
    project_id: uuid.UUID
    project_slug: str
    files_copied: int
