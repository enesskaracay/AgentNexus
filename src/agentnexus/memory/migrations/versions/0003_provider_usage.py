"""Persist model attempts and reported token usage separately."""

from alembic import op
import sqlalchemy as sa


revision = "0003_provider_usage"
down_revision = "0002_harness"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_attempts",
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("data", sa.Text, nullable=False),
    )
    op.create_table(
        "token_ledger",
        sa.Column("run_id", sa.Text, primary_key=True),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("total_tokens", sa.Integer),
        sa.ForeignKeyConstraint(["run_id", "sequence"], ["provider_attempts.run_id", "provider_attempts.sequence"]),
    )


def downgrade() -> None:
    op.drop_table("token_ledger")
    op.drop_table("provider_attempts")
