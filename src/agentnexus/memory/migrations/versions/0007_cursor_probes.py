"""Store Cursor Agent CLI readiness probes."""

from alembic import op
import sqlalchemy as sa


revision = "0007_cursor_probes"
down_revision = "0006_antigravity_probes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cursor_probes",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("provider_id", sa.Text, nullable=False, index=True),
        sa.Column("data", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("cursor_probes")
