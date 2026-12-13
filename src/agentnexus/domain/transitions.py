"""Explicit task status transitions. Agents do not invent status strings."""

from __future__ import annotations

from agentnexus.domain.errors import InvalidTransition
from agentnexus.domain.models import TaskStatus

ALLOWED: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.pending: frozenset({TaskStatus.in_progress, TaskStatus.failed}),
    TaskStatus.in_progress: frozenset(
        {
            TaskStatus.handoff_required,
            TaskStatus.paused,
            TaskStatus.reviewing,
            TaskStatus.waiting_for_approval,
            TaskStatus.failed,
        }
    ),
    TaskStatus.handoff_required: frozenset(
        {TaskStatus.in_progress, TaskStatus.paused, TaskStatus.reviewing, TaskStatus.failed}
    ),
    TaskStatus.paused: frozenset({TaskStatus.in_progress, TaskStatus.handoff_required}),
    TaskStatus.reviewing: frozenset({
        TaskStatus.in_progress, TaskStatus.paused, TaskStatus.handoff_required, TaskStatus.waiting_for_approval, TaskStatus.failed,
    }),
    TaskStatus.waiting_for_approval: frozenset({TaskStatus.in_progress, TaskStatus.completed, TaskStatus.failed}),
    TaskStatus.completed: frozenset({TaskStatus.in_progress}),
    TaskStatus.failed: frozenset({TaskStatus.in_progress, TaskStatus.handoff_required}),
}


def transition(current: TaskStatus, target: TaskStatus) -> TaskStatus:
    if target not in ALLOWED[current]:
        raise InvalidTransition(current.value, target.value)
    return target
