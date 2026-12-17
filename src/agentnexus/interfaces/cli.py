"""CLI entry point for the offline AgentNexus kernel."""

from asyncio import run as run_async
import json
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError
import typer

from agentnexus.agents.registry import AgentRegistry
from agentnexus.application.operations import WorkspaceService, provider_summaries
from agentnexus.coding_tools.antigravity import AntigravityCli
from agentnexus.coding_tools.claude import ClaudeCode
from agentnexus.coding_tools.copilot import CopilotCli
from agentnexus.coding_tools.cursor import CursorAgent
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import RunRecord, TaskStatus
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.providers.config import (
    AntigravityProfile, ClaudeProfile, CopilotProfile, CursorProfile, load_profiles,
)
from agentnexus.workspace.bootstrap import initialize_workspace
from agentnexus.workspace.git import GitWorkspace


app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
agents = typer.Typer(no_args_is_help=True, help="Inspect the target repository's agent manifests.")
providers = typer.Typer(no_args_is_help=True, help="Inspect configured inference providers.")
mcp = typer.Typer(no_args_is_help=True, help="Use the local Reviewer MCP tool.")
app.add_typer(agents, name="agents")
app.add_typer(providers, name="providers")
app.add_typer(mcp, name="mcp")
WorkspaceOption = Annotated[Path, typer.Option("--workspace", help="Path inside the target Git repository.")]
RunArgument = Annotated[str | None, typer.Argument(help="Run id. Defaults to the latest checkpointed run.")]


@app.command()
def init(workspace: WorkspaceOption = Path(".")) -> None:
    """Initialize AgentNexus in an existing Git repository."""
    try:
        target = GitWorkspace.discover(workspace)
        store = SqliteRunStore.for_workspace(target)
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
    with _command_errors():
        record = _service(workspace).run(goal, workflow, provider)
    _report_record(record)


@app.command()
def resume(
    run_id: RunArgument = None,
    workspace: WorkspaceOption = Path("."),
    provider: Annotated[str | None, typer.Option("--provider", help="Continue with an explicit profile or manual.")] = None,
) -> None:
    """Continue a saved run without replaying completed steps."""
    with _command_errors():
        continued = _service(workspace).resume(run_id, provider)
    _report_record(continued)


