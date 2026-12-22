"""M08 发布中心的请求/响应模型。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.m08_release.models.image import BUILD_STATUSES


class BuildImageOut(BaseModel):
    removed_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID
    version: int
    tag: str
    commit_sha: str | None
    status: str
    error_code: str | None
    image_id: str | None
    size_bytes: int
    duration_ms: int
    created_at: datetime
    finished_at: datetime | None
    build_log: str = ""


class BuildListOut(BaseModel):
    items: list[BuildImageOut]


class DockerfilePreviewOut(BaseModel):
    path: str
    source: str = Field(description="workspace：使用仓库自带 Dockerfile；generated：平台按技术栈生成")
    stack: str
    dockerfile: str


class BuildStatusOut(BaseModel):
    statuses: list[str] = list(BUILD_STATUSES)
