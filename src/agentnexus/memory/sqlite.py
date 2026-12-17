"""SQLite persistence for runs, task state, transitions, and checkpoints."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from sqlite3 import Connection

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.engine import Connection as SqlConnection
from sqlalchemy.pool import NullPool

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.handoff import HandoffPackage, RunControl
from agentnexus.domain.models import (
    AntigravityProbe, Checkpoint, ClaudeProbe, CopilotProbe, CursorProbe, ProviderAttempt,
    Run, RunRecord, Task, TaskStatus, TestRun, TokenUsage, ToolCompletion,
)
from agentnexus.workspace.git import GitWorkspace, STATE_DATABASE, STATE_DIRECTORY, STATE_FILES


class SqliteRunStore:
    def __init__(self, database: Path) -> None:
        self.database = database
        self.engine = create_engine(
            URL.create("sqlite+pysqlite", database=str(database)), poolclass=NullPool
        )
        event.listen(self.engine, "connect", _enable_foreign_keys)

    @classmethod
    def for_workspace(cls, workspace: GitWorkspace) -> "SqliteRunStore":
        paths = {name: workspace.managed_path(f"{STATE_DIRECTORY}/{name}") for name in STATE_FILES}
        return cls(paths[STATE_DATABASE])

    def initialize(self) -> None:
        config = Config()
        migrations = Path(__file__).with_name("migrations").as_posix().replace("%", "%%")
        config.set_main_option("script_location", migrations)
        with self.engine.begin() as connection:
            # SQLite's default driver mode does not begin a transaction for DDL.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    def save_run(self, record: RunRecord) -> None:
        self.require_database()
        with self.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO tasks (id, data) VALUES (:id, :data)"),
                {"id": record.task.id, "data": record.task.model_dump_json()},
            )
            connection.execute(
                text("INSERT INTO runs (id, task_id, data) VALUES (:id, :task_id, :data)"),
                {"id": record.run.id, "task_id": record.task.id, "data": record.run.model_dump_json()},
            )
            _save_checkpoint(connection, record, sequence=0)

    def advance_run(self, record: RunRecord, previous_checkpoint_id: str) -> None:
        self.require_database()
        with self.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            latest = connection.execute(
                text("SELECT id, sequence FROM checkpoints WHERE run_id = :id ORDER BY sequence DESC LIMIT 1"),
                {"id": record.run.id},
            ).one_or_none()
            if latest is None or latest.id != previous_checkpoint_id:
                raise AgentNexusError("The run checkpoint changed. Reload the run before advancing it.")
            connection.execute(
                text("UPDATE tasks SET data = :data WHERE id = :id"),
                {"id": record.task.id, "data": record.task.model_dump_json()},
            )
            connection.execute(
                text("UPDATE runs SET data = :data WHERE id = :id"),
                {"id": record.run.id, "data": record.run.model_dump_json()},
            )
            _save_checkpoint(connection, record, sequence=latest.sequence + 1)
            if record.task.status == TaskStatus.paused:
                connection.execute(text("UPDATE run_controls SET pause_requested = 0 WHERE run_id = :id"),
                                   {"id": record.run.id})

    def load_run(self, run_id: str | None = None) -> RunRecord | None:
        self.require_database()
        with self.engine.connect() as connection:
            connection.exec_driver_sql("BEGIN")
            if run_id is None:
                run_id = _latest_id(connection)
            return _load_run(connection, run_id) if run_id is not None else None

    def history(self, limit: int) -> list[dict]:
        self.require_database()
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT r.id AS run_id, t.id AS task_id, json_extract(t.data, '$.status') AS status,
                       json_extract(t.data, '$.goal') AS goal, json_extract(r.data, '$.provider_id') AS provider_id,
                       coalesce(json_extract(r.data, '$.attempts'), 0) AS attempts,
                       coalesce(json_extract(r.data, '$.tokens_used'), 0) AS tokens_used
                FROM runs r JOIN tasks t ON r.task_id = t.id ORDER BY r.rowid DESC LIMIT :limit
            """), {"limit": limit})
            return [dict(row) for row in rows.mappings()]

    def save_tool_event(self, completion: ToolCompletion, *, hook_failed: bool = False) -> None:
        kind = "tool_hook_failed" if hook_failed else "tool_completed"
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO events (kind, tool_name, agent_role, duration_ms, status)
                VALUES (:kind, :tool_name, :agent_role, :duration_ms, :status)
            """), dict(completion.model_dump(), kind=kind))

    def tool_events(self, limit: int) -> list[dict]:
        with self.engine.connect() as connection:
            rows = connection.execute(text("""
                SELECT kind, tool_name, agent_role, duration_ms, status FROM events
                WHERE kind IN ('tool_completed', 'tool_hook_failed') ORDER BY id DESC LIMIT :limit
            """), {"limit": limit}).mappings()
            return [dict(row) for row in rows]

    def control(self, run_id: str) -> RunControl:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT pause_requested, next_provider FROM run_controls WHERE run_id = :id"), {"id": run_id},
            ).one_or_none()
            return RunControl() if row is None else RunControl.model_validate(dict(row._mapping))

    def request_pause(self, run_id: str, requested: bool = True) -> None:
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO run_controls (run_id, pause_requested) VALUES (:id, :requested)
                ON CONFLICT (run_id) DO UPDATE SET pause_requested = excluded.pause_requested
            """), {"id": run_id, "requested": requested})

    def switch_provider(self, run_id: str, provider_id: str | None) -> None:
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO run_controls (run_id, next_provider) VALUES (:id, :provider)
                ON CONFLICT (run_id) DO UPDATE SET next_provider = excluded.next_provider
            """), {"id": run_id, "provider": provider_id})

    def save_handoff(self, package: HandoffPackage) -> HandoffPackage:
        with self.engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO handoff_packages (id, run_id, checkpoint_id, data)
                VALUES (:id, :run_id, :checkpoint_id, :data) ON CONFLICT (id) DO NOTHING
            """), {"id": package.id, "run_id": package.run_id, "checkpoint_id": package.checkpoint_id,
                    "data": package.model_dump_json()})
            data = connection.execute(text("SELECT data FROM handoff_packages WHERE id = :id"),
                                      {"id": package.id}).scalar_one()
            return HandoffPackage.model_validate_json(data)

    def latest_handoff(self, run_id: str) -> HandoffPackage | None:
        with self.engine.connect() as connection:
            data = connection.execute(text("""
                SELECT data FROM handoff_packages WHERE run_id = :id ORDER BY rowid DESC LIMIT 1
            """), {"id": run_id}).scalar_one_or_none()
            return HandoffPackage.model_validate_json(data) if data is not None else None

    def latest_probe(self, kind: str, provider_id: str) -> dict | None:
        tables = {"claude": "claude_probes", "cursor": "cursor_probes",
                  "antigravity": "antigravity_probes", "copilot": "copilot_probes"}
        if kind not in tables:
            return None
        with self.engine.connect() as connection:
            row = connection.execute(text(f"""
                SELECT json_extract(data, '$.status') AS status, json_extract(data, '$.checked_at') AS checked_at
                FROM {tables[kind]} WHERE provider_id = :provider ORDER BY rowid DESC LIMIT 1
            """), {"provider": provider_id}).mappings().first()
            return dict(row) if row else None

    def save_claude_probe(self, probe: ClaudeProbe) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO claude_probes (id, provider_id, data) VALUES (:id, :provider_id, :data)"),
                {"id": probe.id, "provider_id": probe.provider_id, "data": probe.model_dump_json()},
            )

    def save_provider_probe(self, probe: ClaudeProbe | AntigravityProbe | CursorProbe | CopilotProbe) -> None:
        if isinstance(probe, ClaudeProbe):
            self.save_claude_probe(probe)
            return
        statement = {
            CursorProbe: "INSERT INTO cursor_probes (id, provider_id, data) VALUES (:id, :provider_id, :data)",
            AntigravityProbe: "INSERT INTO antigravity_probes (id, provider_id, data) VALUES (:id, :provider_id, :data)",
            CopilotProbe: "INSERT INTO copilot_probes (id, provider_id, data) VALUES (:id, :provider_id, :data)",
        }[type(probe)]
        with self.engine.begin() as connection:
            connection.execute(
                text(statement),
                {"id": probe.id, "provider_id": probe.provider_id, "data": probe.model_dump_json()},
            )

    @contextmanager
    def latest_for_projection(self) -> Iterator[RunRecord | None]:
        """Serialize publication of the current checkpoint across CLI processes."""
        self.require_database()
        with self.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            run_id = _latest_id(connection)
            yield _load_run(connection, run_id) if run_id is not None else None

    def require_database(self) -> None:
        if not self.database.is_file():
            raise AgentNexusError("AgentNexus is uninitialized in this workspace. Run 'agentnexus init'.")


