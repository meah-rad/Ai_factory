"""M05 Day 11：工具调用审计表。

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m03_agent_tool_calls",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("tool", sa.String(length=64), nullable=False),
        sa.Column(
            "arguments",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=16), server_default="ok", nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_preview", sa.String(length=4000), server_default="", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("step >= 1", name="ck_m03_agent_tool_calls_step_positive"),
        sa.CheckConstraint(
            "status IN ('ok','error','denied')",
            name="ck_m03_agent_tool_calls_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["m03_agent_runs.id"],
            name="fk_m03_agent_tool_calls_run_id_m03_agent_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m03_agent_tool_calls_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_agent_tool_calls"),
    )
    op.create_index(
        "ix_m03_agent_tool_calls_run_step",
        "m03_agent_tool_calls",
        ["run_id", "step"],
    )
    op.create_index(
        "ix_m03_agent_tool_calls_team_created",
        "m03_agent_tool_calls",
        ["team_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_m03_agent_tool_calls_team_created", table_name="m03_agent_tool_calls")
    op.drop_index("ix_m03_agent_tool_calls_run_step", table_name="m03_agent_tool_calls")
    op.drop_table("m03_agent_tool_calls")
