"""A deterministic model provider for the offline kernel demo."""

from agentnexus.domain.models import ModelReply, StepResult


class FakeProvider:
    id = "fake"

    def complete(self, goal: str, step: str) -> ModelReply:
        result = StepResult(step=step, summary=f"Demo analysis recorded the goal: {goal}")
        return ModelReply(output=result, tokens_used=0)
