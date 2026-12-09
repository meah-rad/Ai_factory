"""M03 请求/响应模型。

约定与全项目一致：单资源不包 `data`，列表是 `{items, next_cursor, has_more}`。
版本相关字段集中在一个 `AgentVersionIn` 基类里 —— "哪些改动算新版本"只在这里定义一次。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AgentRole = Literal["planner", "architect", "coder", "tester", "custom"]
RunStatus = Literal["ok", "error"]


class AgentVersionIn(BaseModel):
    """会改变 Agent 行为、因而需要新版本的字段。"""

    system_prompt: str = Field(min_length=1, max_length=20_000)
    output_schema: dict[str, Any] | None = None
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=1024, ge=1, le=32_768)
    max_steps: int = Field(default=20, ge=1, le=30)
    skills: list[str] = Field(default_factory=list, max_length=32)
    tools: list[str] = Field(default_factory=list, max_length=32)

    @field_validator("skills", "tools")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            name = item.strip()
            if not name:
                continue
            if name not in cleaned:
                cleaned.append(name)
        return cleaned


class AgentCreateIn(AgentVersionIn):
    name: str = Field(min_length=1, max_length=64)
    role: AgentRole = "custom"
    description: str | None = Field(default=None, max_length=255)
    provider_id: uuid.UUID
    model: str = Field(min_length=1, max_length=128)


class AgentPatchIn(BaseModel):
    """元数据可直接改；行为字段一旦出现在请求里就生成新版本。"""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    provider_id: uuid.UUID | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)
    enabled: bool | None = None

    system_prompt: str | None = Field(default=None, min_length=1, max_length=20_000)
    output_schema: dict[str, Any] | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=32_768)
    max_steps: int | None = Field(default=None, ge=1, le=30)
    skills: list[str] | None = Field(default=None, max_length=32)
    tools: list[str] | None = Field(default=None, max_length=32)

    @property
    def behavior_fields(self) -> set[str]:
        return {
            "system_prompt",
            "output_schema",
            "temperature",
            "max_tokens",
            "max_steps",
            "skills",
            "tools",
        }


class AgentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    system_prompt: str
    output_schema: dict[str, Any] | None
    temperature: float
    max_tokens: int
    max_steps: int
    skills: list[str]
    tools: list[str]
    created_at: datetime


class AgentOut(BaseModel):
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    role: str
    description: str | None
    provider_id: uuid.UUID | None
    model: str
    current_version: int
    enabled: bool
    created_at: datetime
    updated_at: datetime | None
    version: AgentVersionOut


class AgentListOut(BaseModel):
    items: list[AgentOut]
    next_cursor: str | None = None
    has_more: bool = False


class RunIn(BaseModel):
    input: str = Field(min_length=1, max_length=40_000)
    project_id: uuid.UUID | None = None


class RunSkillOut(BaseModel):
    """本次执行实际解析到的 Skill（含未启用而被跳过的那些）。"""

    slug: str
    name: str
    version: int
    semver: str = ""
    enabled: bool
    injected: bool
    checksum: str = ""


class RunToolOut(BaseModel):
    """一次工具调用的审计快照（给 UI 与运行详情）。"""

    step: int
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: str
    exit_code: int | None = None
    duration_ms: int = 0
    output_preview: str = ""
    error_code: str | None = None


class RunOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_version: int
    status: str
    text: str
    data: Any | None = None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    skills: list[RunSkillOut] = Field(default_factory=list)
    tool_calls: list[RunToolOut] = Field(default_factory=list)


class ToolOut(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolListOut(BaseModel):
    items: list[ToolOut]


class RunListOut(BaseModel):
    items: list[RunOut]
    next_cursor: str | None = None
    has_more: bool = False


class TemplateOut(BaseModel):
    key: str
    name: str
    role: str
    description: str
    system_prompt: str
    tools: list[str] = Field(default_factory=list)


class TemplateListOut(BaseModel):
    items: list[TemplateOut]
