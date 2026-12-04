"""M11 应用使用分析：访问事件 / 日聚合 / 评分卡 / 采集位点（Day 17，ADR-016）

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m11_visit_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("deployment_id", sa.UUID(), nullable=True),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=1024), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("bytes_out", sa.BigInteger(), nullable=False),
        sa.Column("ip_hash", sa.String(length=64), nullable=False),
        sa.Column("ua_family", sa.String(length=32), nullable=False),
        sa.Column("referer_host", sa.String(length=255), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["deployment_id"], ["m08_deployments.id"], name="fk_m11_visit_events_deployment_id", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["m02_projects.id"], name="fk_m11_visit_events_project_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m11_visit_events_team_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m11_visit_events"),
    )
    op.create_index("ix_m11_visit_events_project_ts", "m11_visit_events", ["project_id", "ts"])
    op.create_index("ix_m11_visit_events_team_ts", "m11_visit_events", ["team_id", "ts"])
    op.create_index("ix_m11_visit_events_ts", "m11_visit_events", ["ts"])

    op.create_table(
        "m11_app_metrics_daily",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("pv", sa.Integer(), nullable=False),
        sa.Column("uv", sa.Integer(), nullable=False),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.Column("errors_5xx", sa.Integer(), nullable=False),
        sa.Column("p95_ms", sa.Integer(), nullable=False),
        sa.Column("bytes_out", sa.BigInteger(), nullable=False),
        sa.Column("cpu_seconds", sa.Float(), nullable=False),
        sa.Column("mem_mb_hours", sa.Float(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["m02_projects.id"], name="fk_m11_app_metrics_daily_project_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m11_app_metrics_daily_team_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("project_id", "day", name="pk_m11_app_metrics_daily"),
    )
    op.create_index("ix_m11_app_metrics_daily_team_day", "m11_app_metrics_daily", ["team_id", "day"])

    op.create_table(
        "m11_app_scorecards",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("grade", sa.String(length=8), nullable=False),
        sa.Column("factors", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["m02_projects.id"], name="fk_m11_app_scorecards_project_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("project_id", "day", name="pk_m11_app_scorecards"),
    )

    op.create_table(
        "m11_ingest_cursors",
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("inode", sa.BigInteger(), nullable=False),
        sa.Column("offset", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("source", name="pk_m11_ingest_cursors"),
    )

    op.create_table(
        "m11_project_notes",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("team_id", sa.UUID(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["m01_users.id"], name="fk_m11_project_notes_created_by", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["m02_projects.id"], name="fk_m11_project_notes_project_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["m01_teams.id"], name="fk_m11_project_notes_team_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m11_project_notes"),
    )


def downgrade() -> None:
    op.drop_table("m11_project_notes")
    op.drop_table("m11_ingest_cursors")
    op.drop_table("m11_app_scorecards")
    op.drop_table("m11_app_metrics_daily")
    op.drop_table("m11_visit_events")
