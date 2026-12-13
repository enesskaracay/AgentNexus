"""Repository-owned settings for test commands and run limits."""

import tomllib
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import RunLimits
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY


CONFIG_NAME = f"{STATE_DIRECTORY}/config.toml"
CONFIG_TEMPLATE = """[tests]
# Configure a trusted executable followed by its arguments.
# Example: command = ["python", "-m", "pytest"]
command = []

[budget]
max_attempts = 2
max_tokens = 8000
max_wall_clock_seconds = 120
"""


class TestSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command: list[Annotated[str, Field(strict=True)]] = Field(default_factory=list)

    @field_validator("command")
    @classmethod
    def validate_command(cls, command: list[str]) -> list[str]:
        if command and (not command[0].strip() or any("\0" in argument for argument in command)):
            raise ValueError("command needs a non-empty executable and arguments without NUL bytes")
        return command


class WorkspaceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tests: TestSettings = Field(default_factory=TestSettings)
    budget: RunLimits = Field(default_factory=RunLimits)


def load_config(workspace: GitWorkspace) -> WorkspaceConfig:
    path = workspace.managed_path(CONFIG_NAME)
    try:
        with path.open("rb") as stream:
            return WorkspaceConfig.model_validate(tomllib.load(stream))
    except FileNotFoundError:
        return WorkspaceConfig()
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, ValidationError) as exc:
        raise AgentNexusError(f"Invalid {CONFIG_NAME}: {exc}") from exc