def _enable_foreign_keys(connection: Connection, _record: object) -> None:
    connection.execute("PRAGMA foreign_keys = ON").close()


def _latest_id(connection: SqlConnection) -> str | None:
    return connection.execute(text("SELECT run_id FROM checkpoints ORDER BY rowid DESC LIMIT 1")).scalar_one_or_none()


def _save_checkpoint(connection: SqlConnection, record: RunRecord, sequence: int) -> None:
    connection.execute(
        text("""
            INSERT INTO events (run_id, sequence, status) VALUES (:run_id, :sequence, :status)
            ON CONFLICT (run_id, sequence) DO NOTHING
        """),
        [
            {"run_id": record.run.id, "sequence": index, "status": status.value}
            for index, status in enumerate(record.transitions)
        ],
    )
    connection.execute(
        text("INSERT INTO checkpoints (id, run_id, sequence, data) VALUES (:id, :run_id, :sequence, :data)"),
        {"id": record.checkpoint.id, "run_id": record.run.id, "sequence": sequence,
         "data": record.checkpoint.model_dump_json()},
    )
    _save_provider_attempts(connection, record)
    if record.test_run is not None:
        connection.execute(
            text("""
                INSERT INTO tool_invocations (id, run_id, name) VALUES (:id, :run_id, 'run_tests')
                ON CONFLICT (id) DO NOTHING
            """),
            {"id": record.test_run.id, "run_id": record.run.id},
        )
        connection.execute(
            text("""
                INSERT INTO test_runs (id, data) VALUES (:id, :data)
                ON CONFLICT (id) DO UPDATE SET data = excluded.data
            """),
            {"id": record.test_run.id, "data": record.test_run.model_dump_json()},
        )


