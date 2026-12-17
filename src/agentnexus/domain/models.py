"""Shared contracts. These types do not import a provider SDK or a coding CLI."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*$")]
TokenCount = Annotated[int, Field(ge=0, le=2**63 - 1, strict=True)]


class TaskStatus(StrEnum):
    pending = "pending"
    in_progress = "in_progress"
    paused = "paused"
    handoff_required = "handoff_required"
    reviewing = "reviewing"
    waiting_for_approval = "waiting_for_approval"
    completed = "completed"
    failed = "failed"


class Permission(StrEnum):
    read = "read"
    report = "report"
    write = "write"
    execute_tests = "execute_tests"


REVIEWER_PERMISSIONS = frozenset({Permission.read, Permission.report})


class ToolCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_name: Identifier
    agent_role: Identifier
    duration_ms: int = Field(ge=0, strict=True)
    status: Literal["succeeded", "denied", "failed"]


class AdapterCapabilities(BaseModel):
    """What the harness may rely on. Unset means unsupported, not guessed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    adapter_id: str
    programmatic_start: bool
    enforces_read_only: bool
    supports_resume: bool = False


class ClaudeProbe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    provider_id: str
    checked_at: datetime
    documentation_checked_on: date
    cli_version: str | None = None
    status: Literal["missing_cli", "not_authenticated", "unsupported_feature", "probe_failed", "ready"]
    authentication: Literal["authenticated", "not_authenticated", "unknown"] = "unknown"
    missing_flags: tuple[str, ...] = ()
    structured_output: bool = False
    tool_restrictions: bool = False
    supports_resume: bool = False
    quota_query: Literal["unsupported"] = "unsupported"
    quota_events: Literal["documented_unverified"] = "documented_unverified"


class AntigravityProbe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    provider_id: str
    checked_at: datetime
    documentation_checked_on: date
    cli_version: str | None = None
    status: Literal["missing_cli", "not_authenticated", "unsupported_feature", "probe_failed", "ready"]
    authentication: Literal["authenticated", "not_authenticated", "unknown"] = "unknown"
    missing_flags: tuple[str, ...] = ()
    structured_output: bool = False
    tool_restrictions: bool = False
    supports_resume: bool = False
    quota_query: Literal["not_checked", "unsupported", "advertised", "available", "query_failed"] = "not_checked"


class CursorProbe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    provider_id: str
    checked_at: datetime
    documentation_checked_on: date
    cli_version: str | None = None
    status: Literal["missing_cli", "not_authenticated", "unsupported_feature", "probe_failed", "ready"]
    authentication: Literal["authenticated", "not_authenticated", "unknown"] = "unknown"
    api_key_configured: bool = False
    missing_features: tuple[str, ...] = ()


class CopilotProbe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    provider_id: str
    checked_at: datetime
    documentation_checked_on: date
    cli_version: str | None = None
    status: Literal["missing_cli", "not_authenticated", "unsupported_feature", "probe_failed", "ready"]
    authentication: Literal["authenticated", "not_authenticated", "unknown"] = "unknown"
    missing_features: tuple[str, ...] = ()
    native_resume_advertised: bool = False
    quota_query: Literal["not_checked", "unsupported", "available", "query_failed"] = "not_checked"


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    goal: str
    status: TaskStatus
    remaining_steps: list[str]
    completed_steps: list[str] = Field(default_factory=list)


class ExecutionContext(BaseModel):
    """What the next adapter receives instead of another tool's chat transcript."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    goal: str
    base_head: str
    completed_steps: list[str]
    remaining_steps: list[str]
    changed_paths: list[str]


class AttemptResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter_id: str
    base_head: str
    result_head: str
    changed_paths: list[str]
    completed_steps: list[str]
    remaining_steps: list[str]
    quota_exhausted: bool = False


class FileDigest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    sha256: str


class WorkspaceFingerprint(BaseModel):
    """Identity of a worktree at a checkpoint. Resume diffs against this."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    head: str
    files: dict[str, str]
    digest: str
    index_digest: str | None = None
    path_status: dict[str, str] = Field(default_factory=dict)


class WorkspaceVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline: WorkspaceFingerprint
    allowed_paths: list[str]
    changed_paths: list[str] = Field(default_factory=list)
    git_verified: bool = False
    tests_passed: bool = False


