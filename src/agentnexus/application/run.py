"""Execute a goal or a planned workflow and checkpoint its progress."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
import os
from pathlib import Path
from uuid import uuid4

from agentnexus.application.continuation import can_reuse_result, external_delta, prepare_remaining, requires_tests, test_is_current
from agentnexus.domain.errors import AgentNexusError, ProviderFailure
from agentnexus.domain.models import (
    Checkpoint, ProviderErrorCode, Run, RunLimits, RunRecord, StepResult, Task, TaskStatus, TestRun, WorkflowPlan,
    WorkflowTaskStatus, WorkspaceFingerprint, WorkspaceVerification,
)
from agentnexus.domain.ports import BudgetedModelProvider, ModelProvider, RunStore, TestTool, Workspace
from agentnexus.domain.transitions import transition
from agentnexus.harness.budget import BudgetGuard
from agentnexus.orchestration.workflow import AgentStage, PlannedWorkflow


def run_goal(
    goal: str,
    workspace: Workspace,
    provider: ModelProvider,
    store: RunStore,
    *,
    limits: RunLimits | None = None,
    tests: TestTool | None = None,
    workflow: PlannedWorkflow | None = None,
    on_checkpoint: Callable[[], None] | None = None,
    stop_requested: Callable[[str], bool] | None = None,
    run_id: str | None = None,
) -> RunRecord:
    goal = goal.strip()
    if not goal:
        raise AgentNexusError("Provide a non-empty goal.")

    plan = workflow.plan.model_copy(deep=True) if workflow is not None else None
    if plan is None:
        steps = ["analyze_goal"] if tests is None else ["analyze_goal", "run_tests"]
    else:
        steps = [item.id for item in plan.tasks]
    budget = BudgetGuard(limits or RunLimits())
    initial_status = transition(TaskStatus.pending, TaskStatus.in_progress)
    task = Task(id=uuid4().hex, goal=goal, status=initial_status, remaining_steps=steps)
    record = RunRecord(
        task=task,
        run=Run(
            id=run_id or uuid4().hex, task_id=task.id, provider_id=provider.id,
            started_at=datetime.now(UTC), finished_at=None, workflow=plan,
        ),
        transitions=[TaskStatus.pending, initial_status],
        checkpoint=_capture(workspace, task),
    )
    if getattr(provider, "verify_workspace", False):
        record.run.workspace_verification = _verification(record, record.checkpoint.fingerprint)
    active = _ActiveRun(record, workspace, store, budget, on_checkpoint, stop_requested)
    active.start()
    return _drive(active, provider, workflow, tests)


def resume_goal(
    record: RunRecord,
    workspace: Workspace,
    provider: ModelProvider | None,
    store: RunStore,
    *,
    limits: RunLimits,
    tests: TestTool | None,
    workflow: PlannedWorkflow | None,
    on_checkpoint: Callable[[], None] | None = None,
    stop_requested: Callable[[str], bool] | None = None,
) -> RunRecord:
    command = tests.command if tests is not None else ()
    fingerprint, dirty_paths = workspace.capture()
    if can_reuse_result(record, fingerprint, command):
        return record
    if (requires_tests(record) or record.run.workspace_verification is not None) and tests is None:
        raise AgentNexusError("Restore the configured test command before continuing this run.")
    _verify_plan(record.run.workflow, workflow)
    if provider is None and record.run.result is None:
        raise AgentNexusError("Continuing the unfinished model step needs a provider.")

    record = record.model_copy(deep=True)
    prepare_remaining(record, fingerprint, command)
    adapter_id = provider.id if provider is not None else record.run.provider_id
    delta = external_delta(record, fingerprint, adapter_id)
    if delta is not None:
        record.run.external_delta = delta
    if provider is not None and record.run.result is None:
        if not getattr(provider, "verify_workspace", False):
            record.run.workspace_verification = None
        elif record.run.workspace_verification is None or provider.id != record.run.provider_id:
            record.run.workspace_verification = _verification(record, fingerprint)
        record.run.provider_id = provider.id
    record.run.finished_at = None
    record.run.error = None
    record.run.provider_error = None
    record.run.approved_at = None
    budget = BudgetGuard(limits, record.provider_attempts, record.run.tokens_used)
    active = _ActiveRun(record, workspace, store, budget, on_checkpoint, stop_requested)
    if record.task.status != TaskStatus.in_progress:
        active.change_status(TaskStatus.in_progress)
    active.checkpoint(Checkpoint(
        id=uuid4().hex, task_id=record.task.id, head=fingerprint.head, fingerprint=fingerprint,
        remaining_steps=list(record.task.remaining_steps), changed_paths=dirty_paths,
    ), check_pause=False)
    return _drive(active, provider, workflow, tests)


def _verify_plan(saved: WorkflowPlan | None, workflow: PlannedWorkflow | None) -> None:
    if saved is None:
        if workflow is not None:
            raise AgentNexusError("The run was started without a workflow plan.")
        return
    if workflow is None or saved.id != workflow.plan.id or saved.orchestrator != workflow.plan.orchestrator:
        raise AgentNexusError("The saved workflow plan is unavailable. Use the handoff to continue manually.")
    current = workflow.plan
    if saved.recipe_digest is not None and saved.recipe_digest != current.recipe_digest:
        raise AgentNexusError("The workflow recipe changed. Restore it or use the handoff to continue manually.")
    exclude = {"status", "summary"}
    if [task.model_dump(exclude=exclude) for task in saved.tasks] != [task.model_dump(exclude=exclude) for task in current.tasks]:
        raise AgentNexusError("The workflow task assignments changed. Use the handoff to continue manually.")


class _PauseRequested(Exception):
    """Cooperative stop after a durable checkpoint."""


def _drive(
    active: "_ActiveRun",
    provider: ModelProvider | None,
    workflow: PlannedWorkflow | None,
    tests: TestTool | None,
) -> RunRecord:
    record = active.record
    verify_workspace = record.run.workspace_verification is not None
    paused = False
    try:
        active.check_pause()
        if verify_workspace and tests is None:
            raise AgentNexusError("This provider requires a configured test command before approval.")
        if record.run.result is None:
            if provider is None:
                raise AgentNexusError("Continuing the unfinished model step needs a provider.")
            model_step = "plan_workflow" if workflow is not None else "analyze_goal"
            on_attempt = active.provider_checkpoint if isinstance(provider, BudgetedModelProvider) else None
            record.run.result = active.budget.complete(provider, record.task.goal, model_step, on_attempt=on_attempt)
        if workflow is not None:
            _execute_workflow(active, workflow, tests)
        else:
            if "analyze_goal" in record.task.remaining_steps:
                active.complete_step()
            if "run_tests" in record.task.remaining_steps:
                active.verify(tests)
                active.complete_step()
        if verify_workspace and tests is not None and not requires_tests(record):
            if not test_is_current(record, active.workspace.capture()[0], tests.command):
                active.verify(tests)
        active.check_pause()
    except _PauseRequested:
        paused = True
    except ProviderFailure as exc:
        record.run.provider_error = exc.code
        active.record_error(str(exc))
    except (AgentNexusError, OSError) as exc:
        active.record_error(str(exc))

    active.finish(paused=paused)
    return record


def _execute_workflow(active: "_ActiveRun", workflow: PlannedWorkflow, tests: TestTool | None) -> None:
    plan = active.record.run.workflow
    assert plan is not None
    for task, stage in zip(plan.tasks, workflow.stages, strict=True):
        if task.status == WorkflowTaskStatus.completed:
            continue
        task.status = WorkflowTaskStatus.in_progress
        try:
            active.budget.remaining_seconds()
            if isinstance(stage, AgentStage):
                if task.kind == "review" and active.record.task.status != TaskStatus.reviewing:
                    active.change_status(TaskStatus.reviewing)
                active.checkpoint()
                task.summary = stage.execute()
            else:
                active.verify(tests)
                task.summary = "Configured test command passed with exit code 0."
            active.budget.remaining_seconds()
        except (AgentNexusError, OSError) as exc:
            task.status = WorkflowTaskStatus.failed
            task.summary = str(exc)
            raise
        task.status = WorkflowTaskStatus.completed
        active.complete_step()
        active.checkpoint()


@dataclass
class _ActiveRun:
    record: RunRecord
    workspace: Workspace
    store: RunStore
    budget: BudgetGuard
    on_checkpoint: Callable[[], None] | None
    stop_requested: Callable[[str], bool] | None

    def start(self) -> None:
        self.store.save_run(self.record)
        if self.on_checkpoint is not None:
            self.on_checkpoint()

    def change_status(self, status: TaskStatus) -> None:
        self.record.task.status = transition(self.record.task.status, status)
        self.record.transitions.append(status)

    def complete_step(self) -> None:
        task = self.record.task
        task.completed_steps.append(task.remaining_steps.pop(0))

    def check_pause(self) -> None:
        if self.record.task.status in (TaskStatus.in_progress, TaskStatus.reviewing):
            if self.stop_requested is not None and self.stop_requested(self.record.run.id):
                raise _PauseRequested

    def verify(self, tests: TestTool | None) -> None:
        if tests is None:
            raise AgentNexusError("This workflow needs a configured test command.")
        self.budget.remaining_seconds()
        verification = self.record.run.workspace_verification
        before = _capture(self.workspace, self.record.task)
        attempt = TestRun(id=uuid4().hex, command=list(tests.command), started_at=datetime.now(UTC),
                          started_digest=before.fingerprint.digest, private_output=verification is not None)
        self.record.test_run = attempt
        self.checkpoint(before)

        result = tests.run_tests(attempt, self.budget.remaining_seconds())
        self.record.test_run = result
        observed = self.workspace.capture()[0]
        if observed.digest != before.fingerprint.digest:
            result.error = "Workspace changed during tests. Resume to verify the current changes."
            if verification is not None:
                raise ProviderFailure(ProviderErrorCode.permission_denied, result.error)
            raise AgentNexusError(result.error)
        if result.error is not None:
            raise AgentNexusError(result.error)
        if result.exit_code != 0:
            raise AgentNexusError(f"Test command failed with exit code {result.exit_code}.")
        self.budget.remaining_seconds()
        result.verified_digest = observed.digest

    def record_error(self, message: str) -> None:
        run = self.record.run
        run.error = f"{run.error}\n{message}" if run.error else message
        test = self.record.test_run
        if test is not None and test.finished_at is None:
            test.finished_at = datetime.now(UTC)
            test.error = message

    def finish(self, *, paused: bool = False) -> None:
        try:
            capture = _capture(self.workspace, self.record.task)
            self.verify_workspace(capture.fingerprint, paused=paused)
        except (AgentNexusError, OSError) as exc:
            self.record_error(f"Could not capture the final workspace: {exc}")
            capture = self.record.checkpoint.model_copy(update={
                "id": uuid4().hex, "remaining_steps": list(self.record.task.remaining_steps),
            })
            evidence = self.record.run.workspace_verification
            if evidence is not None:
                evidence.git_verified = evidence.tests_passed = False
        if paused:
            status = TaskStatus.paused
        elif self.record.run.provider_error in (ProviderErrorCode.quota_exhausted, ProviderErrorCode.rate_limited):
            status = TaskStatus.handoff_required
        elif self.record.run.error is None:
            status = TaskStatus.waiting_for_approval
        else:
            status = TaskStatus.failed
        self.change_status(status)
        self.record.run.finished_at = None if paused else datetime.now(UTC)
        self.checkpoint(capture)

    def verify_workspace(self, current: WorkspaceFingerprint, *, paused: bool) -> None:
        evidence = self.record.run.workspace_verification
        if evidence is None:
            return
        baseline = evidence.baseline
        paths = baseline.files.keys() | current.files.keys() | baseline.path_status.keys() | current.path_status.keys()
        changed = [path for path in sorted(paths) if (
            baseline.files.get(path), baseline.path_status.get(path),
        ) != (current.files.get(path), current.path_status.get(path))]
        evidence.changed_paths = changed
        allowed = {os.path.normcase(str(Path(path))) for path in evidence.allowed_paths}
        outside = any(os.path.normcase(str(Path(path))) not in allowed for path in changed)
        evidence.git_verified = not outside and baseline.head == current.head and baseline.index_digest == current.index_digest
        test = self.record.test_run
        evidence.tests_passed = bool(test and test.finished_at and test.exit_code == 0
                                     and not test.timed_out and test.error is None and test.verified_digest == current.digest)
        if not evidence.git_verified:
            self.record.run.provider_error = ProviderErrorCode.permission_denied
            self.record_error("Git changes exceeded the task's assigned paths or changed HEAD or the index.")
        elif not paused and self.record.run.error is None and not evidence.tests_passed:
            self.record_error("This provider needs passing tests for the final Git workspace before approval.")

    def checkpoint(self, capture: Checkpoint | None = None, *, check_pause: bool = True) -> None:
        previous = self.record.checkpoint.id
        next_checkpoint = capture or _capture(self.workspace, self.record.task)
        self.record.run.attempts = self.budget.attempts
        self.record.run.tokens_used = self.budget.tokens_used
        self.record.provider_attempts = list(self.budget.provider_attempts)
        self.store.advance_run(self.record.model_copy(update={"checkpoint": next_checkpoint}), previous)
        self.record.checkpoint = next_checkpoint
        if self.on_checkpoint is not None:
            self.on_checkpoint()
        if check_pause:
            self.check_pause()

    def provider_checkpoint(self, result: StepResult | None) -> None:
        if result is not None:
            self.record.run.result = result
        # The model only receives the goal and step. The last Git snapshot still applies.
        self.checkpoint(self.record.checkpoint.model_copy(update={
            "id": uuid4().hex, "remaining_steps": list(self.record.task.remaining_steps),
        }))


def _capture(workspace: Workspace, task: Task) -> Checkpoint:
    fingerprint, changed_paths = workspace.capture()
    return Checkpoint(
        id=uuid4().hex,
        task_id=task.id,
        head=fingerprint.head,
        fingerprint=fingerprint,
        remaining_steps=list(task.remaining_steps),
        changed_paths=changed_paths,
    )


def _verification(record: RunRecord, baseline: WorkspaceFingerprint) -> WorkspaceVerification:
    plan = record.run.workflow
    pending = set(record.task.remaining_steps)
    paths = sorted({path for step in plan.tasks if step.id in pending for path in step.writable_paths}) if plan else []
    return WorkspaceVerification(baseline=baseline, allowed_paths=paths)
