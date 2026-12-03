"""M03 Day 7：Agent 定义、不可变版本与运行记录。

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m03_agents",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column(
            "role", sa.String(length=32), server_default=sa.text("'custom'"), nullable=False
        ),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column(
            "current_version", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column(
            "enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_m03_agents"),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m03_agents_team_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["m04_providers.id"],
            name="fk_m03_agents_provider_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["m01_users.id"], name="fk_m03_agents_created_by", ondelete="SET NULL"
        ),
        sa.UniqueConstraint("team_id", "name", name="uq_m03_agents_team_name"),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 64", name="ck_m03_agents_name_len"
        ),
        sa.CheckConstraint(
            "role IN ('planner','architect','coder','tester','custom')",
            name="ck_m03_agents_role_valid",
        ),
        sa.CheckConstraint("current_version >= 1", name="ck_m03_agents_version_positive"),
    )
    op.create_index("ix_m03_agents_team_role", "m03_agents", ["team_id", "role"])

    op.create_table(
        "m03_agent_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column(
            "output_schema", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "temperature", sa.Float(), server_default=sa.text("0.2"), nullable=False
        ),
        sa.Column(
            "max_tokens", sa.Integer(), server_default=sa.text("1024"), nullable=False
        ),
        sa.Column("max_steps", sa.Integer(), server_default=sa.text("8"), nullable=False),
        sa.Column(
            "skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tools",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_agent_versions"),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["m03_agents.id"],
            name="fk_m03_agent_versions_agent_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m03_agent_versions_created_by",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "agent_id", "version", name="uq_m03_agent_versions_agent_version"
        ),
        sa.CheckConstraint("version >= 1", name="ck_m03_agent_versions_version_positive"),
        sa.CheckConstraint(
            "temperature >= 0 AND temperature <= 2",
            name="ck_m03_agent_versions_temperature_range",
        ),
        sa.CheckConstraint(
            "max_tokens BETWEEN 1 AND 32768",
            name="ck_m03_agent_versions_max_tokens_range",
        ),
        sa.CheckConstraint(
            "max_steps BETWEEN 1 AND 30", name="ck_m03_agent_versions_max_steps_range"
        ),
        sa.CheckConstraint(
            "char_length(system_prompt) BETWEEN 1 AND 20000",
            name="ck_m03_agent_versions_prompt_len",
        ),
    )

    op.create_table(
        "m03_agent_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "status", sa.String(length=16), server_default=sa.text("'ok'"), nullable=False
        ),
        sa.Column(
            "input",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "prompt_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "completion_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("total_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("latency_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m03_agent_runs"),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m03_agent_runs_team_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["m03_agents.id"],
            name="fk_m03_agent_runs_agent_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m03_agent_runs_project_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("status IN ('ok','error')", name="ck_m03_agent_runs_status_valid"),
    )
    op.create_index(
        "ix_m03_agent_runs_agent_created", "m03_agent_runs", ["agent_id", "created_at"]
    )
    op.create_index(
        "ix_m03_agent_runs_team_created", "m03_agent_runs", ["team_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_m03_agent_runs_team_created", table_name="m03_agent_runs")
    op.drop_index("ix_m03_agent_runs_agent_created", table_name="m03_agent_runs")
    op.drop_table("m03_agent_runs")
    op.drop_table("m03_agent_versions")
    op.drop_index("ix_m03_agents_team_role", table_name="m03_agents")
    op.drop_table("m03_agents")