@app.command()
def handoff(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Publish a manual continuation package from the latest saved evidence."""
    with _command_errors():
        _echo(_service(workspace).handoff(run_id))


@app.command()
def pause(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Pause a run at its next durable checkpoint."""
    with _command_errors():
        result = _service(workspace).pause(run_id)
        if isinstance(result, RunRecord):
            _report_record(result)
        else:
            _echo(result)


@app.command("switch-provider")
def switch_provider(provider: str, run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Queue a provider choice for the next unfinished model step."""
    with _command_errors():
        service = _service(workspace)
        record = service.status(run_id)
        if provider != "manual" and provider not in load_profiles(service.workspace):
            raise AgentNexusError(f"Unknown inference provider '{provider}'.")
        service.store.switch_provider(record.run.id, provider)
        _echo({"run_id": record.run.id, "next_provider": provider})


@app.command()
def status(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Show a run and its latest durable checkpoint."""
    with _command_errors():
        _echo(_service(workspace).status(run_id).model_dump(mode="json"))


@app.command()
def history(
    workspace: WorkspaceOption = Path("."),
    limit: Annotated[int, typer.Option(min=1, max=100)] = 10,
) -> None:
    """List recent runs, their statuses, and provider usage."""
    with _command_errors():
        _echo(_service(workspace).history(limit))


@app.command()
def review(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Compare the current worktree with the recorded approval candidate."""
    with _command_errors():
        evidence = _service(workspace).review(run_id)
        del evidence["checkpoint_id"]
        _echo(evidence)


@app.command()
def approve(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Accept the verified snapshot of a run."""
    with _command_errors():
        record = _service(workspace).approve(run_id)
    _report_record(record)


@app.command()
def ui(workspace: WorkspaceOption = Path("."), port: Annotated[int, typer.Option(min=1024, max=65535)] = 8765) -> None:
    """Serve the local control center for one initialized Git repository."""
    with _command_errors():
        if find_spec("starlette") is None or find_spec("uvicorn") is None:
            raise AgentNexusError("Install the UI extra with: python -m pip install '.[ui]'")
        from agentnexus.interfaces.web import serve

        serve(workspace, port)


def _report_record(record: RunRecord) -> None:
    _echo(record.model_dump(mode="json"))
    if record.task.status in (TaskStatus.failed, TaskStatus.handoff_required):
        raise typer.Exit(1)


def _echo(value: object) -> None:
    typer.echo(json.dumps(value, indent=2))


@agents.command("list")
def list_agents(workspace: WorkspaceOption = Path(".")) -> None:
    """List the agents and tool permissions declared in the target repository."""
    try:
        registry = AgentRegistry(GitWorkspace.discover(workspace))
    except (AgentNexusError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    profiles = [{"id": manifest.id, "permissions": sorted(manifest.permissions),
                 **({"skills": sorted(manifest.skills)} if manifest.skills else {})}
                for manifest in registry.manifests.values()]
    typer.echo(json.dumps(profiles, indent=2))


@providers.command("list")
def list_providers(workspace: WorkspaceOption = Path(".")) -> None:
    """List declared provider profiles without contacting their endpoints."""
    try:
        result = provider_summaries(GitWorkspace.discover(workspace))
    except (AgentNexusError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    typer.echo(json.dumps(result, indent=2))


@providers.command("probe")
def probe_provider(provider: str, workspace: WorkspaceOption = Path(".")) -> None:
    """Probe a configured coding CLI profile and save safe metadata."""
    with _command_errors():
        service = _service(workspace)
        target, store = service.workspace, service.store
        profile = load_profiles(target).get(provider)
        if isinstance(profile, CursorProfile):
            result = CursorAgent(target, provider).probe
        elif isinstance(profile, CopilotProfile):
            result = CopilotCli(target, provider).probe
        elif isinstance(profile, (ClaudeProfile, AntigravityProfile)):
            factory = ClaudeCode if isinstance(profile, ClaudeProfile) else AntigravityCli
            result = factory(target, provider).probe
        else:
            raise AgentNexusError(f"'{provider}' is not a configured Claude Code, Antigravity, Cursor, or Copilot profile.")
        store.save_provider_probe(result)
        _echo(result.model_dump(mode="json"))
    if result.status != "ready":
        raise typer.Exit(1)


@mcp.command("serve")
def serve_mcp(workspace: WorkspaceOption = Path("."), role: str = "reviewer") -> None:
    """Serve the single Git status tool to a local stdio MCP client."""
    with _command_errors():
        _require_mcp_sdk()
        from agentnexus.interfaces.mcp import serve

        run_async(serve(workspace, role))


@mcp.command("git-status")
def mcp_git_status(workspace: WorkspaceOption = Path("."), role: str = "reviewer") -> None:
    """Request Git status through the local MCP server."""
    with _command_errors():
        _require_mcp_sdk()
        from agentnexus.interfaces.mcp import read_status

        _echo(run_async(read_status(workspace, role)))


@mcp.command("events")
def mcp_events(
    workspace: WorkspaceOption = Path("."), limit: Annotated[int, typer.Option(min=1, max=100)] = 20,
) -> None:
    """List recent tool completion and hook failure events."""
    with _command_errors():
        _echo(_service(workspace).store.tool_events(limit))


def _require_mcp_sdk() -> None:
    if find_spec("mcp") is None:
        raise AgentNexusError("Install the MCP extra with: python -m pip install '.[mcp]'")


def _service(workspace: Path) -> WorkspaceService:
    return WorkspaceService(GitWorkspace.discover(workspace), notify=lambda message: typer.echo(message, err=True))


@contextmanager
def _command_errors() -> Iterator[None]:
    try:
        yield
    except (AgentNexusError, CommandError, OSError, SQLAlchemyError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc


if __name__ == "__main__":
    app()
