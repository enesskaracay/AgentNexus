"""Store Claude Code runtime probe results without raw process output."""

from alembic import op
import sqlalchemy as sa


revision = "0005_claude_probes"
down_revision = "0004_handoff"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "claude_probes",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("provider_id", sa.Text, nullable=False, index=True),
        sa.Column("data", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("claude_probes")
