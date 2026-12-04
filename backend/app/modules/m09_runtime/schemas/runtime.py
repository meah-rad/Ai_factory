"""M09 运行管理接口模型（Day 17）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ContainerStatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cpu_pct: float
    mem_mb: float
    net_rx_mb: float
    net_tx_mb: float
    sampled_at: datetime


class RuntimeContainerOut(BaseModel):
    deployment_id: uuid.UUID
    container_name: str
    image_ref: str
    revision: int
    url: str
    port: int
    deployment_status: str
    container_status: str
    exit_code: int = 0
    restart_count: int = 0
    started_at: str = ""
    cpu_pct: float = 0.0
    mem_mb: float = 0.0
    anomalies: list[str] = Field(default_factory=list)


class RuntimeOverviewOut(BaseModel):
    items: list[RuntimeContainerOut]
    sampled_at: datetime


class LogEntryOut(BaseModel):
    id: int
    ts: datetime | None
    stream: str
    message: str


class LogListOut(BaseModel):
    deployment_id: uuid.UUID
    container_name: str
    items: list[LogEntryOut]
    truncated: bool = False
