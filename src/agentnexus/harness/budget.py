"""Measure elapsed time and cap retries and provider-reported usage."""

from time import monotonic

from pydantic import ValidationError

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import ModelReply, RunLimits, StepResult
from agentnexus.domain.ports import ModelProvider


class BudgetGuard:
    def __init__(self, limits: RunLimits) -> None:
        self.limits = limits
        self.deadline = monotonic() + limits.max_wall_clock_seconds
        self.attempts = 0
        self.tokens_used = 0

    def remaining_seconds(self) -> float:
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise AgentNexusError("Wall-clock budget exhausted.")
        return remaining

    def complete(self, provider: ModelProvider, goal: str, step: str) -> StepResult:
        max_attempts = min(self.limits.max_attempts, 2)
        problem = "No attempt available."
        while self.attempts < max_attempts:
            self.remaining_seconds()
            if self.tokens_used >= self.limits.max_tokens:
                raise AgentNexusError("Token budget exhausted before another provider attempt.")
            self.attempts += 1

            try:
                response = provider.complete(goal, step)
                output = response
                if isinstance(response, ModelReply):
                    self.tokens_used += response.tokens_used
                    if self.tokens_used > self.limits.max_tokens:
                        raise AgentNexusError("Provider use exceeded the token budget.")
                    output = response.output
                self.remaining_seconds()
                result = StepResult.model_validate(output)
            except ValidationError as exc:
                problem = str(exc)
            else:
                if result.step == step:
                    return result
                problem = f"Provider returned a result for an unexpected step: {result.step}"

        raise AgentNexusError(f"Invalid provider output after {self.attempts} attempt(s): {problem}")
