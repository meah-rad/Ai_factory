"""M03 任务编排（Day 9）：通用 DAG 引擎，流水线是它的特例。

为什么不再用「步骤 + seq」
-------------------------
Day 8 的流水线是线性的：第 2 步的输入就是第 1 步的输出。一旦允许分支
（架构设计与编码可以并行、两者都完成后才进测试），顺序号就无法表达
「下一步是谁」——需要的是一张**边表**。

所以 Day 9 把 `m03_pipelines / m03_pipeline_steps` 迁移成四张表：

- `m03_task_graphs`：一次编排（状态、输入、全局参数）
- `m03_task_nodes`：节点（`node_key` 是图内唯一的稳定标识，如 `planner`）
- `m03_task_edges`：依赖边（`from → to` 表示 to 依赖 from）
- `m03_task_events`：状态流转事件（只追加，用于回答「谁在什么时候把它改成了 failed」）

节点上仍保留 Agent 快照（name/role/version/model），理由同 ADR-022：
历史记录要能回答「当时用的是哪个 prompt 版本」。

图内参数：
- `max_parallelism`：同时最多跑几个节点（全局另有信号量封顶）
- `step_timeout_seconds`：单个节点调用的超时（分钟级任务必须有上限）
- `max_attempts`：单个节点失败后的最大尝试次数
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, TimestampMixin

GRAPH_STATUSES = ("pending", "running", "paused", "succeeded", "failed", "cancelled")
NODE_STATUSES = ("pending", "running", "succeeded", "failed", "skipped")

#: `paused` 只在「运行中」出现；终态是 succeeded / failed / cancelled。
_TERMINAL = ("succeeded", "failed", "cancelled")


class TaskGraph(Base, TimestampMixin):
    __tablename__ = "m03_task_graphs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m02_projects.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )
    input_text: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    output: Mapped[Any | None] = mapped_column(JSONB, nullable=True)

    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)

    #: 单节点最大尝试次数与并行度；超时按节点计，默认 10 分钟。
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("2"))
    max_parallelism: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("2")
    )
    step_timeout_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("600")
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    nodes: Mapped[list["TaskNode"]] = relationship(
        back_populates="graph",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="TaskNode.node_key",
    )
    edges: Mapped[list["TaskEdge"]] = relationship(
        back_populates="graph", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('" + "','".join(GRAPH_STATUSES) + "')",
            name="ck_m03_task_graphs_status_valid",
        ),
        CheckConstraint("max_attempts BETWEEN 1 AND 5", name="ck_m03_task_graphs_attempts"),
        CheckConstraint(
            "max_parallelism BETWEEN 1 AND 8", name="ck_m03_task_graphs_parallelism"
        ),
        CheckConstraint(
            "step_timeout_seconds BETWEEN 30 AND 3600",
            name="ck_m03_task_graphs_timeout",
        ),
        CheckConstraint("char_length(name) BETWEEN 1 AND 120", name="ck_m03_task_graphs_name_len"),
        Index("ix_m03_task_graphs_team_created", "team_id", "created_at"),
        Index("ix_m03_task_graphs_status", "status"),
    )


class TaskNode(Base):
    __tablename__ = "m03_task_nodes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    graph_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_task_graphs.id", ondelete="CASCADE"), nullable=False
    )
    #: 图内稳定标识（模板键或用户给的 key），边用它来建立依赖关系。
    node_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)

    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_agents.id", ondelete="RESTRICT"), nullable=False
    )
    #: 执行时的快照：事后改 Agent 不能让历史记录失真（ADR-022/023）。
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    input_text: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    output: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    graph: Mapped[TaskGraph] = relationship(back_populates="nodes")

    __table_args__ = (
        UniqueConstraint("graph_id", "node_key", name="uq_m03_task_nodes_graph_key"),
        CheckConstraint(
            "status IN ('" + "','".join(NODE_STATUSES) + "')",
            name="ck_m03_task_nodes_status_valid",
        ),
        CheckConstraint("attempts BETWEEN 0 AND 10", name="ck_m03_task_nodes_attempts"),
        Index("ix_m03_task_nodes_graph", "graph_id", "node_key"),
    )


class TaskEdge(Base):
    __tablename__ = "m03_task_edges"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    graph_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_task_graphs.id", ondelete="CASCADE"), nullable=False
    )
    from_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_task_nodes.id", ondelete="CASCADE"), nullable=False
    )
    #: `to` 依赖 `from`：from 成功后 to 才有资格进入就绪队列。
    to_node_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_task_nodes.id", ondelete="CASCADE"), nullable=False
    )

    graph: Mapped[TaskGraph] = relationship(back_populates="edges")

    __table_args__ = (
        UniqueConstraint(
            "from_node_id", "to_node_id", name="uq_m03_task_edges_from_to"
        ),
        CheckConstraint("from_node_id <> to_node_id", name="ck_m03_task_edges_self_loop"),
        Index("ix_m03_task_edges_graph", "graph_id"),
    )


class TaskEvent(Base):
    """状态流转事件（只追加）。

    不是为了给 UI 用——UI 看节点当前状态就够了；这是为了事后回答
    「它什么时候被标成 failed、是谁触发的」，以及 Day 24 的可视化时间轴。
    """

    __tablename__ = "m03_task_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    graph_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_task_graphs.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m03_task_nodes.id", ondelete="CASCADE"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    to_status: Mapped[str] = mapped_column(String(16), nullable=False)
    detail: Mapped[Any | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "kind IN ('graph_status','node_status')", name="ck_m03_task_events_kind"
        ),
        Index("ix_m03_task_events_graph", "graph_id", "created_at"),
    )


__all__ = [
    "GRAPH_STATUSES",
    "NODE_STATUSES",
    "TaskEdge",
    "TaskEvent",
    "TaskGraph",
    "TaskNode",
]
