"""Store Antigravity capability and readiness probes."""

from alembic import op
import sqlalchemy as sa


revision = "0006_antigravity_probes"
down_revision = "0005_claude_probes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "antigravity_probes",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("provider_id", sa.Text, nullable=False, index=True),
        sa.Column("data", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("antigravity_probes")
