"""M03 流水线（Day 8）：把多个 Agent 按顺序串起来跑。

为什么单独两张表
----------------
`m03_agent_runs` 记录「一次 Agent 执行」，属于执行层事实；流水线关心的是
「这一串执行属于同一次交付」，以及「卡在第几步、重试了几次」。把它塞进
`m03_agent_runs` 会让每条运行记录都带一个可空的 pipeline_id 和 seq，
既不好查也不好在 UI 上做时间线。

Day 8 只做**线性流水线**（Planner → Architect → Coder → Tester）。
真正的 DAG（分支、并行、条件）是 Day 9 的编排引擎，届时 `m03_pipeline_steps`
会增加 `depends_on` 与 `parallel_group`，表结构不必推倒重来。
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, TimestampMixin, utcnow

PIPELINE_STATUSES = ("pending", "running", "succeeded", "failed", "cancelled")
STEP_STATUSES = ("pending", "running", "succeeded", "failed", "skipped")


def _status_check(column: str, statuses: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{item}'" for item in statuses)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


class Pipeline(Base, TimestampMixin):
    """一次流水线运行（对应「把一句需求变成一套交付物」的一次尝试）。"""

    __tablename__ = "m03_pipelines"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    #: 用户在启动时给的原始需求文本
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    #: 最后一个成功步骤的输出，方便「只看结果」的调用方
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("2")
    )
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

    steps: Mapped[list["PipelineStep"]] = relationship(
        back_populates="pipeline",
        cascade="all, delete-orphan",
        order_by="PipelineStep.seq",
        lazy="selectin",
    )

    __table_args__ = (
        _status_check("status", PIPELINE_STATUSES, "ck_m03_pipelines_status_valid"),
        CheckConstraint("max_attempts >= 1 AND max_attempts <= 5", name="ck_m03_pipelines_attempts"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 120", name="ck_m03_pipelines_name_len"),
        Index("ix_m03_pipelines_team_created", "team_id", "created_at"),
        Index("ix_m03_pipelines_status", "status"),
    )


class PipelineStep(Base):
    """流水线里的一个执行节点：绑定某个 Agent 的某个版本。"""

    __tablename__ = "m03_pipeline_steps"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_pipelines.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_agents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    #: 快照：即使 Agent 之后被改或删，也能说明这一步用的是什么
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    input_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=text("now()")
    )

    pipeline: Mapped[Pipeline] = relationship(back_populates="steps")

    __table_args__ = (
        UniqueConstraint("pipeline_id", "seq", name="uq_m03_pipeline_steps_pipeline_seq"),
        _status_check("status", STEP_STATUSES, "ck_m03_pipeline_steps_status_valid"),
        CheckConstraint("seq >= 1", name="ck_m03_pipeline_steps_seq_positive"),
        CheckConstraint(
            "attempts >= 0 AND attempts <= 10", name="ck_m03_pipeline_steps_attempts"
        ),
        Index("ix_m03_pipeline_steps_pipeline", "pipeline_id", "seq"),
    )


__all__ = ["PIPELINE_STATUSES", "STEP_STATUSES", "Pipeline", "PipelineStep"]
