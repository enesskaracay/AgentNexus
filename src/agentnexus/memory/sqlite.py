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
from agentnexus.domain.models import Checkpoint, Run, RunRecord, Task, TaskStatus, TestRun


class SqliteRunStore:
    def __init__(self, database: Path) -> None:
        self.database = database
        self.engine = create_engine(
            URL.create("sqlite+pysqlite", database=str(database)), poolclass=NullPool
        )
        event.listen(self.engine, "connect", _enable_foreign_keys)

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

    def load_run(self, run_id: str) -> RunRecord | None:
        self.require_database()
        with self.engine.connect() as connection:
            connection.exec_driver_sql("BEGIN")
            return _load_run(connection, run_id)

    @contextmanager
    def latest_for_projection(self) -> Iterator[RunRecord | None]:
        """Serialize publication of the current checkpoint across CLI processes."""
        self.require_database()
        with self.engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            run_id = connection.execute(
                text("SELECT run_id FROM checkpoints ORDER BY rowid DESC LIMIT 1")
            ).scalar_one_or_none()
            yield _load_run(connection, run_id) if run_id is not None else None

    def require_database(self) -> None:
        if not self.database.is_file():
            raise AgentNexusError("AgentNexus is uninitialized in this workspace. Run 'agentnexus init'.")


def _enable_foreign_keys(connection: Connection, _record: object) -> None:
    connection.execute("PRAGMA foreign_keys = ON").close()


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


def _load_run(connection: SqlConnection, run_id: str) -> RunRecord | None:
    row = connection.execute(
        text("""
            SELECT tasks.data AS task, runs.data AS run, checkpoints.data AS checkpoint,
                   test_runs.data AS test_run
            FROM runs
            JOIN tasks ON tasks.id = runs.task_id
            JOIN checkpoints ON checkpoints.run_id = runs.id
            LEFT JOIN tool_invocations ON tool_invocations.run_id = runs.id
            LEFT JOIN test_runs ON test_runs.id = tool_invocations.id
            WHERE runs.id = :id
            ORDER BY checkpoints.sequence DESC LIMIT 1
        """),
        {"id": run_id},
    ).one_or_none()
    if row is None:
        return None
    statuses = connection.execute(
        text("SELECT status FROM events WHERE run_id = :id ORDER BY sequence"),
        {"id": run_id},
    ).scalars().all()
    return RunRecord(
        task=Task.model_validate_json(row.task),
        run=Run.model_validate_json(row.run),
        transitions=[TaskStatus(status) for status in statuses],
        checkpoint=Checkpoint.model_validate_json(row.checkpoint),
        test_run=TestRun.model_validate_json(row.test_run) if row.test_run is not None else None,
    )
