"""Add stable host port assignments for deployed apps.

Revision ID: 0026
Revises: 0025
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("m08_deploy_targets", sa.Column("host_port", sa.Integer(), nullable=True))
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id FROM m08_deploy_targets ORDER BY created_at, id")).fetchall()
    if len(rows) > 2001:
        raise RuntimeError("Existing deploy targets exceed the 14100-16100 host port pool")
    for index, row in enumerate(rows):
        bind.execute(
            sa.text("UPDATE m08_deploy_targets SET host_port = :port WHERE id = :id"),
            {"port": 14100 + index, "id": row.id},
        )
    op.alter_column("m08_deploy_targets", "host_port", nullable=False)
    op.create_unique_constraint("uq_m08_deploy_targets_host_port", "m08_deploy_targets", ["host_port"])
    op.create_check_constraint(
        "ck_m08_deploy_targets_host_port", "m08_deploy_targets", "host_port >= 14100 AND host_port <= 16100"
    )


def downgrade() -> None:
    op.drop_constraint("ck_m08_deploy_targets_host_port", "m08_deploy_targets", type_="check")
    op.drop_constraint("uq_m08_deploy_targets_host_port", "m08_deploy_targets", type_="unique")
    op.drop_column("m08_deploy_targets", "host_port")
