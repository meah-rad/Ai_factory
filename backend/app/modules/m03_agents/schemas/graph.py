"""M03 任务编排的请求/响应模型（Day 9）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: 内置四角色顺序也是 from-template 的默认链。
GRAPH_ROLES = ("planner", "architect", "coder", "tester")

_KEY_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"


class EdgeIn(BaseModel):
    from_key: str = Field(min_length=1, max_length=64)
    to_key: str = Field(min_length=1, max_length=64)


class NodeIn(BaseModel):
    node_key: str = Field(min_length=1, max_length=64, pattern=_KEY_PATTERN)
    agent_id: uuid.UUID
    name: str = Field(default="", max_length=120)


class GraphCreateIn(BaseModel):
    """手工 DAG：节点用 `node_key` 互相引用，`edges` 只在 key 之间建立关系。"""

    project_id: uuid.UUID | None = None
    name: str = Field(default="", max_length=120)
    input: str = Field(min_length=1, max_length=40000)
    nodes: list[NodeIn] = Field(min_length=1, max_length=12)
    edges: list[EdgeIn] = Field(default_factory=list, max_length=64)
    max_attempts: int = Field(default=2, ge=1, le=5)
    max_parallelism: int = Field(default=2, ge=1, le=8)
    step_timeout_seconds: int = Field(default=600, ge=30, le=3600)

    @field_validator("nodes")
    @classmethod
    def _unique_keys(cls, value: list[NodeIn]) -> list[NodeIn]:
        keys = [node.node_key for node in value]
        if len(keys) != len(set(keys)):
            raise ValueError("节点标识重复")
        return value


class GraphFromTemplateIn(BaseModel):
    """四角色线性链（Day 8 的流水线，现在只是 DAG 的一个模板）。"""

    project_id: uuid.UUID | None = None
    name: str = Field(default="", max_length=120)
    input: str = Field(min_length=1, max_length=40000)
    max_attempts: int = Field(default=2, ge=1, le=5)
    max_parallelism: int = Field(default=2, ge=1, le=8)
    step_timeout_seconds: int = Field(default=600, ge=30, le=3600)


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    node_key: str
    name: str
    role: str
    agent_name: str
    agent_version: int
    model: str
    status: str
    attempts: int
    input_text: str
    output: Any | None = None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    depends_on: list[str] = Field(default_factory=list)


class EdgeOut(BaseModel):
    from_key: str
    to_key: str


class GraphOut(BaseModel):
    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID | None = None
    name: str
    status: str
    input_text: str
    output: Any | None = None
    error_code: str | None = None
    error_message: str | None = None
    max_attempts: int
    max_parallelism: int
    step_timeout_seconds: int
    total_tokens: int = 0
    nodes: list[NodeOut] = Field(default_factory=list)
    edges: list[EdgeOut] = Field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class GraphListOut(BaseModel):
    items: list[GraphOut]
    next_cursor: str | None = None
    has_more: bool = False


class GraphActionOut(BaseModel):
    """pause / resume / cancel / retry 的统一返回：动作之后的最新快照。"""

    graph: GraphOut
    message: str = ""


class GraphEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    node_id: uuid.UUID | None = None
    kind: str
    from_status: str | None = None
    to_status: str
    detail: Any | None = None
    created_at: datetime


class GraphEventListOut(BaseModel):
    items: list[GraphEventOut]


GraphStatus = Literal[
    "pending", "running", "paused", "succeeded", "failed", "cancelled"
]
