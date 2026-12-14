"""Keep cache counters alongside the input total without adding them to it."""

from alembic import op
import sqlalchemy as sa


revision = "0009_token_cache"
down_revision = "0008_copilot_probes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("token_ledger", sa.Column("cached_input_tokens", sa.Integer))
    op.add_column("token_ledger", sa.Column("cache_write_input_tokens", sa.Integer))


def downgrade() -> None:
    op.drop_column("token_ledger", "cache_write_input_tokens")
    op.drop_column("token_ledger", "cached_input_tokens")
