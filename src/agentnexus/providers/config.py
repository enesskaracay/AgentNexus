"""Load named inference profiles without reading credentials until selection."""

from collections.abc import Callable
from typing import Annotated, Literal
import os
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from agentnexus.coding_tools.antigravity import AntigravityCli
from agentnexus.coding_tools.claude import ClaudeCode
from agentnexus.coding_tools.codex import CodexCli, CodexContinuation
from agentnexus.coding_tools.copilot import CopilotCli
from agentnexus.coding_tools.cursor import CursorAgent
from agentnexus.domain.errors import AgentNexusError, ProviderUnavailable
from agentnexus.domain.handoff import HandoffPackage
from agentnexus.domain.models import AntigravityProbe, ClaudeProbe, CopilotProbe, CursorProbe, Identifier
from agentnexus.domain.ports import ModelProvider
from agentnexus.providers.fake import FakeProvider
from agentnexus.providers.openai_compatible import OpenAICompatibleProvider, ResponseFormat, TokenLimitField
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY
from agentnexus.workspace.yaml import read_yaml


PROVIDERS_NAME = f"{STATE_DIRECTORY}/providers.yaml"
PROVIDERS_TEMPLATE = """providers:
  - id: fake
    kind: model
  # Add a profile and select it with agentnexus run --provider <id>.
  # - id: openai
  #   kind: openai_compatible
  #   base_url: https://api.openai.com/v1
  #   model: your-model-id
  #   api_key_env: OPENAI_API_KEY
  # - id: codex
  #   kind: codex
"""


class FakeProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Literal["fake"]
    kind: Literal["model"]


class CompatibleProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["openai_compatible"]
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    base_url: str = "https://api.openai.com/v1"
    api_key_env: Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")] | None = None
    response_format: ResponseFormat = "json_schema"
    token_field: TokenLimitField = "max_completion_tokens"
    max_output_tokens: int = Field(default=512, ge=1, strict=True)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        if any(char.isspace() for char in value) or "?" in value or "#" in value:
            raise ValueError("base_url must be an HTTP(S) API base URL")
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or not url.hostname or url.username is not None or url.query or url.fragment:
            raise ValueError("base_url must be an HTTP(S) API base URL without credentials, query, or fragment")
        if url.port == 0:
            raise ValueError("base_url port must be positive")
        return value.rstrip("/")


class CodexProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["codex"]


class ClaudeProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["claude"]


class AntigravityProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["antigravity"]


class CursorProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["cursor"]


class CopilotProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["copilot"]


Profile = Annotated[
    FakeProfile | CompatibleProfile | CodexProfile | ClaudeProfile | AntigravityProfile | CursorProfile | CopilotProfile,
    Field(discriminator="kind"),
]


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: list[Profile]


def load_profiles(workspace: GitWorkspace) -> dict[str, Profile]:
    profiles: dict[str, Profile] = {"fake": FakeProfile(id="fake", kind="model")}
    path = workspace.managed_path(PROVIDERS_NAME)
    try:
        config = read_yaml(path, ProviderConfig)
    except FileNotFoundError:
        return profiles

    if len({profile.id for profile in config.providers}) != len(config.providers):
        raise AgentNexusError(f"Duplicate provider ids in {PROVIDERS_NAME}.")
    for profile in config.providers:
        if not isinstance(profile, FakeProfile) and profile.id == "fake":
            raise AgentNexusError("The built-in provider id 'fake' is reserved.")
        if profile.id == "manual":
            raise AgentNexusError("The handoff provider id 'manual' is reserved.")
        profiles[profile.id] = profile
    return profiles


def select_provider(
    workspace: GitWorkspace, provider_id: str, *, package: HandoffPackage | None = None, session_id: str | None = None,
    record_probe: Callable[[ClaudeProbe | AntigravityProbe | CursorProbe | CopilotProbe], None] | None = None,
) -> ModelProvider:
    if provider_id == "fake":
        return FakeProvider()
    profile = load_profiles(workspace).get(provider_id)
    if isinstance(profile, CodexProfile):
        return CodexContinuation(CodexCli(workspace.root, profile.id), package, session_id)
    if isinstance(profile, (ClaudeProfile, AntigravityProfile)):
        factory = ClaudeCode if isinstance(profile, ClaudeProfile) else AntigravityCli
        adapter = factory(workspace, profile.id, package, session_id)
        if record_probe is not None:
            record_probe(adapter.probe)
        adapter.require_ready()
        return adapter
    if isinstance(profile, (CursorProfile, CopilotProfile)):
        checkpoint_adapter = CursorAgent if isinstance(profile, CursorProfile) else CopilotCli
        tool = checkpoint_adapter(workspace, profile.id, package)
        if record_probe is not None:
            record_probe(tool.probe)
        tool.require_ready()
        return tool
    if not isinstance(profile, CompatibleProfile):
        raise AgentNexusError(f"Unknown inference provider '{provider_id}'.")

    url = urlsplit(profile.base_url)
    official_openai = url.scheme == "https" and url.hostname == "api.openai.com" and url.port in (None, 443)
    key_env = profile.api_key_env or ("OPENAI_API_KEY" if official_openai else None)
    api_key = None
    if key_env is not None:
        if key_env == "OPENAI_API_KEY" and not official_openai:
            raise AgentNexusError("OPENAI_API_KEY is reserved for the official OpenAI HTTPS endpoint.")
        if url.scheme != "https" and url.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise AgentNexusError("A provider with a credential needs HTTPS or a loopback endpoint.")
        api_key = os.environ.get(key_env, "").strip()
        if not api_key:
            raise ProviderUnavailable(f"Provider '{provider_id}' requires the {key_env} environment variable.")
        if any(not 32 <= ord(char) <= 126 for char in api_key):
            raise AgentNexusError(f"Provider '{provider_id}' has an invalid bearer credential in {key_env}.")
    return OpenAICompatibleProvider(
        provider_id=profile.id, base_url=profile.base_url, model=profile.model, api_key=api_key,
        response_format=profile.response_format, token_field=profile.token_field, max_output_tokens=profile.max_output_tokens,
    )
