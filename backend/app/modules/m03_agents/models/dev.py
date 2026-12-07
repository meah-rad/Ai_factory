"""M03 开发流水线（Day 12，ADR-028）。

与任务图（DAG）的分工：
- `m03_task_graphs` 是**通用编排**：节点、边、并行、暂停恢复，节点之间只传文本。
- `m03_dev_runs` 是**固定的开发链路**：需求 → 方案 → 编码 → 测试 → 修复，多了一步
  「测试失败后带着失败输出让 Coder 再改」，还额外记录测试命令的真实退出码。
  这个回路无法用无环图表达，所以单独建模，而不是把 DAG 改造成有环图。

表只存「编排状态与审计」；真正的代码在项目工作区里，靠 git 与测试结果判定，
不把文件内容复制进数据库（避免两份真相）。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

DEV_RUN_STATUSES = ("pending", "running", "succeeded", "failed", "cancelled")
DEV_STAGES = ("plan", "design", "code", "test", "tester", "fix", "summary")
DEV_STEP_STATUSES = ("running", "succeeded", "failed")


class DevRun(Base):
    __tablename__ = "m03_dev_runs"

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
    requirement: Mapped[str] = mapped_column(Text, nullable=False)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_project_requirements.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    #: 增量开发开始时的 git 提交，用于回答「这次是在哪一版代码上改的」。
    base_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: 实际注入的项目级 Skill 快照（slug/name/version/checksum）。
    skill_snapshot: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    incremental: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    stage: Mapped[str] = mapped_column(String(16), nullable=False, server_default="plan")
    round: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_fix_rounds: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    # 四类 Agent 的 (id, name, version) 快照：之后改 Agent/改版本不影响这次运行的解读。
    agent_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    test_exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    steps: Mapped[list["DevStep"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="DevStep.id",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_m03_dev_runs_status",
        ),
        CheckConstraint("round >= 0", name="ck_m03_dev_runs_round_non_negative"),
        CheckConstraint(
            "max_fix_rounds BETWEEN 0 AND 3", name="ck_m03_dev_runs_max_fix_rounds"
        ),
        CheckConstraint("length(requirement) BETWEEN 10 AND 20000",
                        name="ck_m03_dev_runs_requirement_len"),
        Index("ix_m03_dev_runs_team_created", "team_id", "created_at"),
        Index("ix_m03_dev_runs_project_created", "project_id", "created_at"),
    )


class DevStep(Base):
    __tablename__ = "m03_dev_steps"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_dev_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(String(16), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_agents.id", ondelete="SET NULL"), nullable=True
    )
    agent_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agent_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="running")
    input_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    run: Mapped[DevRun] = relationship(back_populates="steps")

    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')",
            name="ck_m03_dev_steps_status",
        ),
        CheckConstraint("round >= 0", name="ck_m03_dev_steps_round_non_negative"),
        Index("ix_m03_dev_steps_run", "run_id"),
    )
