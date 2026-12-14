"""Coordinate CLI continuation, provider selection, and manual publication."""

from pathlib import Path
from time import monotonic

import typer

from agentnexus.application.continuation import build_handoff, can_reuse_result, set_status
from agentnexus.application.run import resume_goal
from agentnexus.domain.errors import AgentNexusError, ProviderFailure, ProviderUnavailable
from agentnexus.domain.handoff import HandoffPackage
from agentnexus.domain.models import ProviderErrorCode, RunRecord, StepResult, TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.memory.markdown import write_handoff
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.config import load_profiles, select_provider
from agentnexus.workspace.config import WorkspaceConfig
from agentnexus.workspace.git import GitWorkspace


RECOVERABLE_FAILURES = frozenset({
    ProviderErrorCode.rate_limited, ProviderErrorCode.quota_exhausted, ProviderErrorCode.authentication,
    ProviderErrorCode.unavailable, ProviderErrorCode.transport, ProviderErrorCode.timeout,
    ProviderErrorCode.rejected_request, ProviderErrorCode.invalid_output,
})


class UnavailableProvider:
    def __init__(self, provider_id: str, reason: str) -> None:
        self.id = provider_id
        self.reason = reason

    def complete(self, goal: str, step: str) -> StepResult:
        raise ProviderFailure(ProviderErrorCode.unavailable, self.reason)


def require_run(store: SqliteRunStore, run_id: str | None) -> RunRecord:
    record = store.load_run(run_id)
    if record is None:
        raise AgentNexusError(f"Unknown run '{run_id}'." if run_id else "This workspace has no recorded runs.")
    return record


def project(workspace: GitWorkspace, store: SqliteRunStore) -> None:
    try:
        with store.latest_for_projection() as latest:
            if latest is not None:
                write_handoff(workspace, latest)
    except (AgentNexusError, OSError) as exc:
        typer.echo(f"Checkpoint saved. Could not publish handoff: {exc}", err=True)


def manual_handoff(workspace: GitWorkspace, store: SqliteRunStore, record: RunRecord) -> tuple[HandoffPackage, Path]:
    fingerprint, dirty_paths = workspace.capture()
    package = store.save_handoff(build_handoff(record, fingerprint, dirty_paths))
    path = write_handoff(workspace, record, package)
    return package, path


def park_for_handoff(workspace: GitWorkspace, store: SqliteRunStore, record: RunRecord) -> RunRecord:
    if record.task.status in (TaskStatus.in_progress, TaskStatus.reviewing, TaskStatus.paused, TaskStatus.failed):
        record = set_status(record, TaskStatus.handoff_required, store)
    _, path = manual_handoff(workspace, store, record)
    typer.echo(f"Handoff saved to {path}", err=True)
    return record


def continue_run(
    workspace: GitWorkspace,
    store: SqliteRunStore,
    config: WorkspaceConfig,
    record: RunRecord,
    *,
    requested: str | None = None,
    fallback: bool = False,
    deadline: float | None = None,
) -> RunRecord:
    if deadline is None:
        deadline = monotonic() + config.budget.max_wall_clock_seconds
    command = tuple(config.tests.command)
    fingerprint, dirty_paths = workspace.capture()
    if requested == "manual":
        return park_for_handoff(workspace, store, record)
    if can_reuse_result(record, fingerprint, command):
        return record

    planned = None
    if record.run.workflow is not None:
        planned = load_workflow(workspace, record.task.goal, record.run.workflow.id, has_test_command=bool(command))
    tests = ToolGateway(workspace, "harness", test_command=command) if command else None

    def resume(provider=None) -> RunRecord:
        remaining = deadline - monotonic()
        if remaining <= 0:
            return park_for_handoff(workspace, store, record)
        return resume_goal(
            record, workspace, provider, store, limits=config.budget.model_copy(update={"max_wall_clock_seconds": remaining}),
            tests=tests, workflow=planned,
            on_checkpoint=lambda: project(workspace, store),
            stop_requested=lambda run_id: store.control(run_id).pause_requested,
        )

    if not fallback:
        store.request_pause(record.run.id, False)
    if record.run.result is not None:
        return resume()
    if record.run.tokens_used >= config.budget.max_tokens:
        return park_for_handoff(workspace, store, record)

    override = requested or store.control(record.run.id).next_provider
    if override == "manual":
        return park_for_handoff(workspace, store, record)
    candidates = _candidate_ids(workspace, record, override, fallback)
    package = build_handoff(record, fingerprint, dirty_paths)
    for candidate in candidates:
        if monotonic() >= deadline:
            break
        previous = record.provider_attempts[-1] if record.provider_attempts else None
        session_id = previous.session_id if previous is not None and previous.provider_id == candidate else None
        try:
            provider = select_provider(workspace, candidate, package=package, session_id=session_id,
                                       record_probe=store.save_provider_probe)
        except ProviderUnavailable as exc:
            typer.echo(str(exc), err=True)
            continue
        record = resume(provider)
        if record.run.provider_error == ProviderErrorCode.budget_exhausted:
            return park_for_handoff(workspace, store, record)
        if record.task.status == TaskStatus.paused or record.run.provider_error not in RECOVERABLE_FAILURES:
            return record
    if fallback and record.task.status == TaskStatus.failed:
        _, path = manual_handoff(workspace, store, record)
        typer.echo(f"Handoff saved to {path}", err=True)
        return record
    return park_for_handoff(workspace, store, record)


def _candidate_ids(workspace: GitWorkspace, record: RunRecord, override: str | None, fallback: bool) -> list[str]:
    profiles = load_profiles(workspace)
    if override is not None and override not in profiles:
        raise AgentNexusError(f"Unknown inference provider '{override}'.")
    if not fallback and override is not None:
        return [override]
    order = [override] if override is not None else []
    if (not fallback and record.run.provider_error not in RECOVERABLE_FAILURES
            and record.run.provider_id in profiles and record.run.provider_id not in order):
        order.append(record.run.provider_id)
    attempted = {attempt.provider_id for attempt in record.provider_attempts}
    for provider in profiles:
        if provider != "fake" and provider not in order and provider not in attempted:
            order.append(provider)
    return order
