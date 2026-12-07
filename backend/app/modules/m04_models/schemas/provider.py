"""M04 请求/响应模型。

原则：**出参永远不含 API Key 明文**，只有 `api_key_last4` 与 `has_key`。
`models` 用结构化的 `ModelSpec` 校验，避免前端把任意 JSON 塞进下拉框。
"""

from __future__ import annotations

import ipaddress
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_BASE_URL_PATTERN = r"^https?://[^\s]+$"


def _normalize_ips(raw: str | None) -> str | None:
    """把「, 或空格分隔的 IP 列表」规范化；非法地址直接拒绝，不静默丢弃。"""

    if raw is None:
        return None
    parts = [part.strip() for part in raw.replace(";", ",").replace(" ", ",").split(",")]
    seen: list[str] = []
    for part in parts:
        if not part:
            continue
        try:
            address = ipaddress.ip_address(part)
        except ValueError as exc:
            raise ValueError(f"不是合法的 IP 地址：{part}") from exc
        text = str(address)
        if text not in seen:
            seen.append(text)
    return ",".join(seen) or None


class ModelSpec(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=128)
    context_window: int | None = Field(default=None, ge=1)
    #: 单价按「每 100 万 token、美元」填写；0 表示未配置价格（成本记 0，不猜）。
    input_usd_per_1m: float = Field(default=0.0, ge=0.0, le=10_000.0)
    output_usd_per_1m: float = Field(default=0.0, ge=0.0, le=10_000.0)


class ProviderCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["openai_compatible"] = "openai_compatible"
    base_url: str = Field(pattern=_BASE_URL_PATTERN, max_length=255)
    resolve_ips: str | None = Field(default=None, max_length=255)
    api_key: str = Field(min_length=8, max_length=512)
    models: list[ModelSpec] = Field(default_factory=list, max_length=64)
    enabled: bool = True

    @field_validator("base_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @field_validator("resolve_ips")
    @classmethod
    def _check_ips(cls, v: str | None) -> str | None:
        return _normalize_ips(v)


class ProviderPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, pattern=_BASE_URL_PATTERN, max_length=255)
    resolve_ips: str | None = Field(default=None, max_length=255)
    api_key: str | None = Field(default=None, min_length=8, max_length=512)
    models: list[ModelSpec] | None = Field(default=None, max_length=64)
    enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str | None) -> str | None:
        return v.rstrip("/") if v else v

    @field_validator("resolve_ips")
    @classmethod
    def _check_ips(cls, v: str | None) -> str | None:
        return _normalize_ips(v)


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    kind: str
    base_url: str
    resolve_ips: str | None = None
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


class AgentUsageOut(BaseModel):
    agent_id: uuid.UUID | None = None
    agent_name: str | None = None
    requests: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0


class UsageOut(BaseModel):
    total_requests: int
    ok_requests: int
    error_requests: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float = 0.0
    by_model: dict[str, Any] = Field(default_factory=dict)
    by_agent: list[AgentUsageOut] = Field(default_factory=list)


class UsageEventOut(BaseModel):
    id: int
    created_at: datetime
    provider_id: uuid.UUID
    provider_name: str
    model: str
    project_id: uuid.UUID | None = None
    agent_id: uuid.UUID | None = None
    agent_name: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0
    status: str
    error_code: str | None = None
    cost_usd: float = 0.0


class UsageEventListOut(BaseModel):
    items: list[UsageEventOut]
    total: int
    has_more: bool = False
