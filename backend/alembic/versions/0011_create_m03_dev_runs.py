"""M03 Day 12：开发流水线（运行 + 阶段步骤）。

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m03_dev_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requirement", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("stage", sa.String(length=16), server_default="plan", nullable=False),
        sa.Column("round", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_fix_rounds", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "agent_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("test_exit_code", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_m03_dev_runs_status",
        ),
        sa.CheckConstraint("round >= 0", name="ck_m03_dev_runs_round_non_negative"),
        sa.CheckConstraint(
            "max_fix_rounds BETWEEN 0 AND 3", name="ck_m03_dev_runs_max_fix_rounds"
        ),
        sa.CheckConstraint(
            "length(requirement) BETWEEN 10 AND 20000",
            name="ck_m03_dev_runs_requirement_len",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m03_dev_runs_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m03_dev_runs_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m03_dev_runs_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_dev_runs"),
    )
    op.create_index(
        "ix_m03_dev_runs_team_created", "m03_dev_runs", ["team_id", "created_at"]
    )
    op.create_index(
        "ix_m03_dev_runs_project_created", "m03_dev_runs", ["project_id", "created_at"]
    )

    op.create_table(
        "m03_dev_steps",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("round", sa.Integer(), server_default="0", nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_name", sa.String(length=64), nullable=True),
        sa.Column("agent_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="running", nullable=False),
        sa.Column("input_text", sa.Text(), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')",
            name="ck_m03_dev_steps_status",
        ),
        sa.CheckConstraint("round >= 0", name="ck_m03_dev_steps_round_non_negative"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["m03_dev_runs.id"],
            name="fk_m03_dev_steps_run_id_m03_dev_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["m03_agents.id"],
            name="fk_m03_dev_steps_agent_id_m03_agents",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_dev_steps"),
    )
    op.create_index("ix_m03_dev_steps_run", "m03_dev_steps", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_m03_dev_steps_run", table_name="m03_dev_steps")
    op.drop_table("m03_dev_steps")
    op.drop_index("ix_m03_dev_runs_project_created", table_name="m03_dev_runs")
    op.drop_index("ix_m03_dev_runs_team_created", table_name="m03_dev_runs")
    op.drop_table("m03_dev_runs")
