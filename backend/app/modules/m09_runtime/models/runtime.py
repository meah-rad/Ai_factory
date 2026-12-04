"""M09 运行管理中心：容器采样与日志（Day 17）。

表用 bigserial 主键：采样/日志是高写入、低频读取的时序数据，UUID 只会浪费空间；
保留期由后台清理任务控制（默认 14 天，ADR-033）。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base


class ContainerStat(Base):
    __tablename__ = "m09_container_stats"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m02_projects.id", ondelete="CASCADE"), nullable=False
    )
    deployment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m08_deployments.id", ondelete="CASCADE"), nullable=False
    )
    container_name: Mapped[str] = mapped_column(String(80), nullable=False)
    cpu_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mem_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_rx_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    net_tx_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sampled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_m09_container_stats_deployment_sampled", "deployment_id", "sampled_at"),
        Index("ix_m09_container_stats_team_sampled", "team_id", "sampled_at"),
    )


class LogEntry(Base):
    __tablename__ = "m09_log_entries"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m02_projects.id", ondelete="CASCADE"), nullable=False
    )
    deployment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m08_deployments.id", ondelete="CASCADE"), nullable=False
    )
    container_name: Mapped[str] = mapped_column(String(80), nullable=False)
    ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stream: Mapped[str] = mapped_column(String(8), nullable=False, default="stdout")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_m09_log_entries_deployment_ts", "deployment_id", "ts"),
        Index("ix_m09_log_entries_created", "created_at"),
    )
