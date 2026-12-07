"""M12 完整生产流水线（Day 19）。

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "m12_production_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requirement_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("requirement_text", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default="pending", nullable=False
        ),
        sa.Column(
            "stage",
            sa.String(length=16),
            server_default="requirement",
            nullable=False,
        ),
        sa.Column("prd", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("tasks", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("agent_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("dev_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("test_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("build_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("deployment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("app_url", sa.String(length=300), nullable=True),
        sa.Column(
            "max_fix_rounds", sa.Integer(), server_default="1", nullable=False
        ),
        sa.Column("total_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m12_production_runs_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m12_production_runs_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m12_production_runs_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["m02_project_requirements.id"],
            name="fk_m12_production_runs_requirement_id_m02_project_requirements",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["dev_run_id"],
            ["m03_dev_runs.id"],
            name="fk_m12_production_runs_dev_run_id_m03_dev_runs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["test_run_id"],
            ["m07_test_runs.id"],
            name="fk_m12_production_runs_test_run_id_m07_test_runs",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["build_id"],
            ["m08_images.id"],
            name="fk_m12_production_runs_build_id_m08_images",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["m08_deployments.id"],
            name="fk_m12_production_runs_deployment_id_m08_deployments",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m12_production_runs"),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_m12_production_runs_status",
        ),
        sa.CheckConstraint(
            "stage IN ('requirement', 'prd', 'tasks', 'develop', 'test', "
            "'build', 'deploy', 'verify')",
            name="ck_m12_production_runs_stage",
        ),
        sa.CheckConstraint(
            "max_fix_rounds BETWEEN 0 AND 3",
            name="ck_m12_production_runs_max_fix_rounds",
        ),
        sa.CheckConstraint(
            "char_length(requirement_text) BETWEEN 10 AND 20000",
            name="ck_m12_production_runs_requirement_len",
        ),
    )
    op.create_index(
        "ix_m12_production_runs_team_created",
        "m12_production_runs",
        ["team_id", "created_at"],
    )
    op.create_index(
        "ix_m12_production_runs_project_created",
        "m12_production_runs",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_m12_production_runs_status", "m12_production_runs", ["status"]
    )

    op.create_table(
        "m12_production_steps",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default="pending", nullable=False
        ),
        sa.Column("input", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["m12_production_runs.id"],
            name="fk_m12_production_steps_run_id_m12_production_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m12_production_steps"),
        sa.UniqueConstraint(
            "run_id", "stage", name="uq_m12_production_steps_run_stage"
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'succeeded', 'failed', 'skipped')",
            name="ck_m12_production_steps_status",
        ),
        sa.CheckConstraint("seq >= 0", name="ck_m12_production_steps_seq"),
    )
    op.create_index(
        "ix_m12_production_steps_run", "m12_production_steps", ["run_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_m12_production_steps_run", table_name="m12_production_steps")
    op.drop_table("m12_production_steps")
    op.drop_index("ix_m12_production_runs_status", table_name="m12_production_runs")
    op.drop_index(
        "ix_m12_production_runs_project_created", table_name="m12_production_runs"
    )
    op.drop_index(
        "ix_m12_production_runs_team_created", table_name="m12_production_runs"
    )
    op.drop_table("m12_production_runs")
