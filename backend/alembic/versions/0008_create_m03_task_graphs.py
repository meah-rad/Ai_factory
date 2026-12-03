"""M03 Day 9：流水线升级为通用任务图（DAG）。

三件事，一次迁移完成：

1. 建四张新表（graph / node / edge / event）
2. **把已有的流水线数据搬过来**：一张流水线 = 一张只有线性边的图，
   第 n 步 → 第 n+1 步连一条边，`seq` 变成 `step_<n>` 作为 node_key
3. 删掉 `m03_pipeline_steps` / `m03_pipelines`

为什么数据迁移写在这里而不是「让用户重建」
------------------------------------------
Day 8 已经跑过真实流水线（含 token 计费记录），直接 drop 表等于丢掉这些历史。
迁移可以重放、可以 downgrade，比手工补数据可靠。
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "m03_task_graphs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("input_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("2")),
        sa.Column(
            "max_parallelism", sa.Integer(), nullable=False, server_default=sa.text("2")
        ),
        sa.Column(
            "step_timeout_seconds", sa.Integer(), nullable=False, server_default=sa.text("600")
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        # updated_at 故意留 nullable：TimestampMixin 只给 Python 端默认值（见 Day 6 的漂移事故）
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m03_task_graphs_team_id_m01_teams", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m03_task_graphs_project_id_m02_projects",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m03_task_graphs_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_task_graphs"),
        sa.CheckConstraint(
            "status IN ('pending','running','paused','succeeded','failed','cancelled')",
            name="ck_m03_task_graphs_status_valid",
        ),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 5", name="ck_m03_task_graphs_attempts"),
        sa.CheckConstraint(
            "max_parallelism BETWEEN 1 AND 8", name="ck_m03_task_graphs_parallelism"
        ),
        sa.CheckConstraint(
            "step_timeout_seconds BETWEEN 30 AND 3600", name="ck_m03_task_graphs_timeout"
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 120", name="ck_m03_task_graphs_name_len"
        ),
    )
    op.create_index(
        "ix_m03_task_graphs_team_created",
        "m03_task_graphs",
        ["team_id", "created_at"],
    )
    op.create_index("ix_m03_task_graphs_status", "m03_task_graphs", ["status"])

    op.create_table(
        "m03_task_nodes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("graph_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("node_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("input_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "completion_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["graph_id"],
            ["m03_task_graphs.id"],
            name="fk_m03_task_nodes_graph_id_m03_task_graphs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["m03_agents.id"], name="fk_m03_task_nodes_agent_id_m03_agents", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_task_nodes"),
        sa.UniqueConstraint("graph_id", "node_key", name="uq_m03_task_nodes_graph_key"),
        sa.CheckConstraint(
            "status IN ('pending','running','succeeded','failed','skipped')",
            name="ck_m03_task_nodes_status_valid",
        ),
        sa.CheckConstraint("attempts BETWEEN 0 AND 10", name="ck_m03_task_nodes_attempts"),
    )
    op.create_index("ix_m03_task_nodes_graph", "m03_task_nodes", ["graph_id", "node_key"])

    op.create_table(
        "m03_task_edges",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("graph_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_node_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_node_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["graph_id"],
            ["m03_task_graphs.id"],
            name="fk_m03_task_edges_graph_id_m03_task_graphs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["from_node_id"],
            ["m03_task_nodes.id"],
            name="fk_m03_task_edges_from_node_id_m03_task_nodes",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["to_node_id"],
            ["m03_task_nodes.id"],
            name="fk_m03_task_edges_to_node_id_m03_task_nodes",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_task_edges"),
        sa.UniqueConstraint("from_node_id", "to_node_id", name="uq_m03_task_edges_from_to"),
        sa.CheckConstraint("from_node_id <> to_node_id", name="ck_m03_task_edges_self_loop"),
    )
    op.create_index("ix_m03_task_edges_graph", "m03_task_edges", ["graph_id"])

    op.create_table(
        "m03_task_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("graph_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("node_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=16), nullable=True),
        sa.Column("to_status", sa.String(length=16), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["graph_id"],
            ["m03_task_graphs.id"],
            name="fk_m03_task_events_graph_id_m03_task_graphs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["node_id"],
            ["m03_task_nodes.id"],
            name="fk_m03_task_events_node_id_m03_task_nodes",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_task_events"),
        sa.CheckConstraint(
            "kind IN ('graph_status','node_status')", name="ck_m03_task_events_kind"
        ),
    )
    op.create_index("ix_m03_task_events_graph", "m03_task_events", ["graph_id", "created_at"])

    # ---- 数据迁移：流水线 → 线性图 ----
    op.execute(
        """
        INSERT INTO m03_task_graphs
            (id, team_id, project_id, name, status, input_text, output,
             error_code, error_message, max_attempts, max_parallelism,
             step_timeout_seconds, created_by, started_at, finished_at,
             created_at, updated_at)
        SELECT id, team_id, project_id, name, status, input_text, output,
               error_code, error_message, max_attempts, 2,
               600, created_by, started_at, finished_at,
               created_at, updated_at
        FROM m03_pipelines
        """
    )
    op.execute(
        """
        INSERT INTO m03_task_nodes
            (id, graph_id, node_key, name, agent_id, agent_name, role,
             agent_version, model, status, attempts, input_text, output,
             prompt_tokens, completion_tokens, total_tokens, latency_ms,
             error_code, error_message, started_at, finished_at, created_at)
        SELECT id, pipeline_id, 'step_' || seq, agent_name, agent_id, agent_name, role,
               agent_version, model, status, attempts, COALESCE(input_text, ''), output,
               prompt_tokens, completion_tokens, total_tokens, latency_ms,
               error_code, error_message, started_at, finished_at, created_at
        FROM m03_pipeline_steps
        """
    )
    op.execute(
        """
        INSERT INTO m03_task_edges (graph_id, from_node_id, to_node_id)
        SELECT a.pipeline_id, a.id, b.id
        FROM m03_pipeline_steps AS a
        JOIN m03_pipeline_steps AS b
          ON b.pipeline_id = a.pipeline_id AND b.seq = a.seq + 1
        """
    )

    op.drop_table("m03_pipeline_steps")
    op.drop_table("m03_pipelines")


def downgrade() -> None:
    """降级会丢掉「非流水线形状」（有分支）的图 —— 这是有意的。

    Day 8 的表结构无法表达并行分支，硬塞回去只会得到错误的依赖关系。
    """

    op.create_table(
        "m03_pipelines",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("2")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m03_pipelines_team_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m03_pipelines_project_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m03_pipelines_created_by",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_pipelines"),
        sa.CheckConstraint(
            "status IN ('pending','running','succeeded','failed','cancelled')",
            name="ck_m03_pipelines_status_valid",
        ),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 5", name="ck_m03_pipelines_attempts"),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 120", name="ck_m03_pipelines_name_len"
        ),
    )
    op.create_table(
        "m03_pipeline_steps",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("pipeline_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("input_text", sa.Text(), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "completion_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["pipeline_id"],
            ["m03_pipelines.id"],
            name="fk_m03_pipeline_steps_pipeline_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["m03_agents.id"],
            name="fk_m03_pipeline_steps_agent_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_pipeline_steps"),
        sa.UniqueConstraint("pipeline_id", "seq", name="uq_m03_pipeline_steps_pipeline_seq"),
        sa.CheckConstraint(
            "status IN ('pending','running','succeeded','failed','skipped')",
            name="ck_m03_pipeline_steps_status_valid",
        ),
        sa.CheckConstraint("attempts BETWEEN 0 AND 10", name="ck_m03_pipeline_steps_attempts"),
        sa.CheckConstraint("seq >= 1", name="ck_m03_pipeline_steps_seq_positive"),
    )
    op.create_index(
        "ix_m03_pipeline_steps_pipeline", "m03_pipeline_steps", ["pipeline_id", "seq"]
    )

    # 只回填「线性链」形状的图（每个节点入度/出度都 ≤ 1）
    op.execute(
        """
        INSERT INTO m03_pipelines
            (id, team_id, project_id, name, status, input_text, output,
             error_code, error_message, max_attempts, created_by,
             started_at, finished_at, created_at, updated_at)
        SELECT g.id, g.team_id, g.project_id, g.name, g.status, g.input_text, g.output,
               g.error_code, g.error_message, g.max_attempts, g.created_by,
               g.started_at, g.finished_at, g.created_at, g.updated_at
        FROM m03_task_graphs AS g
        WHERE NOT EXISTS (
            SELECT 1 FROM m03_task_edges AS e
            WHERE e.graph_id = g.id GROUP BY e.to_node_id HAVING COUNT(*) > 1
        )
        AND NOT EXISTS (
            SELECT 1 FROM m03_task_edges AS e
            WHERE e.graph_id = g.id GROUP BY e.from_node_id HAVING COUNT(*) > 1
        )
        """
    )
    op.execute(
        """
        INSERT INTO m03_pipeline_steps
            (id, pipeline_id, seq, agent_id, agent_name, role, agent_version, model,
             status, attempts, input_text, output, prompt_tokens, completion_tokens,
             total_tokens, latency_ms, error_code, error_message, started_at,
             finished_at, created_at)
        SELECT n.id, n.graph_id,
               ROW_NUMBER() OVER (PARTITION BY n.graph_id ORDER BY n.node_key),
               n.agent_id, n.agent_name, n.role, n.agent_version, n.model,
               n.status, n.attempts, n.input_text, n.output, n.prompt_tokens,
               n.completion_tokens, n.total_tokens, n.latency_ms, n.error_code,
               n.error_message, n.started_at, n.finished_at, n.created_at
        FROM m03_task_nodes AS n
        WHERE n.graph_id IN (SELECT id FROM m03_pipelines)
        """
    )

    op.drop_table("m03_task_events")
    op.drop_table("m03_task_edges")
    op.drop_table("m03_task_nodes")
    op.drop_table("m03_task_graphs")
