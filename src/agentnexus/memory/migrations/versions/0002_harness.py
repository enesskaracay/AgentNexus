"""Keep checkpoint history and persist test executions."""

from alembic import op
import sqlalchemy as sa


revision = "0002_harness"
down_revision = "0001_kernel"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table(
        "checkpoints", naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"}
    ) as batch:
        batch.drop_constraint("uq_checkpoints_run_id", type_="unique")
        batch.add_column(sa.Column("sequence", sa.Integer, nullable=False, server_default="0"))
        batch.create_unique_constraint("uq_checkpoints_run_sequence", ["run_id", "sequence"])

    op.create_table(
        "tool_invocations",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id"), nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
    )
    op.create_table(
        "test_runs",
        sa.Column("id", sa.Text, sa.ForeignKey("tool_invocations.id"), primary_key=True),
        sa.Column("data", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("test_runs")
    op.drop_table("tool_invocations")
    op.execute("DELETE FROM checkpoints WHERE rowid NOT IN (SELECT MAX(rowid) FROM checkpoints GROUP BY run_id)")
    with op.batch_alter_table("checkpoints") as batch:
        batch.drop_constraint("uq_checkpoints_run_sequence", type_="unique")
        batch.drop_column("sequence")
        batch.create_unique_constraint("uq_checkpoints_run_id", ["run_id"])