class PathChange(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    change: str
    before: str | None
    after: str | None


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    task_id: str
    head: str
    fingerprint: WorkspaceFingerprint
    remaining_steps: list[str]
    changed_paths: list[str]


class ExternalDelta(BaseModel):
    """Work done outside AgentNexus, recorded without rewriting those files."""

    model_config = ConfigDict(extra="forbid")

    id: str
    task_id: str
    checkpoint_id: str
    fingerprint: str
    head: str
    changes: list[PathChange]
    source: str
    adapter_id: str


class StepResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: str = Field(min_length=1)
    summary: str = Field(min_length=1)


class ModelReply(BaseModel):
    """Adapter-reported usage and a proposal that still needs validation."""

    model_config = ConfigDict(extra="forbid")

    output: object
    tokens_used: TokenCount | None
    input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    cached_input_tokens: TokenCount | None = None
    cache_write_input_tokens: TokenCount | None = None
    request_id: str | None = None
    model: str | None = None
    session_id: str | None = None


class ModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    goal: str
    step: str
    timeout_seconds: float = Field(gt=0, allow_inf_nan=False)
    remaining_tokens: int = Field(ge=1, strict=True)
    correction: bool = False


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total_tokens: TokenCount | None = None
    input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    cached_input_tokens: TokenCount | None = None
    cache_write_input_tokens: TokenCount | None = None

    @property
    def known_tokens(self) -> int:
        return max(self.total_tokens or 0, (self.input_tokens or 0) + (self.output_tokens or 0))


class ProviderErrorCode(StrEnum):
    authentication = "authentication"
    rate_limited = "rate_limited"
    quota_exhausted = "quota_exhausted"
    invalid_output = "invalid_output"
    rejected_request = "rejected_request"
    unavailable = "unavailable"
    timeout = "timeout"
    transport = "transport"
    refused = "refused"
    budget_exhausted = "budget_exhausted"
    permission_denied = "permission_denied"


class ProviderAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1)
    provider_id: str
    step: str
    started_at: datetime
    finished_at: datetime | None = None
    status: Literal["in_progress", "succeeded", "failed"] = "in_progress"
    model: str | None = None
    request_id: str | None = None
    session_id: str | None = None
    http_status: int | None = None
    retry_after_seconds: float | None = None
    error_code: ProviderErrorCode | None = None
    error: str | None = None
    usage: TokenUsage | None = None


class RunLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_attempts: int = Field(default=2, ge=1, strict=True)
    max_tokens: int = Field(default=8000, ge=1, strict=True)
    max_wall_clock_seconds: float = Field(default=120, gt=0, allow_inf_nan=False, strict=True)


class TestRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    command: list[str] = Field(min_length=1)
    started_at: datetime
    finished_at: datetime | None = None
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    error: str | None = None
    started_digest: str | None = None
    verified_digest: str | None = None
    private_output: bool = False


class WorkflowTaskStatus(StrEnum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"


class WorkflowTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Identifier
    actor: Identifier
    kind: Literal["edit", "test", "review"]
    depends_on: list[Identifier] = Field(default_factory=list)
    writable_paths: list[str] = Field(default_factory=list)
    skill: Identifier | None = None
    status: WorkflowTaskStatus = WorkflowTaskStatus.pending
    summary: str | None = None


class WorkflowPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Identifier
    orchestrator: Identifier
    tasks: list[WorkflowTask]
    recipe_digest: str | None = None


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    task_id: str
    provider_id: str
    started_at: datetime
    finished_at: datetime | None
    result: StepResult | None = None
    error: str | None = None
    provider_error: ProviderErrorCode | None = None
    attempts: int = Field(default=0, ge=0)
    tokens_used: int = Field(default=0, ge=0)
    workflow: WorkflowPlan | None = None
    external_delta: ExternalDelta | None = None
    approved_at: datetime | None = None
    workspace_verification: WorkspaceVerification | None = None


class RunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: Task
    run: Run
    transitions: list[TaskStatus]
    checkpoint: Checkpoint
    test_run: TestRun | None = None
    provider_attempts: list[ProviderAttempt] = Field(default_factory=list)


def artifact_path(step: str) -> str:
    """Demo acceptance file for a step. Real projects will use task-owned paths."""

    return f"work/{step}.txt"
