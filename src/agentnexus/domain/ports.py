"""Dependencies of the single-task run loop."""

from typing import Protocol, runtime_checkable

from agentnexus.domain.models import ModelReply, ModelRequest, RunRecord, StepResult, TestRun, WorkspaceFingerprint


class ModelProvider(Protocol):
    @property
    def id(self) -> str: ...

    def complete(self, goal: str, step: str) -> StepResult | ModelReply: ...


@runtime_checkable
class BudgetedModelProvider(ModelProvider, Protocol):
    def complete_with_limits(self, request: ModelRequest) -> ModelReply: ...


class Workspace(Protocol):
    def capture(self) -> tuple[WorkspaceFingerprint, list[str]]: ...


class RunStore(Protocol):
    def save_run(self, record: RunRecord) -> None: ...

    def advance_run(self, record: RunRecord, previous_checkpoint_id: str) -> None: ...


class TestTool(Protocol):
    @property
    def command(self) -> tuple[str, ...]: ...

    def run_tests(self, attempt: TestRun, timeout_seconds: float) -> TestRun: ...
