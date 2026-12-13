"""Execute a model step, verify it with a configured test, and save progress."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import Checkpoint, Run, RunLimits, RunRecord, Task, TaskStatus, TestRun
from agentnexus.domain.ports import ModelProvider, RunStore, TestTool, Workspace
from agentnexus.domain.transitions import transition
from agentnexus.harness.budget import BudgetGuard


def run_goal(
    goal: str,
    workspace: Workspace,
    provider: ModelProvider,
    store: RunStore,
    *,
    limits: RunLimits | None = None,
    tests: TestTool | None = None,
    on_checkpoint: Callable[[], None] | None = None,
) -> RunRecord:
    goal = goal.strip()
    if not goal:
        raise AgentNexusError("Provide a non-empty goal.")

    step = "analyze_goal"
    steps = [step] if tests is None else [step, "run_tests"]
    budget = BudgetGuard(limits or RunLimits())
    initial_status = transition(TaskStatus.pending, TaskStatus.in_progress)
    task = Task(id=uuid4().hex, goal=goal, status=initial_status, remaining_steps=steps)
    record = RunRecord(
        task=task,
        run=Run(id=uuid4().hex, task_id=task.id, provider_id=provider.id,
                started_at=datetime.now(UTC), finished_at=None),
        transitions=[TaskStatus.pending, initial_status],
        checkpoint=_capture(workspace, task),
    )
    store.save_run(record)
    if on_checkpoint is not None:
        on_checkpoint()

    checkpoint = record.checkpoint
    try:
        record.run.result = budget.complete(provider, goal, step)
        task.completed_steps.append(task.remaining_steps.pop(0))
        _record_usage(record.run, budget)

        if tests is not None:
            budget.remaining_seconds()
            record.test_run = TestRun(id=uuid4().hex, command=list(tests.command), started_at=datetime.now(UTC))
            _advance(record, _capture(workspace, task), store, on_checkpoint)
            checkpoint = record.checkpoint
            record.test_run = tests.run_tests(record.test_run, budget.remaining_seconds())
            checkpoint = _capture(workspace, task)
            if record.test_run.error is not None:
                raise AgentNexusError(record.test_run.error)
            if record.test_run.exit_code != 0:
                raise AgentNexusError(f"Test command failed with exit code {record.test_run.exit_code}.")
            budget.remaining_seconds()
            task.completed_steps.append(task.remaining_steps.pop(0))
    except (AgentNexusError, OSError) as exc:
        record.run.error = str(exc)
        if record.test_run is not None and record.test_run.finished_at is None:
            record.test_run.finished_at = datetime.now(UTC)
            record.test_run.error = str(exc)

    target = TaskStatus.waiting_for_approval if record.run.error is None else TaskStatus.failed
    task.status = transition(task.status, target)
    record.transitions.append(task.status)
    record.run.finished_at = datetime.now(UTC)
    _record_usage(record.run, budget)
    _advance(record, checkpoint, store, on_checkpoint)
    return record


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


def _advance(
    record: RunRecord,
    checkpoint: Checkpoint,
    store: RunStore,
    on_checkpoint: Callable[[], None] | None,
) -> None:
    previous = record.checkpoint.id
    record.checkpoint = checkpoint.model_copy(update={
        "id": uuid4().hex,
        "remaining_steps": list(record.task.remaining_steps),
    })
    store.advance_run(record, previous)
    if on_checkpoint is not None:
        on_checkpoint()


def _record_usage(run: Run, budget: BudgetGuard) -> None:
    run.attempts = budget.attempts
    run.tokens_used = budget.tokens_used
