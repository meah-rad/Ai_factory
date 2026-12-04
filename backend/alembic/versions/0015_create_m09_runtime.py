"""M09 运行管理：容器采样与日志（Day 17，ADR-033）

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m09_container_stats",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("deployment_id", sa.UUID(), nullable=False),
        sa.Column("container_name", sa.String(length=80), nullable=False),
        sa.Column("cpu_pct", sa.Float(), nullable=False),
        sa.Column("mem_mb", sa.Float(), nullable=False),
        sa.Column("net_rx_mb", sa.Float(), nullable=False),
        sa.Column("net_tx_mb", sa.Float(), nullable=False),
        sa.Column(
            "sampled_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"], ["m08_deployments.id"], name="fk_m09_container_stats_deployment_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["m02_projects.id"], name="fk_m09_container_stats_project_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m09_container_stats_team_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m09_container_stats"),
    )
    op.create_index(
        "ix_m09_container_stats_deployment_sampled",
        "m09_container_stats",
        ["deployment_id", "sampled_at"],
    )
    op.create_index(
        "ix_m09_container_stats_team_sampled",
        "m09_container_stats",
        ["team_id", "sampled_at"],
    )

    op.create_table(
        "m09_log_entries",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("deployment_id", sa.UUID(), nullable=False),
        sa.Column("container_name", sa.String(length=80), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stream", sa.String(length=8), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"], ["m08_deployments.id"], name="fk_m09_log_entries_deployment_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["m02_projects.id"], name="fk_m09_log_entries_project_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m09_log_entries_team_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m09_log_entries"),
    )
    op.create_index("ix_m09_log_entries_deployment_ts", "m09_log_entries", ["deployment_id", "ts"])
    op.create_index("ix_m09_log_entries_created", "m09_log_entries", ["created_at"])


def downgrade() -> None:
    op.drop_table("m09_log_entries")
    op.drop_table("m09_container_stats")
