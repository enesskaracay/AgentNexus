"""Measure elapsed time and cap retries and provider-reported usage."""

from collections.abc import Callable
from datetime import UTC, datetime
from time import monotonic

from pydantic import ValidationError

from agentnexus.domain.errors import AgentNexusError, ProviderFailure
from agentnexus.domain.models import (
    ModelReply, ModelRequest, ProviderAttempt, ProviderErrorCode, RunLimits, StepResult, TokenUsage,
)
from agentnexus.domain.ports import BudgetedModelProvider, ModelProvider


class BudgetGuard:
    def __init__(self, limits: RunLimits, attempts: list[ProviderAttempt] | None = None, tokens_used: int = 0) -> None:
        self.limits = limits
        self.deadline = monotonic() + limits.max_wall_clock_seconds
        self.provider_attempts = list(attempts or ())
        self.prior_attempts = len(self.provider_attempts)
        self.tokens_used = tokens_used

    @property
    def attempts(self) -> int:
        return len(self.provider_attempts)

    def remaining_seconds(self) -> float:
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise AgentNexusError("Wall-clock budget exhausted.")
        return remaining

    def complete(
        self,
        provider: ModelProvider,
        goal: str,
        step: str,
        *,
        on_attempt: Callable[[StepResult | None], None] | None = None,
    ) -> StepResult:
        max_attempts = min(self.limits.max_attempts, 2)
        while self.attempts - self.prior_attempts < max_attempts:
            available = self.limits.max_tokens - self.tokens_used
            if available <= 0:
                raise ProviderFailure(
                    ProviderErrorCode.budget_exhausted, "Token budget exhausted before another provider attempt.",
                )
            self._model_timeout()
            attempt = ProviderAttempt(sequence=self.attempts + 1, provider_id=provider.id, step=step,
                                      started_at=datetime.now(UTC))
            self.provider_attempts.append(attempt)
            if on_attempt is not None:
                on_attempt(None)

            error = None
            try:
                timeout = self._model_timeout()
                if isinstance(provider, BudgetedModelProvider):
                    response = provider.complete_with_limits(ModelRequest(
                        goal=goal, step=step, timeout_seconds=timeout, remaining_tokens=available,
                        correction=attempt.sequence > self.prior_attempts + 1,
                    ))
                else:
                    response = provider.complete(goal, step)
                output = response
                if isinstance(response, ModelReply):
                    usage = TokenUsage(
                        total_tokens=response.tokens_used, input_tokens=response.input_tokens,
                        output_tokens=response.output_tokens, cached_input_tokens=response.cached_input_tokens,
                        cache_write_input_tokens=response.cache_write_input_tokens,
                    )
                    if any(count is not None for count in usage.model_dump().values()):
                        attempt.usage = usage
                    attempt.model = response.model
                    attempt.request_id = response.request_id
                    attempt.session_id = response.session_id
                    output = response.output
                self._model_timeout()
                result = StepResult.model_validate(output)
                if result.step != step:
                    raise ProviderFailure(ProviderErrorCode.invalid_output, "Provider returned a result for an unexpected step.")
                if not result.summary.strip():
                    raise ProviderFailure(ProviderErrorCode.invalid_output, "Provider returned an empty summary.")
            except ValidationError:
                error = ProviderFailure(ProviderErrorCode.invalid_output, "Provider response did not match the output schema.")
            except ProviderFailure as exc:
                error = exc
                attempt.usage = exc.usage or attempt.usage
                attempt.model = exc.model or attempt.model
                attempt.request_id = exc.request_id or attempt.request_id
                attempt.session_id = exc.session_id or attempt.session_id
                attempt.http_status = exc.http_status
                attempt.retry_after_seconds = exc.retry_after_seconds
            except AgentNexusError as exc:
                error = ProviderFailure(ProviderErrorCode.rejected_request, str(exc))

            if attempt.usage is not None:
                self.tokens_used += attempt.usage.known_tokens
                if self.tokens_used > self.limits.max_tokens:
                    error = ProviderFailure(ProviderErrorCode.budget_exhausted, "Provider use exceeded the token budget.")

            attempt.finished_at = datetime.now(UTC)
            attempt.status = "succeeded" if error is None else "failed"
            if error is not None:
                attempt.error_code = error.code
                attempt.error = str(error)
            if on_attempt is not None:
                on_attempt(result if error is None else None)
            if error is None:
                return result
            if error.code != ProviderErrorCode.invalid_output:
                raise error
            if self.attempts - self.prior_attempts == max_attempts:
                raise ProviderFailure(
                    error.code, f"Invalid provider output after {max_attempts} attempt(s): {error}",
                ) from error

        raise ProviderFailure(ProviderErrorCode.budget_exhausted, "Provider attempt budget exhausted.")

    def _model_timeout(self) -> float:
        try:
            return self.remaining_seconds()
        except AgentNexusError as exc:
            raise ProviderFailure(ProviderErrorCode.timeout, str(exc)) from exc
