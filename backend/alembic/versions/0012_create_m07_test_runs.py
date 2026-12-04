"""M07 Day 14：测试中心（运行历史 + 用例结果）。

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m07_test_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("command", sa.String(length=200), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("errors", sa.Integer(), nullable=False),
        sa.Column("skipped", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("output", sa.Text(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'passed', 'failed', 'error', 'cancelled')",
            name="ck_m07_test_runs_status",
        ),
        sa.CheckConstraint("total >= 0", name="ck_m07_test_runs_total_non_negative"),
        sa.CheckConstraint("passed >= 0", name="ck_m07_test_runs_passed_non_negative"),
        sa.CheckConstraint("failed >= 0", name="ck_m07_test_runs_failed_non_negative"),
        sa.CheckConstraint("errors >= 0", name="ck_m07_test_runs_errors_non_negative"),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m07_test_runs_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m07_test_runs_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m07_test_runs_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m07_test_runs"),
    )
    op.create_index(
        "ix_m07_test_runs_team_created", "m07_test_runs", ["team_id", "created_at"]
    )
    op.create_index(
        "ix_m07_test_runs_project_created",
        "m07_test_runs",
        ["project_id", "created_at"],
    )

    op.create_table(
        "m07_test_cases",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("traceback", sa.Text(), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('passed', 'failed', 'error', 'skipped')",
            name="ck_m07_test_cases_status",
        ),
        sa.CheckConstraint(
            "kind IN ('assertion', 'import', 'syntax', 'timeout', 'environment', "
            "'runtime', 'unknown')",
            name="ck_m07_test_cases_kind",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["m07_test_runs.id"],
            name="fk_m07_test_cases_run_id_m07_test_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m07_test_cases"),
    )
    op.create_index("ix_m07_test_cases_run", "m07_test_cases", ["run_id"])
    op.create_index("ix_m07_test_cases_kind", "m07_test_cases", ["kind"])


def downgrade() -> None:
    op.drop_index("ix_m07_test_cases_kind", table_name="m07_test_cases")
    op.drop_index("ix_m07_test_cases_run", table_name="m07_test_cases")
    op.drop_table("m07_test_cases")
    op.drop_index("ix_m07_test_runs_project_created", table_name="m07_test_runs")
    op.drop_index("ix_m07_test_runs_team_created", table_name="m07_test_runs")
    op.drop_table("m07_test_runs")
