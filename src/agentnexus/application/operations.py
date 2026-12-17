"""Run workspace operations shared by the CLI and local web interface."""

from collections.abc import Callable
import logging
from pathlib import Path
from time import monotonic

from agentnexus.application.continuation import approve, build_handoff, can_reuse_result, external_delta, set_status, test_is_current
from agentnexus.application.run import resume_goal, run_goal
from agentnexus.domain.errors import AgentNexusError, ProviderFailure, ProviderUnavailable
from agentnexus.domain.handoff import HandoffPackage
from agentnexus.domain.models import ProviderErrorCode, RunRecord, StepResult, TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.memory.markdown import write_handoff
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.config import CompatibleProfile, CopilotProfile, CursorProfile, load_profiles, select_provider
from agentnexus.workspace.config import WorkspaceConfig, load_config
from agentnexus.workspace.git import GitWorkspace
from agentnexus.workspace.lease import WorkspaceBusy, workspace_lease


logger = logging.getLogger(__name__)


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


class RunNotFound(AgentNexusError):
    """The selected workspace has no matching run."""


class WorkspaceService:
    def __init__(self, workspace: GitWorkspace, *, notify: Callable[[str], None] = logger.warning) -> None:
        self.workspace = workspace
        self.store = SqliteRunStore.for_workspace(workspace)
        self.store.require_database()
        self.store.initialize()
        self.notify = notify

    def run(self, goal: str, workflow: str | None, provider: str, *, run_id: str | None = None) -> RunRecord:
        target, store = self.workspace, self.store
        with workspace_lease(target):
            config = load_config(target)
            command = tuple(config.tests.command)
            planned = load_workflow(target, goal, workflow, has_test_command=bool(command))
            if provider == "manual":
                model_provider = UnavailableProvider(provider, "Manual continuation requested.")
            else:
                try:
                    model_provider = select_provider(target, provider, record_probe=store.save_provider_probe)
                except ProviderUnavailable as exc:
                    model_provider = UnavailableProvider(provider, str(exc))
            tests = ToolGateway(target, "harness", test_command=command) if command else None
            deadline = monotonic() + config.budget.max_wall_clock_seconds
            record = run_goal(
                goal, target, model_provider, store, limits=config.budget, tests=tests,
                workflow=planned, on_checkpoint=lambda: project(target, store, self.notify),
                stop_requested=lambda identifier: store.control(identifier).pause_requested, run_id=run_id,
            )
            if provider == "manual":
                return park_for_handoff(target, store, record, self.notify)
            if record.task.status == TaskStatus.paused:
                self._publish_paused(record)
            elif record.run.provider_error in RECOVERABLE_FAILURES:
                if isinstance(load_profiles(target).get(provider), (CursorProfile, CopilotProfile)):
                    return park_for_handoff(target, store, record, self.notify)
                if isinstance(model_provider, UnavailableProvider) and record.task.status == TaskStatus.failed:
                    record = set_status(record, TaskStatus.handoff_required, store)
                return continue_run(target, store, config, record, fallback=True, deadline=deadline, notify=self.notify)
            return record

    def resume(self, run_id: str | None, provider: str | None = None) -> RunRecord:
        target, store = self.workspace, self.store
        with workspace_lease(target):
            record = self.status(run_id)
            try:
                continued = continue_run(target, store, load_config(target), record, requested=provider, notify=self.notify)
            except AgentNexusError:
                self._publish_paused(self.status(record.run.id))
                raise
            if continued.task.status == TaskStatus.paused:
                self._publish_paused(continued)
            return continued

    def pause(self, run_id: str | None) -> RunRecord | dict:
        record = self.status(run_id)
        _require_unfinished(record)
        try:
            with workspace_lease(self.workspace):
                record = self.status(record.run.id)
                _require_unfinished(record)
                record = set_status(record, TaskStatus.paused, self.store)
                self._publish_paused(record)
                return record
        except WorkspaceBusy:
            self.store.request_pause(record.run.id)
            return {"run_id": record.run.id, "pause_requested": True}

    def handoff(self, run_id: str | None) -> dict:
        with workspace_lease(self.workspace):
            package, path = manual_handoff(self.workspace, self.store, self.status(run_id))
            return {"path": str(path), "prompt": package.continuation_prompt(path.relative_to(self.workspace.root).as_posix()),
                    "package": package.model_dump(mode="json")}

    def status(self, run_id: str | None) -> RunRecord:
        return require_run(self.store, run_id)

    def history(self, limit: int) -> list[dict]:
        return self.store.history(limit)

    def review(self, run_id: str | None) -> dict:
        target = self.workspace
        with workspace_lease(target):
            record = self.status(run_id)
            current, dirty = target.capture()
            command = tuple(load_config(target).tests.command)
            delta = external_delta(record, current, record.run.provider_id)
            return {"run_id": record.run.id, "checkpoint_id": record.checkpoint.id, "status": record.task.status,
                    "head": current.head, "dirty_paths": dirty,
                    "diff_summary": target.diff_summary(), "untracked": [p for p in dirty if current.path_status.get(p) == "??"],
                    "fingerprint": current.digest, "test_current": test_is_current(record, current, command),
                    "delta": delta.model_dump(mode="json") if delta else None,
                    "approval_current": can_reuse_result(record, current, command),
                    "test_run": record.test_run.model_dump(mode="json") if record.test_run else None}

    def approve(self, run_id: str | None, *, expected_checkpoint: str | None = None) -> RunRecord:
        target, store = self.workspace, self.store
        with workspace_lease(target):
            record = self.status(run_id)
            if expected_checkpoint is not None and record.checkpoint.id != expected_checkpoint:
                raise AgentNexusError("The checkpoint changed. Review the current evidence before approving.")
            record = approve(record, target.capture()[0], tuple(load_config(target).tests.command), store)
            project(target, store, self.notify)
            return record

    def _publish_paused(self, record: RunRecord) -> None:
        _, path = manual_handoff(self.workspace, self.store, record)
        self.notify(f"Handoff saved to {path}")


