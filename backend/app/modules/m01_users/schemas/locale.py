"""M01 语言相关 DTO。

注意：这些是**接口层**结构，字段名与 `API_CONVENTIONS.md §9.1` 对齐；
内部 ORM 变化不应直接透出。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class LocaleOut(BaseModel):
    code: str = Field(description="BCP-47 语言代码，如 zh-CN / en / vi")
    native_name: str = Field(description="该语言的自称，如 Tiếng Việt")
    english_name: str = Field(description="英文名，用于不识别该语言的用户")
    direction: str = Field(description="行文方向：ltr / rtl")
    fallback_code: str | None = Field(default=None, description="缺译文时的回退语言")
    is_default: bool = Field(default=False, description="是否为平台默认语言")


class LocaleListOut(BaseModel):
    items: list[LocaleOut]
    default_locale: str
    next_cursor: str | None = None
    has_more: bool = False
