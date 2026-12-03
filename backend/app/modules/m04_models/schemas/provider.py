"""M04 请求/响应模型。

原则：**出参永远不含 API Key 明文**，只有 `api_key_last4` 与 `has_key`。
`models` 用结构化的 `ModelSpec` 校验，避免前端把任意 JSON 塞进下拉框。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_BASE_URL_PATTERN = r"^https?://[^\s]+$"


class ModelSpec(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=128)
    context_window: int | None = Field(default=None, ge=1)


class ProviderCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["openai_compatible"] = "openai_compatible"
    base_url: str = Field(pattern=_BASE_URL_PATTERN, max_length=255)
    api_key: str = Field(min_length=8, max_length=512)
    models: list[ModelSpec] = Field(default_factory=list, max_length=64)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")


class ProviderPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, pattern=_BASE_URL_PATTERN, max_length=255)
    api_key: str | None = Field(default=None, min_length=8, max_length=512)
    models: list[ModelSpec] | None = Field(default=None, max_length=64)
    enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str | None) -> str | None:
        return v.rstrip("/") if v else v


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    kind: str
    base_url: str
    models: list[ModelSpec]
    enabled: bool
    api_key_last4: str
    has_key: bool = True
    created_at: datetime
    updated_at: datetime | None = None


class ProviderListOut(BaseModel):
    items: list[ProviderOut]
    next_cursor: str | None = None
    has_more: bool = False


class ProviderTestIn(BaseModel):
    """连接测试可以指定模型，也可以留空只探测 `/models`。"""

    model: str | None = Field(default=None, max_length=128)
    prompt: str = Field(default="Reply with the single word: pong", max_length=2000)


class ProviderTestOut(BaseModel):
    ok: bool
    latency_ms: int
    upstream_status: int | None = None
    models: list[str] = Field(default_factory=list)
    reply: str | None = None
    message: str = ""


class ChatMessageIn(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=32_000)


class ChatIn(BaseModel):
    model: str = Field(min_length=1, max_length=128)
    messages: list[ChatMessageIn] = Field(min_length=1, max_length=64)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=1, le=16_384)
    project_id: uuid.UUID | None = None


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatOut(BaseModel):
    provider: str
    model: str
    content: str
    usage: TokenUsage
    latency_ms: int
    usage_event_id: int


class UsageOut(BaseModel):
    total_requests: int
    ok_requests: int
    error_requests: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    by_model: dict[str, Any] = Field(default_factory=dict)
