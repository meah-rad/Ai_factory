"""M03 流水线请求/响应模型（Day 8）。

状态语义（前端轮询就靠它）：
- `pending`：已入库，还没开始跑；
- `running`：执行器正在跑某一步；
- `succeeded` / `failed` / `cancelled`：终态。

步骤失败但还有重试次数时，`status` 仍是 `running`、`attempts` 递增 ——
「正在重试」不是独立状态，前端看 `attempts > 1` 就知道在重试。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

PIPELINE_ROLES = ("planner", "architect", "coder", "tester")


class PipelineStepIn(BaseModel):
    agent_id: uuid.UUID


class PipelineCreateIn(BaseModel):
    """显式指定步骤：每一步绑定一个 Agent。"""

    project_id: uuid.UUID | None = None
    name: str = Field(default="", max_length=120)
    input: str = Field(min_length=1, max_length=40_000)
    steps: list[PipelineStepIn] = Field(min_length=1, max_length=8)
    max_attempts: int = Field(default=2, ge=1, le=5)


class PipelineFromTemplateIn(BaseModel):
    """按角色自动组链：planner → architect → coder → tester（只取团队里存在的角色）。"""

    project_id: uuid.UUID | None = None
    name: str = Field(default="", max_length=120)
    input: str = Field(min_length=1, max_length=40_000)
    max_attempts: int = Field(default=2, ge=1, le=5)


class PipelineStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seq: int
    agent_id: uuid.UUID
    agent_name: str
    role: str
    agent_version: int
    model: str
    status: str
    attempts: int
    input_text: str | None = None
    output: dict[str, Any] | None = None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class PipelineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID | None = None
    name: str
    status: str
    input_text: str
    output: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    max_attempts: int
    total_tokens: int = 0
    steps: list[PipelineStepOut] = Field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class PipelineListOut(BaseModel):
    items: list[PipelineOut]
    next_cursor: str | None = None
    has_more: bool = False
