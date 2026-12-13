"""Run a single step and commit its result and checkpoint together."""

from datetime import UTC, datetime
from uuid import uuid4

from pydantic import ValidationError

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import Checkpoint, Run, RunRecord, StepResult, Task, TaskStatus
from agentnexus.domain.ports import ModelProvider, RunStore, Workspace
from agentnexus.domain.transitions import transition


def run_goal(
    goal: str, workspace: Workspace, provider: ModelProvider, store: RunStore
) -> RunRecord:
    goal = goal.strip()
    if not goal:
        raise AgentNexusError("Provide a non-empty goal.")

    step = "analyze_goal"
    task = Task(id=uuid4().hex, goal=goal, status=TaskStatus.pending, remaining_steps=[step])
    statuses = [task.status, transition(task.status, TaskStatus.in_progress)]
    started_at = datetime.now(UTC)
    fingerprint, changed_paths = workspace.capture()

    result = None
    error = None
    try:
        proposal = StepResult.model_validate(provider.complete(goal, step))
        if proposal.step != step:
            raise AgentNexusError(f"Provider returned a result for an unexpected step: {proposal.step}")
        result = proposal
    except (AgentNexusError, ValidationError) as exc:
        error = str(exc)

    target = TaskStatus.failed
    if result is not None:
        task.completed_steps.append(step)
        task.remaining_steps.clear()
        target = TaskStatus.waiting_for_approval

    task.status = transition(statuses[-1], target)
    statuses.append(task.status)
    record = RunRecord(
        task=task,
        run=Run(
            id=uuid4().hex,
            task_id=task.id,
            provider_id=provider.id,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            result=result,
            error=error,
        ),
        transitions=statuses,
        checkpoint=Checkpoint(
            id=uuid4().hex,
            task_id=task.id,
            head=fingerprint.head,
            fingerprint=fingerprint,
            remaining_steps=task.remaining_steps,
            changed_paths=changed_paths,
        ),
    )
    store.save_run(record)
    return record
