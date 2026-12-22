"""Keep version counters and audit references after physical cleanup."""
import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("m08_images", sa.Column("removed_at", sa.DateTime(timezone=True)))
    op.add_column("m08_deployments", sa.Column("container_removed_at", sa.DateTime(timezone=True)))
    op.alter_column("m08_deploy_targets", "host_port", nullable=True)


def downgrade() -> None:
    # An older binary could try to roll back to a deleted image or restart a removed container.
    bind = op.get_bind()
    if bind.scalar(sa.text("""
        SELECT EXISTS(SELECT FROM m08_images WHERE removed_at IS NOT NULL)
            OR EXISTS(SELECT FROM m08_deployments WHERE container_removed_at IS NOT NULL)
            OR EXISTS(SELECT FROM m08_deploy_targets WHERE host_port IS NULL)
    """)):
        raise RuntimeError("Restore a pre-cleanup backup before downgrading")
    op.alter_column("m08_deploy_targets", "host_port", nullable=False)
    op.drop_column("m08_deployments", "container_removed_at")
    op.drop_column("m08_images", "removed_at")
