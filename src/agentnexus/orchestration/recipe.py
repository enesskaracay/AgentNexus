"""Data contracts for the offline workflow recipes shipped with a target repo."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agentnexus.domain.models import Identifier


Nonempty = Annotated[str, Field(min_length=1)]


class StepSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    depends_on: list[Identifier] = Field(default_factory=list)


class EditSpec(StepSpec):
    kind: Literal["edit"]
    agent: Identifier
    writable_paths: list[Nonempty] = Field(min_length=1)
    path: Nonempty
    replace: Nonempty | None = None
    content: Nonempty


class SkillEditSpec(StepSpec):
    kind: Literal["skill"]
    agent: Identifier
    writable_paths: list[Nonempty] = Field(min_length=1)
    skill: Identifier
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class VerifySpec(StepSpec):
    kind: Literal["test"]


class ReviewCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: Nonempty
    contains: Nonempty


class ReviewSpec(StepSpec):
    kind: Literal["review"]
    agent: Identifier
    checks: list[ReviewCheck] = Field(min_length=1)


WorkflowStep = Annotated[EditSpec | SkillEditSpec | VerifySpec | ReviewSpec, Field(discriminator="kind")]


class WorkflowRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    orchestrator: Identifier = "orchestrator"
    goals: list[Nonempty] = Field(default_factory=list)
    steps: list[WorkflowStep] = Field(min_length=1)
