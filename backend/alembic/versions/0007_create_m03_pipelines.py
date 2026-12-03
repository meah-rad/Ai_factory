"""Day 8：M03 流水线（线性链）。

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

PIPELINE_STATUSES = ("pending", "running", "succeeded", "failed", "cancelled")
STEP_STATUSES = ("pending", "running", "succeeded", "failed", "skipped")


def _status_in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "m03_pipelines",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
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
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m03_pipelines_team_id",
            ondelete="CASCADE",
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
        sa.CheckConstraint(
            _status_in("status", PIPELINE_STATUSES), name="ck_m03_pipelines_status_valid"
        ),
        sa.CheckConstraint(
            "max_attempts >= 1 AND max_attempts <= 5", name="ck_m03_pipelines_attempts"
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 120", name="ck_m03_pipelines_name_len"
        ),
    )
    op.create_index("ix_m03_pipelines_team_created", "m03_pipelines", ["team_id", "created_at"])
    op.create_index("ix_m03_pipelines_status", "m03_pipelines", ["status"])

    op.create_table(
        "m03_pipeline_steps",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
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
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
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
        sa.UniqueConstraint(
            "pipeline_id", "seq", name="uq_m03_pipeline_steps_pipeline_seq"
        ),
        sa.CheckConstraint(
            _status_in("status", STEP_STATUSES), name="ck_m03_pipeline_steps_status_valid"
        ),
        sa.CheckConstraint("seq >= 1", name="ck_m03_pipeline_steps_seq_positive"),
        sa.CheckConstraint(
            "attempts >= 0 AND attempts <= 10", name="ck_m03_pipeline_steps_attempts"
        ),
    )
    op.create_index("ix_m03_pipeline_steps_pipeline", "m03_pipeline_steps", ["pipeline_id", "seq"])


def downgrade() -> None:
    op.drop_index("ix_m03_pipeline_steps_pipeline", table_name="m03_pipeline_steps")
    op.drop_table("m03_pipeline_steps")
    op.drop_index("ix_m03_pipelines_status", table_name="m03_pipelines")
    op.drop_index("ix_m03_pipelines_team_created", table_name="m03_pipelines")
    op.drop_table("m03_pipelines")
