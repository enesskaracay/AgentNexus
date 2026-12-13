"""Store continuation packages, pause/switch requests, and test history."""

from alembic import op
import sqlalchemy as sa


revision = "0004_handoff"
down_revision = "0003_provider_usage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run_controls",
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("pause_requested", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("next_provider", sa.Text),
    )
    op.create_table(
        "handoff_packages",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("checkpoint_id", sa.Text, sa.ForeignKey("checkpoints.id"), nullable=False),
        sa.Column("data", sa.Text, nullable=False),
    )
    _replace_test_tables(unique_run=False)


def downgrade() -> None:
    _replace_test_tables(unique_run=True)
    op.drop_table("handoff_packages")
    op.drop_table("run_controls")


def _replace_test_tables(*, unique_run: bool) -> None:
    op.rename_table("test_runs", "previous_test_runs")
    op.rename_table("tool_invocations", "previous_tool_invocations")
    op.create_table(
        "tool_invocations",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id"), nullable=False, unique=unique_run),
        sa.Column("name", sa.Text, nullable=False),
    )
    op.create_table(
        "test_runs",
        sa.Column("id", sa.Text, sa.ForeignKey("tool_invocations.id"), primary_key=True),
        sa.Column("data", sa.Text, nullable=False),
    )
    filter_sql = "WHERE rowid IN (SELECT max(rowid) FROM previous_tool_invocations GROUP BY run_id)" if unique_run else ""
    op.execute(f"INSERT INTO tool_invocations SELECT * FROM previous_tool_invocations {filter_sql} ORDER BY rowid")
    op.execute("INSERT INTO test_runs SELECT * FROM previous_test_runs WHERE id IN (SELECT id FROM tool_invocations)")
    op.drop_table("previous_test_runs")
    op.drop_table("previous_tool_invocations")
    if not unique_run:
        op.create_index("ix_tool_invocations_run_id", "tool_invocations", ["run_id"])
