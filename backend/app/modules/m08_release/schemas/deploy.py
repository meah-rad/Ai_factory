"""M08 部署的请求/响应模型（Day 16，ADR-032）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.m08_release.models.deploy import DEPLOY_STATUSES


class DeployTargetIn(BaseModel):
    kind: Literal["traefik", "port"] = "traefik"
    app_host: str | None = Field(
        default=None,
        max_length=160,
        description="访问域名；留空自动生成。HTTPS 模式仅接受平台为本项目分配的域名",
    )
    image_ref: str | None = Field(default=None, max_length=200)
    env: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True

    @field_validator("env")
    @classmethod
    def _env_shape(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 20:
            raise ValueError("环境变量最多 20 个")
        for key, item in value.items():
            if not key or len(key) > 64:
                raise ValueError("环境变量名长度必须在 1–64 之间")
            if not all(ch.isupper() or ch.isdigit() or ch == "_" for ch in key):
                raise ValueError("环境变量名只能包含大写字母、数字和下划线")
            if not key[0].isalpha():
                raise ValueError("环境变量名必须以字母开头")
            if len(item) > 1024:
                raise ValueError("环境变量值不能超过 1024 字符")
        return value


class DeployTargetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID
    kind: str
    app_host: str
    host_port: int | None
    port: int
    image_ref: str | None
    env: dict[str, str] = Field(default_factory=dict)
    enabled: bool
    last_deployment_id: uuid.UUID | None
    last_deployed_at: datetime | None
    created_at: datetime
    updated_at: datetime | None


class DeploymentIn(BaseModel):
    image_ref: str | None = Field(default=None, max_length=200)
    build_id: uuid.UUID | None = None


class DeploymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID
    target_id: uuid.UUID
    container_removed_at: datetime | None = None
    revision: int
    image_ref: str
    container_name: str
    port: int
    url: str
    status: str
    error_code: str | None
    rolled_back_from: uuid.UUID | None = None
    log: str = ""
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class DeploymentListOut(BaseModel):
    items: list[DeploymentOut]


class DeployPlanOut(BaseModel):
    """部署页需要的上下文：可用镜像、目标、端口占用与状态枚举。"""

    target: DeployTargetOut | None
    images: list[str]
    ports_used: list[int]
    statuses: list[str] = list(DEPLOY_STATUSES)
    base_domain: str
