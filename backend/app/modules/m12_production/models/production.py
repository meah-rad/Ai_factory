"""M12 完整生产流水线（Day 19，ADR-035）。

一次 Run 固定串起八段：

    需求 → PRD → 任务 → 开发 → 测试 → 构建 → 部署 → 可访问验证

本模块只做**编排与审计**：
- 真正的 PRD 由 Planner Agent 生成，开发由 M03 dev 流水线完成，
  测试由 M07 执行，构建/部署由 M08 完成；
- 状态表记录每一段用了哪个 run、产出什么、耗时多久，便于失败定位与重试；
- 代码永远在工作区与 git 里，本表不复制文件内容。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, TimestampMixin

PRODUCTION_STATUSES = ("pending", "running", "succeeded", "failed", "cancelled")
PRODUCTION_STAGES = (
    "requirement",
    "prd",
    "tasks",
    "develop",
    "test",
    "build",
    "deploy",
    "verify",
)
PRODUCTION_STEP_STATUSES = ("pending", "running", "succeeded", "failed", "skipped")


class ProductionRun(Base, TimestampMixin):
    __tablename__ = "m12_production_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_project_requirements.id", ondelete="SET NULL"),
        nullable=True,
    )
    requirement_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    stage: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="requirement"
    )
    prd: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tasks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    agent_ids: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    dev_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_dev_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    test_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m07_test_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    build_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m08_images.id", ondelete="SET NULL"),
        nullable=True,
    )
    deployment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m08_deployments.id", ondelete="SET NULL"),
        nullable=True,
    )
    app_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    max_fix_rounds: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1"
    )
    total_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    steps: Mapped[list["ProductionStep"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="ProductionStep.seq",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_m12_production_runs_status",
        ),
        CheckConstraint(
            "stage IN ('requirement', 'prd', 'tasks', 'develop', 'test', "
            "'build', 'deploy', 'verify')",
            name="ck_m12_production_runs_stage",
        ),
        CheckConstraint(
            "max_fix_rounds BETWEEN 0 AND 3",
            name="ck_m12_production_runs_max_fix_rounds",
        ),
        CheckConstraint(
            "char_length(requirement_text) BETWEEN 10 AND 20000",
            name="ck_m12_production_runs_requirement_len",
        ),
        Index("ix_m12_production_runs_team_created", "team_id", "created_at"),
        Index("ix_m12_production_runs_project_created", "project_id", "created_at"),
        Index("ix_m12_production_runs_status", "status"),
    )


class ProductionStep(Base):
    __tablename__ = "m12_production_steps"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m12_production_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(String(16), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    input: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[ProductionRun] = relationship(back_populates="steps")

    __table_args__ = (
        UniqueConstraint("run_id", "stage", name="uq_m12_production_steps_run_stage"),
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'skipped')",
            name="ck_m12_production_steps_status",
        ),
        CheckConstraint("seq >= 0", name="ck_m12_production_steps_seq"),
        Index("ix_m12_production_steps_run", "run_id"),
    )
