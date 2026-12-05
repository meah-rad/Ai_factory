"""M08 Day 18：部署回滚来源列。

回滚不是「把旧容器再启动一次」，而是以旧版本的镜像新建一条部署记录，
因此需要记住它来自哪一条历史部署，便于在详情页展示回滚链路。

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 自引用外键：被回滚来源的部署记录即使以后被清理，也不应连带删除新的部署。
    op.add_column(
        "m08_deployments",
        sa.Column("rolled_back_from", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_m08_deployments_rolled_back_from_m08_deployments",
        "m08_deployments",
        "m08_deployments",
        ["rolled_back_from"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_m08_deployments_rolled_back_from",
        "m08_deployments",
        ["rolled_back_from"],
    )


def downgrade() -> None:
    op.drop_index("ix_m08_deployments_rolled_back_from", table_name="m08_deployments")
    op.drop_constraint(
        "fk_m08_deployments_rolled_back_from_m08_deployments",
        "m08_deployments",
        type_="foreignkey",
    )
    op.drop_column("m08_deployments", "rolled_back_from")
