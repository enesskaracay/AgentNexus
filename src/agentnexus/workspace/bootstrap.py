"""Seed a target repository while preserving its existing files."""

from agentnexus.domain.errors import AgentNexusError
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY, STATE_FILES


DOCUMENTS = {
    "AGENTS.md": "# Agent instructions\n\nRead `ARCHITECTURE.md`, `TASKS.md`, and `HANDOFF.md` before continuing a task.\n",
    "ARCHITECTURE.md": "# Architecture\n\nRecord the target repository’s components, constraints, and test commands here.\n",
    "TASKS.md": "# Tasks\n\nUse `agentnexus run` to record a new task.\n",
    "PROGRESS.md": "# Progress\n\nNo progress entries yet.\n",
    "DECISIONS.md": "# Decisions\n\nNo decisions recorded yet.\n",
    "HANDOFF.md": """# Handoff

## Task and goal

No handoff recorded yet.

## Completed and remaining work

## Changed files and decisions

## Tests, results, and errors

## Git state

## Next steps and constraints
""",
    f"{STATE_DIRECTORY}/.gitignore": "".join(f"/{name}\n" for name in STATE_FILES),
    f"{STATE_DIRECTORY}/providers.yaml": "providers:\n  - id: fake\n    kind: model\n",
}

ROLE_PERMISSIONS = {
    "orchestrator": "[read, report]",
    "backend": "[read, report, write]",
    "qa": "[read, report, write]",
    "reviewer": "[read, report]",
}


def initialize_workspace(workspace: GitWorkspace) -> list[str]:
    manifests = {
        f"{STATE_DIRECTORY}/agents/{role}.yaml": f"id: {role}\npermissions: {permissions}\n"
        for role, permissions in ROLE_PERMISSIONS.items()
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
