"""M12 完整生产流水线接口模型（Day 19）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProductionRunCreateIn(BaseModel):
    requirement: str = Field(min_length=10, max_length=20000)
    max_fix_rounds: int = Field(default=1, ge=0, le=3)
    # 可选：显式指定四个开发角色的 Agent；不传则由 M03 按角色自动选择。
    agent_ids: dict[str, uuid.UUID] | None = None


class ProductionStepOut(BaseModel):
    id: uuid.UUID
    stage: str
    seq: int
    status: str
    input: dict[str, Any] | None
    output: dict[str, Any] | None
    tokens: int
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductionRunOut(BaseModel):
    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID
    requirement_id: uuid.UUID | None
    requirement_text: str
    status: str
    stage: str
    prd: dict[str, Any] | None
    tasks: list[dict[str, Any]] | None
    agent_ids: dict[str, Any] | None
    dev_run_id: uuid.UUID | None
    test_run_id: uuid.UUID | None
    build_id: uuid.UUID | None
    deployment_id: uuid.UUID | None
    app_url: str | None
    max_fix_rounds: int
    total_tokens: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    steps: list[ProductionStepOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class ProductionRunListOut(BaseModel):
    items: list[ProductionRunOut]


class ProductionRunAcceptedOut(BaseModel):
    run: ProductionRunOut
