"""Execute a goal or a planned workflow and checkpoint its progress."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from agentnexus.domain.errors import AgentNexusError, ProviderFailure
from agentnexus.domain.models import (
    Checkpoint, ProviderErrorCode, Run, RunLimits, RunRecord, StepResult, Task, TaskStatus, TestRun, WorkflowTaskStatus,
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
) -> RunRecord:
    goal = goal.strip()
    if not goal:
        raise AgentNexusError("Provide a non-empty goal.")

    plan = workflow.plan.model_copy(deep=True) if workflow is not None else None
    if plan is None:
        model_step = "analyze_goal"
        steps = [model_step] if tests is None else [model_step, "run_tests"]
    else:
        model_step = "plan_workflow"
        steps = [item.id for item in plan.tasks]
    budget = BudgetGuard(limits or RunLimits())
    initial_status = transition(TaskStatus.pending, TaskStatus.in_progress)
    task = Task(id=uuid4().hex, goal=goal, status=initial_status, remaining_steps=steps)
    record = RunRecord(
        task=task,
        run=Run(
            id=uuid4().hex, task_id=task.id, provider_id=provider.id,
            started_at=datetime.now(UTC), finished_at=None, workflow=plan,
        ),
        transitions=[TaskStatus.pending, initial_status],
        checkpoint=_capture(workspace, task),
    )
    active = _ActiveRun(record, workspace, store, budget, on_checkpoint)
    active.start()

    try:
        on_attempt = active.provider_checkpoint if isinstance(provider, BudgetedModelProvider) else None
        record.run.result = budget.complete(provider, goal, model_step, on_attempt=on_attempt)
        if workflow is not None and plan is not None:
            _execute_workflow(active, workflow, tests)
        else:
            active.complete_step()
            if tests is not None:
                active.verify(tests)
                active.complete_step()
    except ProviderFailure as exc:
        record.run.provider_error = exc.code
        active.record_error(str(exc))
    except (AgentNexusError, OSError) as exc:
        active.record_error(str(exc))

    active.finish()
    return record


def _execute_workflow(active: "_ActiveRun", workflow: PlannedWorkflow, tests: TestTool | None) -> None:
    plan = active.record.run.workflow
    assert plan is not None
    for task, stage in zip(plan.tasks, workflow.stages, strict=True):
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

    def verify(self, tests: TestTool | None) -> None:
        if tests is None:
            raise AgentNexusError("This workflow needs a configured test command.")
        self.budget.remaining_seconds()
        attempt = TestRun(id=uuid4().hex, command=list(tests.command), started_at=datetime.now(UTC))
        self.record.test_run = attempt
        self.checkpoint()

        result = tests.run_tests(attempt, self.budget.remaining_seconds())
        self.record.test_run = result
        if result.error is not None:
            raise AgentNexusError(result.error)
        if result.exit_code != 0:
            raise AgentNexusError(f"Test command failed with exit code {result.exit_code}.")
        self.budget.remaining_seconds()

    def record_error(self, message: str) -> None:
        run = self.record.run
        run.error = f"{run.error}\n{message}" if run.error else message
        test = self.record.test_run
        if test is not None and test.finished_at is None:
            test.finished_at = datetime.now(UTC)
            test.error = message

    def finish(self) -> None:
        try:
            capture = _capture(self.workspace, self.record.task)
        except (AgentNexusError, OSError) as exc:
            self.record_error(f"Could not capture the final workspace: {exc}")
            capture = self.record.checkpoint.model_copy(update={
                "id": uuid4().hex, "remaining_steps": list(self.record.task.remaining_steps),
            })
        if self.record.run.provider_error in (ProviderErrorCode.quota_exhausted, ProviderErrorCode.rate_limited):
            status = TaskStatus.handoff_required
        elif self.record.run.error is None:
            status = TaskStatus.waiting_for_approval
        else:
            status = TaskStatus.failed
        self.change_status(status)
        self.record.run.finished_at = datetime.now(UTC)
        self.checkpoint(capture)

    def checkpoint(self, capture: Checkpoint | None = None) -> None:
        previous = self.record.checkpoint.id
        next_checkpoint = capture or _capture(self.workspace, self.record.task)
        self.record.run.attempts = self.budget.attempts
        self.record.run.tokens_used = self.budget.tokens_used
        self.record.provider_attempts = list(self.budget.provider_attempts)
        self.store.advance_run(self.record.model_copy(update={"checkpoint": next_checkpoint}), previous)
        self.record.checkpoint = next_checkpoint
        if self.on_checkpoint is not None:
            self.on_checkpoint()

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
