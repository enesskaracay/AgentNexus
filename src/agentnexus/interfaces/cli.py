"""CLI entry point for the offline AgentNexus kernel."""

import json
from pathlib import Path
from typing import Annotated

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError
import typer

from agentnexus.agents.registry import AgentRegistry
from agentnexus.application.run import run_goal
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.memory.markdown import write_handoff
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.config import CompatibleProfile, load_profiles, select_provider
from agentnexus.workspace.bootstrap import initialize_workspace
from agentnexus.workspace.config import load_config
from agentnexus.workspace.git import GitWorkspace, STATE_DATABASE, STATE_DIRECTORY, STATE_FILES


app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
agents = typer.Typer(no_args_is_help=True, help="Inspect the target repository's agent manifests.")
providers = typer.Typer(no_args_is_help=True, help="Inspect configured inference providers.")
app.add_typer(agents, name="agents")
app.add_typer(providers, name="providers")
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
    workflow: Annotated[str | None, typer.Option("--workflow", help="Run a named offline workflow.")] = None,
    provider: Annotated[str, typer.Option("--provider", help="Select a configured inference provider.")] = "fake",
) -> None:
    """Run one task, execute configured tests, and print the saved JSON record."""
    try:
        target = GitWorkspace.discover(workspace)
        store = _run_store(target)
        store.require_database()
        config = load_config(target)
        test_command = tuple(config.tests.command)
        planned = load_workflow(target, goal, workflow, has_test_command=bool(test_command))
        model_provider = select_provider(target, provider)
        store.initialize()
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
            goal, target, model_provider, store, limits=config.budget, tests=tests,
            workflow=planned, on_checkpoint=publish_handoff,
        )
    except (AgentNexusError, CommandError, OSError, SQLAlchemyError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    if handoff_error is not None:
        typer.echo(f"Checkpoint saved. Could not publish handoff: {handoff_error}", err=True)
    typer.echo(json.dumps(record.model_dump(mode="json"), indent=2))
    if record.task.status in (TaskStatus.failed, TaskStatus.handoff_required):
        raise typer.Exit(1)


@agents.command("list")
def list_agents(workspace: WorkspaceOption = Path(".")) -> None:
    """List the agents and tool permissions declared in the target repository."""
    try:
        registry = AgentRegistry(GitWorkspace.discover(workspace))
    except (AgentNexusError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    profiles = [{"id": manifest.id, "permissions": sorted(manifest.permissions)}
                for manifest in registry.manifests.values()]
    typer.echo(json.dumps(profiles, indent=2))


@providers.command("list")
def list_providers(workspace: WorkspaceOption = Path(".")) -> None:
    """List declared provider profiles without contacting their endpoints."""
    try:
        profiles = load_profiles(GitWorkspace.discover(workspace))
    except (AgentNexusError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    result = [{"id": profile.id, "kind": profile.kind,
               "model": profile.model if isinstance(profile, CompatibleProfile) else None}
              for profile in profiles.values()]
    typer.echo(json.dumps(result, indent=2))


def _run_store(workspace: GitWorkspace) -> SqliteRunStore:
    paths = {name: workspace.managed_path(f"{STATE_DIRECTORY}/{name}") for name in STATE_FILES}
    return SqliteRunStore(paths[STATE_DATABASE])


if __name__ == "__main__":
    app()