def _save_provider_attempts(connection: SqlConnection, record: RunRecord) -> None:
    for attempt in record.provider_attempts:
        identity = {"run_id": record.run.id, "sequence": attempt.sequence}
        connection.execute(
            text("""
                INSERT INTO provider_attempts (run_id, sequence, data) VALUES (:run_id, :sequence, :data)
                ON CONFLICT (run_id, sequence) DO UPDATE SET data = excluded.data
            """),
            dict(identity, data=attempt.model_dump_json(exclude={"usage"})),
        )
        if attempt.usage is not None:
            connection.execute(
                text("""
                    INSERT INTO token_ledger (
                        run_id, sequence, input_tokens, output_tokens, total_tokens, cached_input_tokens, cache_write_input_tokens
                    )
                    VALUES (
                        :run_id, :sequence, :input_tokens, :output_tokens, :total_tokens, :cached_input_tokens, :cache_write_input_tokens
                    )
                    ON CONFLICT (run_id, sequence) DO UPDATE SET
                        input_tokens = excluded.input_tokens,
                        output_tokens = excluded.output_tokens,
                        total_tokens = excluded.total_tokens,
                        cached_input_tokens = excluded.cached_input_tokens,
                        cache_write_input_tokens = excluded.cache_write_input_tokens
                """),
                identity | attempt.usage.model_dump(),
            )


def _load_run(connection: SqlConnection, run_id: str) -> RunRecord | None:
    row = connection.execute(
        text("""
            SELECT tasks.data AS task, runs.data AS run, checkpoints.data AS checkpoint,
                   test_runs.data AS test_run
            FROM runs
            JOIN tasks ON tasks.id = runs.task_id
            JOIN checkpoints ON checkpoints.run_id = runs.id
            LEFT JOIN tool_invocations ON tool_invocations.id = (
                SELECT id FROM tool_invocations WHERE run_id = runs.id ORDER BY rowid DESC LIMIT 1
            )
            LEFT JOIN test_runs ON test_runs.id = tool_invocations.id
            WHERE runs.id = :id
            ORDER BY checkpoints.sequence DESC LIMIT 1
        """),
        {"id": run_id},
    ).one_or_none()
    if row is None:
        return None
    statuses = connection.execute(
        text("SELECT status FROM events WHERE run_id = :id AND kind = 'run_transition' ORDER BY sequence"),
        {"id": run_id},
    ).scalars().all()
    return RunRecord(
        task=Task.model_validate_json(row.task),
        run=Run.model_validate_json(row.run),
        transitions=[TaskStatus(status) for status in statuses],
        checkpoint=Checkpoint.model_validate_json(row.checkpoint),
        test_run=TestRun.model_validate_json(row.test_run) if row.test_run is not None else None,
        provider_attempts=_load_provider_attempts(connection, run_id),
    )


def _load_provider_attempts(connection: SqlConnection, run_id: str) -> list[ProviderAttempt]:
    rows = connection.execute(
        text("""
            SELECT provider_attempts.data, token_ledger.input_tokens, token_ledger.output_tokens, token_ledger.total_tokens,
                   token_ledger.cached_input_tokens, token_ledger.cache_write_input_tokens
            FROM provider_attempts
            LEFT JOIN token_ledger USING (run_id, sequence)
            WHERE provider_attempts.run_id = :id
            ORDER BY provider_attempts.sequence
        """),
        {"id": run_id},
    )
    attempts = []
    for row in rows:
        attempt = ProviderAttempt.model_validate_json(row.data)
        counts = dict(total_tokens=row.total_tokens, input_tokens=row.input_tokens, output_tokens=row.output_tokens,
                      cached_input_tokens=row.cached_input_tokens, cache_write_input_tokens=row.cache_write_input_tokens)
        if any(count is not None for count in counts.values()):
            attempt.usage = TokenUsage(**counts)
        attempts.append(attempt)
    return attempts
