"""CLI entry point for the offline AgentNexus kernel."""

from pathlib import Path
from typing import Annotated

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError
import typer

from agentnexus.application.run import run_goal
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import TaskStatus
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.providers.fake import FakeProvider
from agentnexus.workspace.bootstrap import initialize_workspace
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
    """Run one task with the offline fake provider and print its JSON record."""
    try:
        target = GitWorkspace.discover(workspace)
        store = _run_store(target)
        store.require_database()
        record = run_goal(goal, target, FakeProvider(), store)
    except (AgentNexusError, OSError, SQLAlchemyError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    typer.echo(record.model_dump_json(indent=2))
    if record.task.status == TaskStatus.failed:
        raise typer.Exit(1)


def _run_store(workspace: GitWorkspace) -> SqliteRunStore:
    paths = {name: workspace.managed_path(f"{STATE_DIRECTORY}/{name}") for name in STATE_FILES}
    return SqliteRunStore(paths[STATE_DATABASE])


if __name__ == "__main__":
    app()
