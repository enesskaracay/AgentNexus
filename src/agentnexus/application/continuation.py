"""Compare durable evidence and construct a portable handoff package."""

from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid4, uuid5

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.handoff import HandoffPackage
from agentnexus.domain.models import ExternalDelta, PathChange, RunRecord, TaskStatus, WorkspaceFingerprint, WorkflowTaskStatus
from agentnexus.domain.ports import RunStore
from agentnexus.domain.transitions import transition


def external_delta(record: RunRecord, now: WorkspaceFingerprint, provider_id: str) -> ExternalDelta | None:
    previous = record.checkpoint.fingerprint
    if previous.digest == now.digest and previous.head == now.head:
        return None
    changes = []
    for path in sorted(previous.files.keys() | now.files.keys()):
        before, after = previous.files.get(path), now.files.get(path)
        if before != after:
            kind = "added" if before is None else "deleted" if after is None else "modified"
            changes.append(PathChange(path=path, change=kind, before=before, after=after))
    return ExternalDelta(
        id=uuid5(NAMESPACE_URL, f"{record.checkpoint.id}/{now.digest}").hex,
        task_id=record.task.id, checkpoint_id=record.checkpoint.id, fingerprint=now.digest,
        head=now.head, changes=changes, source="working_tree", adapter_id=provider_id,
    )


def requires_tests(record: RunRecord) -> bool:
    if record.run.workflow is not None:
        return any(task.kind == "test" for task in record.run.workflow.tasks)
    return "run_tests" in (*record.task.remaining_steps, *record.task.completed_steps)


def test_is_current(record: RunRecord, fingerprint: WorkspaceFingerprint, command: tuple[str, ...] | None) -> bool:
    test = record.test_run
    if test is None or test.finished_at is None or test.exit_code != 0 or test.timed_out or test.error is not None:
        return False
    if command is not None and tuple(test.command) != command:
        return False
    return test.started_digest == test.verified_digest == fingerprint.digest


def can_reuse_result(record: RunRecord, fingerprint: WorkspaceFingerprint, command: tuple[str, ...]) -> bool:
    evidence = record.run.workspace_verification
    verification_required = evidence is not None or requires_tests(record) or (record.run.workflow is None and bool(command))
    return (
        record.task.status in (TaskStatus.waiting_for_approval, TaskStatus.completed)
        and record.checkpoint.head == fingerprint.head
        and record.checkpoint.fingerprint.digest == fingerprint.digest
        and (evidence is None or (evidence.git_verified and evidence.tests_passed))
        and (not verification_required or test_is_current(record, fingerprint, command))
    )


def prepare_remaining(record: RunRecord, fingerprint: WorkspaceFingerprint, command: tuple[str, ...]) -> None:
    changed = record.checkpoint.head != fingerprint.head or record.checkpoint.fingerprint.digest != fingerprint.digest
    stale_tests = requires_tests(record) and not test_is_current(record, fingerprint, command)
    plan = record.run.workflow
    if plan is not None:
        for task in plan.tasks:
            invalidated = (task.kind == "test" and stale_tests) or (task.kind == "review" and (changed or stale_tests))
            if task.status != WorkflowTaskStatus.completed or invalidated:
                task.status = WorkflowTaskStatus.pending
                task.summary = None
        record.task.completed_steps = [task.id for task in plan.tasks if task.status == WorkflowTaskStatus.completed]
        record.task.remaining_steps = [task.id for task in plan.tasks if task.status != WorkflowTaskStatus.completed]
    elif stale_tests and "run_tests" in record.task.completed_steps:
        record.task.completed_steps.remove("run_tests")
        record.task.remaining_steps.append("run_tests")
    elif plan is None and command and not requires_tests(record):
        record.task.remaining_steps.append("run_tests")


def set_status(record: RunRecord, status: TaskStatus, store: RunStore) -> RunRecord:
    if record.task.status == status:
        return record
    previous_id = record.checkpoint.id
    record.task.status = transition(record.task.status, status)
    record.transitions.append(status)
    record.checkpoint = record.checkpoint.model_copy(update={"id": uuid4().hex})
    store.advance_run(record, previous_id)
    return record


def approve(record: RunRecord, snapshot: WorkspaceFingerprint, command: tuple[str, ...], store: RunStore) -> RunRecord:
    if record.task.status not in (TaskStatus.waiting_for_approval, TaskStatus.completed):
        raise AgentNexusError("The task must reach waiting_for_approval before approval.")
    if not can_reuse_result(record, snapshot, command):
        raise AgentNexusError("The workspace or test evidence changed. Resume the run to revalidate it before approving.")
    if record.task.status == TaskStatus.waiting_for_approval:
        record.run.approved_at = datetime.now(UTC)
    return set_status(record, TaskStatus.completed, store)


def build_handoff(record: RunRecord, current: WorkspaceFingerprint, dirty_paths: list[str],
                  command: tuple[str, ...]) -> HandoffPackage:
    plan = record.run.workflow
    test = record.test_run
    pending = set(record.task.remaining_steps)
    assigned_paths = sorted({path for task in plan.tasks if task.id in pending for path in task.writable_paths}) if plan else []
    decisions = [f"{task.actor} · {task.id} · {task.summary}" for task in plan.tasks if task.summary] if plan else []
    prior_errors = [attempt.error for attempt in record.provider_attempts[-5:]]
    errors = list(dict.fromkeys(message for message in (record.run.error, test.error if test else None, *prior_errors) if message))
    next_step = (f"Continue with {record.task.remaining_steps[0]} after reviewing the working-tree differences."
                 if pending else "Review the current evidence and approval state before taking more action.")
    return HandoffPackage(
        id=uuid5(NAMESPACE_URL, f"{record.run.id}/{record.checkpoint.id}/{current.digest}").hex,
        run_id=record.run.id, task_id=record.task.id, checkpoint_id=record.checkpoint.id,
        goal=record.task.goal, provider_id=record.run.provider_id, status=record.task.status, created_at=datetime.now(UTC),
        completed_steps=list(record.task.completed_steps), remaining_steps=list(record.task.remaining_steps),
        base_head=record.checkpoint.head, current_head=current.head, fingerprint=current.digest, dirty_paths=dirty_paths,
        external_delta=external_delta(record, current, record.run.provider_id) or record.run.external_delta,
        assigned_paths=assigned_paths, model_summary=record.run.result.summary if record.run.result else None,
        decisions=decisions, test_command=list(test.command) if test else [], test_exit_code=test.exit_code if test else None,
        test_stdout=test.stdout[:2000] if test else "", test_stderr=test.stderr[:2000] if test else "",
        test_current=test_is_current(record, current, command), errors=errors, next_step=next_step,
        protected_paths=[".git/", ".agentnexus/", "HANDOFF.md", "TASKS.md", "PROGRESS.md", "DECISIONS.md"],
    )
