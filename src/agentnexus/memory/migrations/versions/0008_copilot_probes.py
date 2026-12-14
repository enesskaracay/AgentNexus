"""Store GitHub Copilot CLI readiness probes."""

from alembic import op
import sqlalchemy as sa


revision = "0008_copilot_probes"
down_revision = "0007_cursor_probes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "copilot_probes",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("provider_id", sa.Text, nullable=False, index=True),
        sa.Column("data", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("copilot_probes")
