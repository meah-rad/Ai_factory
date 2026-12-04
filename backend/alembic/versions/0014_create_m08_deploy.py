"""M08 Day 16：应用部署目标与部署记录。

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m08_deploy_targets",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("app_host", sa.String(length=160), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("image_ref", sa.String(length=200), nullable=True),
        sa.Column("env", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_deployment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_deployed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('traefik', 'port')", name="ck_m08_deploy_targets_kind"),
        sa.CheckConstraint(
            "port >= 1 AND port <= 65535", name="ck_m08_deploy_targets_port"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m08_deploy_targets_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m08_deploy_targets_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m08_deploy_targets_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m08_deploy_targets"),
        sa.UniqueConstraint("project_id", name="uq_m08_deploy_targets_project"),
        sa.UniqueConstraint("app_host", name="uq_m08_deploy_targets_host"),
    )
    op.create_index("ix_m08_deploy_targets_team", "m08_deploy_targets", ["team_id"])

    op.create_table(
        "m08_deployments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("image_ref", sa.String(length=200), nullable=False),
        sa.Column("container_name", sa.String(length=80), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("url", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("log", sa.Text(), nullable=False),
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
        sa.CheckConstraint("revision >= 1", name="ck_m08_deployments_revision_positive"),
        sa.CheckConstraint(
            "status IN ('pending', 'deploying', 'deployed', 'failed', 'stopped')",
            name="ck_m08_deployments_status",
        ),
        sa.CheckConstraint("port >= 1 AND port <= 65535", name="ck_m08_deployments_port"),
        sa.ForeignKeyConstraint(
            ["target_id"],
            ["m08_deploy_targets.id"],
            name="fk_m08_deployments_target_id_m08_deploy_targets",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m08_deployments_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m08_deployments_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m08_deployments_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m08_deployments"),
        sa.UniqueConstraint(
            "target_id", "revision", name="uq_m08_deployments_target_revision"
        ),
    )
    op.create_index(
        "ix_m08_deployments_project_created", "m08_deployments", ["project_id", "created_at"]
    )
    op.create_index(
        "ix_m08_deployments_team_created", "m08_deployments", ["team_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_m08_deployments_team_created", table_name="m08_deployments")
    op.drop_index("ix_m08_deployments_project_created", table_name="m08_deployments")
    op.drop_table("m08_deployments")
    op.drop_index("ix_m08_deploy_targets_team", table_name="m08_deploy_targets")
    op.drop_table("m08_deploy_targets")
