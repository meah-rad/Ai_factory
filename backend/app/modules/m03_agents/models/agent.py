"""M03 Agent 定义、版本与运行记录。

设计要点（ADR-022）
------------------
1. **定义与版本分离**：`m03_agents` 只放"可变元数据"（名称、所属供应商、启用状态），
   真正影响行为的 `system_prompt / tools / skills / 采样参数` 一律进 `m03_agent_versions`，
   且**只追加、不改写**。否则"昨天还好好的、今天变差了"永远查不出原因。
2. **运行时引用具体版本号**：Agent 上记 `current_version`，每次运行把版本号写进
   `m03_agent_runs.agent_version`。回滚 = 把 `current_version` 指回旧版本（Day 8 做）。
3. **不用 `current_version_id` 外键**：agents 与 agent_versions 互相引用会形成循环外键，
   建表顺序和删除语义都变复杂；用整数版本号 + `(agent_id, version)` 唯一约束等价且简单。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    CheckConstraint,
    Float,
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

AGENT_ROLES = ("planner", "architect", "coder", "tester", "custom")
RUN_STATUSES = ("ok", "error")


class Agent(Base, TimestampMixin):
    __tablename__ = "m03_agents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, server_default="custom")
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 供应商被删除时置空：Agent 定义还在，但运行会得到明确的「未绑定供应商」错误，
    # 而不是让 DBA 在删除供应商时被外键拦住。
    provider_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m04_providers.id", ondelete="SET NULL"),
        nullable=True,
    )
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )

    versions: Mapped[list["AgentVersion"]] = relationship(
        back_populates="agent",
        cascade="all, delete-orphan",
        order_by="AgentVersion.version",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint("team_id", "name", name="uq_m03_agents_team_name"),
        CheckConstraint(
            "char_length(name) BETWEEN 1 AND 64", name="ck_m03_agents_name_len"
        ),
        CheckConstraint(
            "role IN ('planner','architect','coder','tester','custom')",
            name="ck_m03_agents_role_valid",
        ),
        CheckConstraint("current_version >= 1", name="ck_m03_agents_version_positive"),
        Index("ix_m03_agents_team_role", "team_id", "role"),
    )


class AgentVersion(Base):
    """不可变版本：同一 (agent_id, version) 永不修改，改配置就新增一行。"""

    __tablename__ = "m03_agent_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    output_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    temperature: Mapped[float] = mapped_column(Float, nullable=False, server_default="0.2")
    max_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1024")
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False, server_default="8")
    skills: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    tools: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    agent: Mapped[Agent] = relationship(back_populates="versions")

    __table_args__ = (
        UniqueConstraint("agent_id", "version", name="uq_m03_agent_versions_agent_version"),
        CheckConstraint("version >= 1", name="ck_m03_agent_versions_version_positive"),
        CheckConstraint(
            "temperature >= 0 AND temperature <= 2",
            name="ck_m03_agent_versions_temperature_range",
        ),
        CheckConstraint(
            "max_tokens BETWEEN 1 AND 32768", name="ck_m03_agent_versions_max_tokens_range"
        ),
        CheckConstraint(
            "max_steps BETWEEN 1 AND 30", name="ck_m03_agent_versions_max_steps_range"
        ),
        CheckConstraint(
            "char_length(system_prompt) BETWEEN 1 AND 20000",
            name="ck_m03_agent_versions_prompt_len",
        ),
    )


class AgentRun(Base):
    """每次执行一行，成败都记：Token 与耗时是 Day 21 成本管理、Day 24 可视化的原始数据。"""

    __tablename__ = "m03_agent_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_agents.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m02_projects.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ok")
    input: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    output: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('ok','error')", name="ck_m03_agent_runs_status_valid"
        ),
        Index("ix_m03_agent_runs_agent_created", "agent_id", "created_at"),
        Index("ix_m03_agent_runs_team_created", "team_id", "created_at"),
    )


class AgentToolCall(Base):
    """每次工具调用一行（Day 11）：审计「Agent 到底改了什么、跑过什么命令」。

    与 run.output 里的快照是**冗余**的，但两者用途不同：表用于跨运行检索与统计
    （Day 24 可视化、Day 26 安全审计），快照用于接口一次返回、避免 N+1。
    """

    __tablename__ = "m03_agent_tool_calls"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m03_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    tool: Mapped[str] = mapped_column(String(64), nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ok")
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_preview: Mapped[str] = mapped_column(String(4000), nullable=False, server_default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint("step >= 1", name="ck_m03_agent_tool_calls_step_positive"),
        CheckConstraint(
            "status IN ('ok','error','denied')",
            name="ck_m03_agent_tool_calls_status_valid",
        ),
        Index("ix_m03_agent_tool_calls_run_step", "run_id", "step"),
        Index("ix_m03_agent_tool_calls_team_created", "team_id", "created_at"),
    )
