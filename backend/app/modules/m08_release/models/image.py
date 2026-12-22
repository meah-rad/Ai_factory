"""M08 发布中心：镜像构建记录（Day 15，ADR-031）。

刻意把「构建请求」和「镜像产物」放在同一张表里：一个版本只对应一次构建，
失败也留痕（build_log 是排障的第一现场）。真正构建发生在本机 builder 服务，
backend 只保存状态与日志。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin

BUILD_STATUSES = ("pending", "building", "succeeded", "failed", "cancelled")
ACTIVE_STATUSES = ("pending", "building")


class BuildImage(Base, TimestampMixin):
    __tablename__ = "m08_images"
    __table_args__ = (
        UniqueConstraint("project_id", "version", name="uq_m08_images_project_version"),
        UniqueConstraint("tag", name="uq_m08_images_tag"),
        CheckConstraint("version >= 1", name="ck_m08_images_version_positive"),
        CheckConstraint(
            "status IN ('pending', 'building', 'succeeded', 'failed', 'cancelled')",
            name="ck_m08_images_status",
        ),
        CheckConstraint("size_bytes >= 0", name="ck_m08_images_size_non_negative"),
        CheckConstraint("duration_ms >= 0", name="ck_m08_images_duration_non_negative"),
        Index("ix_m08_images_project_created", "project_id", "created_at"),
        Index("ix_m08_images_team_created", "team_id", "created_at"),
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
    # 每个项目自增，tag 用它做不可变版本号（同一版本不会被覆盖，靠唯一约束兜底）。
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    tag: Mapped[str] = mapped_column(String(160), nullable=False)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dockerfile: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    build_log: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    image_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
