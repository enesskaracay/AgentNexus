"""Explicit task status transitions. Agents do not invent status strings."""

from __future__ import annotations

from agentnexus.domain.errors import InvalidTransition
from agentnexus.domain.models import TaskStatus

ALLOWED: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.pending: frozenset({TaskStatus.in_progress, TaskStatus.failed}),
    TaskStatus.in_progress: frozenset(
        {
            TaskStatus.handoff_required,
            TaskStatus.reviewing,
            TaskStatus.waiting_for_approval,
            TaskStatus.failed,
        }
    ),
    TaskStatus.handoff_required: frozenset(
        {TaskStatus.in_progress, TaskStatus.reviewing, TaskStatus.failed}
    ),
    TaskStatus.reviewing: frozenset({TaskStatus.waiting_for_approval, TaskStatus.failed}),
    TaskStatus.waiting_for_approval: frozenset({TaskStatus.completed, TaskStatus.failed}),
    TaskStatus.completed: frozenset(),
    TaskStatus.failed: frozenset(),
}


def transition(current: TaskStatus, target: TaskStatus) -> TaskStatus:
    if target not in ALLOWED[current]:
        raise InvalidTransition(current.value, target.value)
    return target
