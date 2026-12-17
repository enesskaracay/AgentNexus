"""Seed a target repository while preserving its existing files."""

from agentnexus.domain.errors import AgentNexusError
from agentnexus.harness.tools import AGENT_PERMISSIONS
from agentnexus.providers.config import PROVIDERS_NAME, PROVIDERS_TEMPLATE
from agentnexus.workspace.config import CONFIG_NAME, CONFIG_TEMPLATE
from agentnexus.workspace.files import HANDOFF_TEMPLATE, HANDOFF_TEMP_PREFIX
from agentnexus.workspace.git import GitWorkspace, LOCK_NAME, STATE_DIRECTORY, STATE_FILES


DOCUMENTS = {
    "AGENTS.md": "# Agent instructions\n\nRead `ARCHITECTURE.md`, `TASKS.md`, and `HANDOFF.md` before continuing a task.\n",
    "ARCHITECTURE.md": "# Architecture\n\nRecord the target repository’s components, constraints, and test commands here.\n",
    "TASKS.md": "# Tasks\n\nUse `agentnexus run` to record a new task.\n",
    "PROGRESS.md": "# Progress\n\nNo progress entries yet.\n",
    "DECISIONS.md": "# Decisions\n\nNo decisions recorded yet.\n",
    "HANDOFF.md": HANDOFF_TEMPLATE,
    f"{STATE_DIRECTORY}/.gitignore": "".join(f"/{name}\n" for name in (*STATE_FILES, LOCK_NAME, f"{HANDOFF_TEMP_PREFIX}*")),
    PROVIDERS_NAME: PROVIDERS_TEMPLATE,
    CONFIG_NAME: CONFIG_TEMPLATE,
    f"{STATE_DIRECTORY}/workflows/verify.yaml": (
        "id: verify\ngoals: [Verify current changes]\nsteps:\n  - id: run-tests\n    kind: test\n"
    ),
}


def initialize_workspace(workspace: GitWorkspace) -> list[str]:
    manifests = {
        f"{STATE_DIRECTORY}/agents/{role}.yaml": f"id: {role}\npermissions: [{', '.join(sorted(permissions))}]\n"
        for role, permissions in AGENT_PERMISSIONS.items()
    }
    workspace.managed_path(f"{STATE_DIRECTORY}/skills").mkdir(parents=True, exist_ok=True)

    created = []
    for name, content in (DOCUMENTS | manifests).items():
        path = workspace.managed_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
        except FileExistsError:
            if not path.is_file():
                raise AgentNexusError(f"Expected a file at {path}.") from None
        else:
            created.append(name)
    return created
