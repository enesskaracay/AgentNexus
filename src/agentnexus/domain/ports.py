"""Dependencies of the single-task run loop."""

from typing import Protocol

from agentnexus.domain.models import RunRecord, StepResult, WorkspaceFingerprint


class ModelProvider(Protocol):
    @property
    def id(self) -> str: ...

    def complete(self, goal: str, step: str) -> StepResult: ...


class Workspace(Protocol):
    def capture(self) -> tuple[WorkspaceFingerprint, list[str]]: ...


class RunStore(Protocol):
    def save_run(self, record: RunRecord) -> None: ...
