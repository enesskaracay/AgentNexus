"""Portable continuation data and the local control state of a run."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from agentnexus.domain.models import ExternalDelta, TaskStatus


class RunControl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pause_requested: bool = False
    next_provider: str | None = None


class HandoffPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    task_id: str
    run_id: str
    checkpoint_id: str
    goal: str
    status: TaskStatus
    provider_id: str
    created_at: datetime
    completed_steps: list[str]
    remaining_steps: list[str]
    base_head: str
    current_head: str
    fingerprint: str
    dirty_paths: list[str]
    external_delta: ExternalDelta | None = None
    assigned_paths: list[str]
    model_summary: str | None = None
    decisions: list[str]
    test_command: list[str]
    test_exit_code: int | None = None
    test_stdout: str = ""
    test_stderr: str = ""
    test_current: bool = False
    errors: list[str]
    next_step: str
    protected_paths: list[str]

    def continuation_prompt(self, handoff_path: str) -> str:
        return (
            f"Open the existing target Git repository and read {handoff_path}. "
            f"Continue task {self.task_id} from checkpoint {self.checkpoint_id}. "
            "Check HEAD, local edits, remaining steps, and assigned paths before acting. "
            "Preserve existing work and record actual test results in the handoff."
        )
