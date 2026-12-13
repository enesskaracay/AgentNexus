"""A deterministic model provider for the offline kernel demo."""

from agentnexus.domain.models import StepResult


class FakeProvider:
    id = "fake"

    def complete(self, goal: str, step: str) -> StepResult:
        return StepResult(step=step, summary=f"Demo analysis recorded the goal: {goal}")
