"""Add workspace-scoped tool events to the existing transition log."""

from alembic import op
import sqlalchemy as sa


revision = "0010_tool_events"
down_revision = "0009_token_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("events", "previous_events")
    op.create_table(
        "events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id")),
        sa.Column("sequence", sa.Integer),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False, server_default="run_transition"),
        sa.Column("tool_name", sa.Text),
        sa.Column("agent_role", sa.Text),
        sa.Column("duration_ms", sa.Integer),
        sa.UniqueConstraint("run_id", "sequence"),
        sa.CheckConstraint("""
            (kind = 'run_transition' AND run_id IS NOT NULL AND sequence IS NOT NULL
             AND tool_name IS NULL AND agent_role IS NULL AND duration_ms IS NULL)
            OR
            (kind IN ('tool_completed', 'tool_hook_failed') AND run_id IS NULL AND sequence IS NULL
             AND tool_name IS NOT NULL AND agent_role IS NOT NULL AND duration_ms IS NOT NULL
             AND duration_ms >= 0 AND status IN ('succeeded', 'denied', 'failed'))
        """, name="ck_event_shape"),
    )
    op.execute("INSERT INTO events (run_id, sequence, status) SELECT run_id, sequence, status FROM previous_events ORDER BY rowid")
    op.drop_table("previous_events")


def downgrade() -> None:
    op.rename_table("events", "previous_events")
    op.create_table(
        "events",
        sa.Column("run_id", sa.Text, sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("status", sa.Text, nullable=False),
    )
    op.execute("""
        INSERT INTO events (run_id, sequence, status)
        SELECT run_id, sequence, status FROM previous_events WHERE kind = 'run_transition' ORDER BY id
    """)
    op.drop_table("previous_events")
