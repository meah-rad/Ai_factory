"""M03 开发流水线接口模型（Day 12）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DevRunCreateIn(BaseModel):
    project_id: uuid.UUID
    requirement: str = Field(min_length=10, max_length=20000)
    #: 追加到项目需求栈中的那条需求；传入后运行会记录 requirement_id。
    requirement_id: uuid.UUID | None = None
    #: 增量开发：把工作区已有代码作为上下文交给 planner/architect/coder。
    incremental: bool = False
    # 不传就按角色自动取团队里已启用的 Agent；显式指定用于团队有多个同类 Agent 的情况。
    agent_ids: dict[str, uuid.UUID] | None = None
    max_fix_rounds: int = Field(default=1, ge=0, le=3)


class DevStepOut(BaseModel):
    id: uuid.UUID
    stage: str
    round: int
    agent_id: uuid.UUID | None
    agent_name: str | None
    agent_version: int | None
    status: str
    input_text: str | None
    output: dict[str, Any] | None
    tokens: int
    latency_ms: int
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DevRunOut(BaseModel):
    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID
    requirement: str
    requirement_id: uuid.UUID | None
    base_commit: str | None
    skill_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    incremental: bool
    status: str
    stage: str
    round: int
    max_fix_rounds: int
    agent_snapshot: dict[str, Any]
    output: dict[str, Any] | None
    test_exit_code: int | None
    total_tokens: int
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    steps: list[DevStepOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class DevRunListOut(BaseModel):
    items: list[DevRunOut]


class DevRunAcceptedOut(BaseModel):
    run: DevRunOut
