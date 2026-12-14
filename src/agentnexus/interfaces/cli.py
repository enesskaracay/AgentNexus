"""CLI entry point for the offline AgentNexus kernel."""

from asyncio import run as run_async
import json
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from time import monotonic
from typing import Annotated

from alembic.util.exc import CommandError
from sqlalchemy.exc import SQLAlchemyError
import typer

from agentnexus.agents.registry import AgentRegistry
from agentnexus.application.continuation import approve as approve_run
from agentnexus.application.continuation import can_reuse_result, external_delta, set_status
from agentnexus.application.run import run_goal
from agentnexus.coding_tools.antigravity import AntigravityCli
from agentnexus.coding_tools.claude import ClaudeCode
from agentnexus.coding_tools.copilot import CopilotCli
from agentnexus.coding_tools.cursor import CursorAgent
from agentnexus.domain.errors import AgentNexusError, ProviderUnavailable
from agentnexus.domain.models import RunRecord, TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.interfaces.continuation import (
    RECOVERABLE_FAILURES, UnavailableProvider, continue_run, manual_handoff, park_for_handoff, project, require_run,
)
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.config import (
    AntigravityProfile, ClaudeProfile, CompatibleProfile, CopilotProfile, CursorProfile, load_profiles, select_provider,
)
from agentnexus.workspace.bootstrap import initialize_workspace
from agentnexus.workspace.config import load_config
from agentnexus.workspace.git import GitWorkspace
from agentnexus.workspace.lease import WorkspaceBusy, workspace_lease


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
    with _command_errors(), _locked_target(workspace) as (target, store):
        config = load_config(target)
        test_command = tuple(config.tests.command)
        planned = load_workflow(target, goal, workflow, has_test_command=bool(test_command))
        if provider == "manual":
            model_provider = UnavailableProvider(provider, "Manual continuation requested.")
        else:
            try:
                model_provider = select_provider(target, provider, record_probe=store.save_provider_probe)
            except ProviderUnavailable as exc:
                model_provider = UnavailableProvider(provider, str(exc))
        tests = ToolGateway(target, "harness", test_command=test_command) if test_command else None
        deadline = monotonic() + config.budget.max_wall_clock_seconds
        record = run_goal(
            goal, target, model_provider, store, limits=config.budget, tests=tests,
            workflow=planned, on_checkpoint=lambda: project(target, store),
            stop_requested=lambda run_id: store.control(run_id).pause_requested,
        )
        if provider == "manual":
            record = park_for_handoff(target, store, record)
        elif record.task.status == TaskStatus.paused:
            _publish_paused(target, store, record)
        elif record.run.provider_error in RECOVERABLE_FAILURES:
            if isinstance(load_profiles(target).get(provider), (CursorProfile, CopilotProfile)):
                record = park_for_handoff(target, store, record)
            else:
                if isinstance(model_provider, UnavailableProvider) and record.task.status == TaskStatus.failed:
                    record = set_status(record, TaskStatus.handoff_required, store)
                record = continue_run(target, store, config, record, fallback=True, deadline=deadline)
    _report_record(record)


@app.command()
def resume(
    run_id: RunArgument = None,
    workspace: WorkspaceOption = Path("."),
    provider: Annotated[str | None, typer.Option("--provider", help="Continue with an explicit profile or manual.")] = None,
) -> None:
    """Continue a saved run without replaying completed steps."""
    with _command_errors(), _locked_target(workspace) as (target, store):
        record = require_run(store, run_id)
        try:
            continued = continue_run(target, store, load_config(target), record, requested=provider)
        except AgentNexusError:
            _, path = manual_handoff(target, store, require_run(store, record.run.id))
            typer.echo(f"Handoff saved to {path}", err=True)
            raise
        if continued.task.status == TaskStatus.paused:
            _publish_paused(target, store, continued)
    _report_record(continued)