def _require_unfinished(record: RunRecord) -> None:
    if record.task.status not in (TaskStatus.in_progress, TaskStatus.reviewing, TaskStatus.handoff_required, TaskStatus.paused):
        raise AgentNexusError("Only an unfinished run can be paused.")


def provider_summaries(workspace: GitWorkspace) -> list[dict]:
    return [{"id": profile.id, "kind": profile.kind,
             "model": profile.model if isinstance(profile, CompatibleProfile) else None}
            for profile in load_profiles(workspace).values()]


def require_run(store: SqliteRunStore, run_id: str | None) -> RunRecord:
    record = store.load_run(run_id)
    if record is None:
        raise RunNotFound(f"Unknown run '{run_id}'." if run_id else "This workspace has no recorded runs.")
    return record


def project(workspace: GitWorkspace, store: SqliteRunStore, notify: Callable[[str], None]) -> None:
    try:
        with store.latest_for_projection() as latest:
            if latest is not None:
                write_handoff(workspace, latest)
    except (AgentNexusError, OSError) as exc:
        notify(f"Checkpoint saved. Could not publish handoff: {exc}")


def manual_handoff(workspace: GitWorkspace, store: SqliteRunStore, record: RunRecord) -> tuple[HandoffPackage, Path]:
    fingerprint, dirty_paths = workspace.capture()
    package = store.save_handoff(build_handoff(record, fingerprint, dirty_paths, tuple(load_config(workspace).tests.command)))
    path = write_handoff(workspace, record, package)
    return package, path


def park_for_handoff(workspace: GitWorkspace, store: SqliteRunStore, record: RunRecord, notify: Callable[[str], None]) -> RunRecord:
    if record.task.status in (TaskStatus.in_progress, TaskStatus.reviewing, TaskStatus.paused, TaskStatus.failed):
        record = set_status(record, TaskStatus.handoff_required, store)
    _, path = manual_handoff(workspace, store, record)
    notify(f"Handoff saved to {path}")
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
    notify: Callable[[str], None] = logger.warning,
) -> RunRecord:
    if deadline is None:
        deadline = monotonic() + config.budget.max_wall_clock_seconds
    command = tuple(config.tests.command)
    fingerprint, dirty_paths = workspace.capture()
    if requested == "manual":
        return park_for_handoff(workspace, store, record, notify)
    if can_reuse_result(record, fingerprint, command):
        return record

    planned = None
    if record.run.workflow is not None:
        planned = load_workflow(workspace, record.task.goal, record.run.workflow.id, has_test_command=bool(command))
    tests = ToolGateway(workspace, "harness", test_command=command) if command else None

    def resume(provider=None) -> RunRecord:
        remaining = deadline - monotonic()
        if remaining <= 0:
            return park_for_handoff(workspace, store, record, notify)
        return resume_goal(
            record, workspace, provider, store, limits=config.budget.model_copy(update={"max_wall_clock_seconds": remaining}),
            tests=tests, workflow=planned,
            on_checkpoint=lambda: project(workspace, store, notify),
            stop_requested=lambda run_id: store.control(run_id).pause_requested,
        )

    if not fallback:
        store.request_pause(record.run.id, False)
    if record.run.result is not None:
        return resume()
    if record.run.tokens_used >= config.budget.max_tokens:
        return park_for_handoff(workspace, store, record, notify)

    override = requested or store.control(record.run.id).next_provider
    if override == "manual":
        return park_for_handoff(workspace, store, record, notify)
    candidates = _candidate_ids(workspace, record, override, fallback)
    package = build_handoff(record, fingerprint, dirty_paths, command)
    for candidate in candidates:
        if monotonic() >= deadline:
            break
        previous = record.provider_attempts[-1] if record.provider_attempts else None
        session_id = previous.session_id if previous is not None and previous.provider_id == candidate else None
        try:
            provider = select_provider(workspace, candidate, package=package, session_id=session_id,
                                       record_probe=store.save_provider_probe)
        except ProviderUnavailable as exc:
            notify(str(exc))
            continue
        record = resume(provider)
        if record.run.provider_error == ProviderErrorCode.budget_exhausted:
            return park_for_handoff(workspace, store, record, notify)
        if record.task.status == TaskStatus.paused or record.run.provider_error not in RECOVERABLE_FAILURES:
            return record
    if fallback and record.task.status == TaskStatus.failed:
        _, path = manual_handoff(workspace, store, record)
        notify(f"Handoff saved to {path}")
        return record
    return park_for_handoff(workspace, store, record, notify)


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
