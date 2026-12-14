"""Load agent identities and tool permissions from the target repository."""

from pydantic import BaseModel, ConfigDict

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import Identifier, Permission
from agentnexus.harness.tools import validate_agent_permissions
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY
from agentnexus.workspace.yaml import read_yaml


AGENTS_DIRECTORY = f"{STATE_DIRECTORY}/agents"


class AgentManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    permissions: frozenset[Permission]
    skills: frozenset[Identifier] = frozenset()


class AgentRegistry:
    def __init__(self, workspace: GitWorkspace) -> None:
        directory = workspace.managed_path(AGENTS_DIRECTORY)
        if directory.exists() and not directory.is_dir():
            raise AgentNexusError(f"Expected an agent manifest directory at {directory}.")
        self.manifests = {}
        for entry in sorted(directory.glob("*.yaml")):
            path = workspace.managed_path(f"{AGENTS_DIRECTORY}/{entry.name}")
            manifest = read_yaml(path, AgentManifest)
            if entry.stem != manifest.id:
                raise AgentNexusError(f"Agent id '{manifest.id}' must match manifest filename '{entry.name}'.")
            validate_agent_permissions(manifest.id, manifest.permissions)
            self.manifests[manifest.id] = manifest

    def require(self, agent_id: str, *permissions: Permission) -> AgentManifest:
        manifest = self.manifests.get(agent_id)
        if manifest is None:
            raise AgentNexusError(f"Missing agent manifest for '{agent_id}'.")
        missing = set(permissions) - manifest.permissions
        if missing:
            raise AgentNexusError(f"Agent '{agent_id}' lacks required permissions: {', '.join(sorted(missing))}.")
        return manifest