@app.command()
def handoff(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Publish a manual continuation package from the latest saved evidence."""
    with _command_errors(), _locked_target(workspace) as (target, store):
        package, path = manual_handoff(target, store, require_run(store, run_id))
        _echo({"path": str(path), "prompt": package.continuation_prompt(path.relative_to(target.root).as_posix()),
               "package": package.model_dump(mode="json")})


@app.command()
def pause(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Pause a run at its next durable checkpoint."""
    with _command_errors():
        target, store = _open_target(workspace)
        record = require_run(store, run_id)
        if record.task.status not in (TaskStatus.in_progress, TaskStatus.reviewing, TaskStatus.handoff_required, TaskStatus.paused):
            raise AgentNexusError("Only an unfinished run can be paused.")
        try:
            with workspace_lease(target):
                record = require_run(store, record.run.id)
                record = set_status(record, TaskStatus.paused, store)
                _publish_paused(target, store, record)
        except WorkspaceBusy:
            store.request_pause(record.run.id)
            _echo({"run_id": record.run.id, "pause_requested": True})
            return
    _report_record(record)


@app.command("switch-provider")
def switch_provider(provider: str, run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Queue a provider choice for the next unfinished model step."""
    with _command_errors():
        target, store = _open_target(workspace)
        record = require_run(store, run_id)
        if provider != "manual" and provider not in load_profiles(target):
            raise AgentNexusError(f"Unknown inference provider '{provider}'.")
        store.switch_provider(record.run.id, provider)
        _echo({"run_id": record.run.id, "next_provider": provider})


@app.command()
def status(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Show a run and its latest durable checkpoint."""
    with _command_errors():
        _, store = _open_target(workspace)
        _echo(require_run(store, run_id).model_dump(mode="json"))


@app.command()
def history(
    workspace: WorkspaceOption = Path("."),
    limit: Annotated[int, typer.Option(min=1, max=100)] = 10,
) -> None:
    """List recent runs, their statuses, and provider usage."""
    with _command_errors():
        _, store = _open_target(workspace)
        _echo([{"run_id": item.run.id, "task_id": item.task.id, "status": item.task.status,
                "goal": item.task.goal, "provider_id": item.run.provider_id,
                "attempts": item.run.attempts, "tokens_used": item.run.tokens_used} for item in store.history(limit)])


@app.command()
def review(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Compare the current worktree with the recorded approval candidate."""
    with _command_errors(), _locked_target(workspace) as (target, store):
        record = require_run(store, run_id)
        current, dirty = target.capture()
        delta = external_delta(record, current, record.run.provider_id)
        _echo({"run_id": record.run.id, "status": record.task.status, "head": current.head, "dirty_paths": dirty,
               "diff_summary": target.diff_summary(),
               "delta": delta.model_dump(mode="json") if delta else None,
               "approval_current": can_reuse_result(record, current, tuple(load_config(target).tests.command)),
               "test_run": record.test_run.model_dump(mode="json") if record.test_run else None})


@app.command()
def approve(run_id: RunArgument = None, workspace: WorkspaceOption = Path(".")) -> None:
    """Accept the verified snapshot of a run."""
    with _command_errors(), _locked_target(workspace) as (target, store):
        record = approve_run(require_run(store, run_id), target.capture()[0],
                             tuple(load_config(target).tests.command), store)
        project(target, store)
    _report_record(record)

def _publish_paused(target: GitWorkspace, store: SqliteRunStore, record: RunRecord) -> RunRecord:
    _, path = manual_handoff(target, store, record)
    typer.echo(f"Handoff saved to {path}", err=True)
    return record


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
        profiles = load_profiles(GitWorkspace.discover(workspace))
    except (AgentNexusError, OSError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc

    result = [{"id": profile.id, "kind": profile.kind,
               "model": profile.model if isinstance(profile, CompatibleProfile) else None}
              for profile in profiles.values()]
    typer.echo(json.dumps(result, indent=2))


@providers.command("probe")
def probe_provider(provider: str, workspace: WorkspaceOption = Path(".")) -> None:
    """Probe a configured coding CLI profile and save safe metadata."""
    with _command_errors():
        target, store = _open_target(workspace)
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
        _, store = _open_target(workspace)
        _echo(store.tool_events(limit))


def _require_mcp_sdk() -> None:
    if find_spec("mcp") is None:
        raise AgentNexusError("Install the MCP extra with: python -m pip install '.[mcp]'")


def _run_store(workspace: GitWorkspace) -> SqliteRunStore:
    return SqliteRunStore.for_workspace(workspace)


def _open_target(workspace: Path) -> tuple[GitWorkspace, SqliteRunStore]:
    target = GitWorkspace.discover(workspace)
    store = _run_store(target)
    store.require_database()
    store.initialize()
    return target, store


@contextmanager
def _locked_target(workspace: Path) -> Iterator[tuple[GitWorkspace, SqliteRunStore]]:
    target, store = _open_target(workspace)
    with workspace_lease(target):
        yield target, store


@contextmanager
def _command_errors() -> Iterator[None]:
    try:
        yield
    except (AgentNexusError, CommandError, OSError, SQLAlchemyError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc


if __name__ == "__main__":
    app()
