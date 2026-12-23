"""One user may belong to only one team; empty teams remain platform-managed."""

from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Older builds allowed multi-team membership. Keep the earliest membership and
    # remove later duplicates before adding the invariant required by the console.
    op.execute(sa.text("""
        DELETE FROM m01_team_members
        WHERE id IN (
            SELECT id FROM (
                SELECT id,
                       row_number() OVER (
                           PARTITION BY user_id
                           ORDER BY created_at ASC, id ASC
                       ) AS rn
                FROM m01_team_members
            ) duplicates
            WHERE rn > 1
        )
    """))
    op.create_unique_constraint(
        "uq_m01_team_members_user_id", "m01_team_members", ["user_id"]
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_m01_team_members_user_id", "m01_team_members", type_="unique"
    )
