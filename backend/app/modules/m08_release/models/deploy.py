"""M08 应用部署（Day 16，ADR-032）。

部署目标（DeployTarget）是项目的稳定访问面：端口与域名一次分配、重复使用；
部署记录（Deployment）是每次上线的不可变历史，供 Day 18 做版本回滚。
真正的容器操作发生在 builder 里，backend 只保存状态与日志。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin

DEPLOY_KINDS = ("traefik", "port")
DEPLOY_STATUSES = ("pending", "deploying", "deployed", "failed", "stopped")
ACTIVE_DEPLOY_STATUSES = ("pending", "deploying")


class DeployTarget(Base, TimestampMixin):
    __tablename__ = "m08_deploy_targets"
    __table_args__ = (
        UniqueConstraint("project_id", name="uq_m08_deploy_targets_project"),
        UniqueConstraint("app_host", name="uq_m08_deploy_targets_host"),
        UniqueConstraint("host_port", name="uq_m08_deploy_targets_host_port"),
        CheckConstraint("host_port >= 14100 AND host_port <= 16100", name="ck_m08_deploy_targets_host_port"),
        CheckConstraint("kind IN ('traefik', 'port')", name="ck_m08_deploy_targets_kind"),
        CheckConstraint(
            "port >= 1 AND port <= 65535", name="ck_m08_deploy_targets_port"
        ),
        Index("ix_m08_deploy_targets_team", "team_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m02_projects.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="traefik")
    app_host: Mapped[str] = mapped_column(String(160), nullable=False)
    host_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    image_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    env: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_deployment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    last_deployed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )


class Deployment(Base, TimestampMixin):
    __tablename__ = "m08_deployments"
    __table_args__ = (
        UniqueConstraint("target_id", "revision", name="uq_m08_deployments_target_revision"),
        CheckConstraint("revision >= 1", name="ck_m08_deployments_revision_positive"),
        CheckConstraint(
            "status IN ('pending', 'deploying', 'deployed', 'failed', 'stopped')",
            name="ck_m08_deployments_status",
        ),
        CheckConstraint("port >= 1 AND port <= 65535", name="ck_m08_deployments_port"),
        Index("ix_m08_deployments_project_created", "project_id", "created_at"),
        Index("ix_m08_deployments_team_created", "team_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    target_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m08_deploy_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m02_projects.id", ondelete="CASCADE"), nullable=False
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    container_removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    image_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    container_name: Mapped[str] = mapped_column(String(80), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    url: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    log: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 回滚来源：本记录是用哪一条历史部署的镜像创建的（普通部署为 NULL）。
    rolled_back_from: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m08_deployments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
