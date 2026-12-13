"""CLI entry point for the offline AgentNexus kernel."""

import json
from pathlib import Path
from typing import Annotated

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError
import typer

from agentnexus.application.run import run_goal
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.memory.markdown import write_handoff
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.providers.fake import FakeProvider
from agentnexus.workspace.bootstrap import initialize_workspace
from agentnexus.workspace.config import load_config
from agentnexus.workspace.git import GitWorkspace, STATE_DATABASE, STATE_DIRECTORY, STATE_FILES


app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
WorkspaceOption = Annotated[Path, typer.Option("--workspace", help="Path inside the target Git repository.")]


@app.command()
def init(workspace: WorkspaceOption = Path(".")) -> None:
    """Initialize AgentNexus in an existing Git repository."""
    try:
        target = GitWorkspace.discover(workspace)
        store = _run_store(target)
        created = initialize_workspace(target)
        store.initialize()
    except (AgentNexusError, CommandError, OSError, SQLAlchemyError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    typer.echo(f"Initialized {target.root} ({len(created)} new context and configuration files).")


@app.command()
def run(
    goal: Annotated[str, typer.Argument(help="Goal to record and process.")],
    workspace: WorkspaceOption = Path("."),
) -> None:
    """Run one task, execute configured tests, and print the saved JSON record."""
    try:
        target = GitWorkspace.discover(workspace)
        store = _run_store(target)
        store.require_database()
        config = load_config(target)
        store.initialize()
        test_command = tuple(config.tests.command)
        tests = ToolGateway(target, "harness", test_command=test_command) if test_command else None
        handoff_error = None

        def publish_handoff() -> None:
            nonlocal handoff_error
            try:
                with store.latest_for_projection() as latest:
                    if latest is not None:
                        write_handoff(target, latest)
            except (AgentNexusError, OSError) as exc:
                handoff_error = str(exc)
            else:
                handoff_error = None

        record = run_goal(
            goal, target, FakeProvider(), store, limits=config.budget, tests=tests,
            on_checkpoint=publish_handoff,
        )
    except (AgentNexusError, CommandError, OSError, SQLAlchemyError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    if handoff_error is not None:
        typer.echo(f"Checkpoint saved. Could not publish handoff: {handoff_error}", err=True)
    typer.echo(json.dumps(record.model_dump(mode="json"), indent=2))
    if record.task.status == TaskStatus.failed:
        raise typer.Exit(1)


def _run_store(workspace: GitWorkspace) -> SqliteRunStore:
    paths = {name: workspace.managed_path(f"{STATE_DIRECTORY}/{name}") for name in STATE_FILES}
    return SqliteRunStore(paths[STATE_DATABASE])


if __name__ == "__main__":
    app()
