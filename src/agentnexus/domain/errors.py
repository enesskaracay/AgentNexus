"""Domain failures. Adapters translate platform errors into these types."""

from __future__ import annotations

from agentnexus.domain.models import AttemptResult, ProviderErrorCode, TokenUsage


class AgentNexusError(Exception):
    """Base error for harness control flow."""


class ProviderUnavailable(AgentNexusError):
    """The selected provider cannot start in the current environment."""


class ProviderFailure(AgentNexusError):
    """An inference failure with sanitized metadata for the checkpoint."""

    def __init__(
        self,
        code: ProviderErrorCode,
        message: str,
        *,
        usage: TokenUsage | None = None,
        model: str | None = None,
        request_id: str | None = None,
        session_id: str | None = None,
        http_status: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        self.code = code
        self.usage = usage
        self.model = model
        self.request_id = request_id
        self.session_id = session_id
        self.http_status = http_status
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


class QuotaExceeded(AgentNexusError):
    """The adapter stopped because its usage window was exhausted.

    The partial attempt is kept so the same task can continue from Git state.
    """

    def __init__(self, attempt: AttemptResult) -> None:
        self.attempt = attempt
        super().__init__(
            f"{attempt.adapter_id} quota exhausted at {attempt.result_head}"
        )


class ToolDenied(AgentNexusError):
    """A tool call was rejected before it touched the workspace."""

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"tool denied: {tool_name}")


class AdapterIneligible(AgentNexusError):
    """The adapter cannot satisfy the role's runtime capability requirement."""

    def __init__(self, role: str, reason: str) -> None:
        self.role = role
        self.reason = reason
        super().__init__(f"{role} adapter ineligible: {reason}")


class InvalidTransition(AgentNexusError):
    """A task status change is not part of the workflow state machine."""

    def __init__(self, current: str, target: str) -> None:
        self.current = current
        self.target = target
        super().__init__(f"cannot transition {current} -> {target}")
