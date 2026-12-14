"""Authorize individual tool calls before resolving paths or running commands."""

import os
from pathlib import Path, PureWindowsPath

from agentnexus.domain.errors import AgentNexusError, ToolDenied
from agentnexus.domain.models import Permission, REVIEWER_PERMISSIONS, TestRun
from agentnexus.harness.test_runner import execute_tests
from agentnexus.workspace.files import write_text_atomic
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY, STATE_PATHS


AGENT_PERMISSIONS = {
    "orchestrator": frozenset({Permission.read, Permission.report}),
    "backend": frozenset({Permission.read, Permission.report, Permission.write}),
    "qa": frozenset({Permission.read, Permission.report, Permission.write}),
    "reviewer": REVIEWER_PERMISSIONS,
}
ROLE_PERMISSIONS = AGENT_PERMISSIONS | {"harness": frozenset({Permission.execute_tests})}
AGENT_TOOL_PERMISSIONS = frozenset({Permission.read, Permission.report, Permission.write})
MANAGED_CONTEXT_FILES = {"tasks.md", "progress.md", "decisions.md", "handoff.md"}


def validate_agent_permissions(role: str, permissions: frozenset[Permission]) -> None:
    allowed = AGENT_PERMISSIONS.get(role, AGENT_TOOL_PERMISSIONS)
    if role == "harness" or not permissions <= allowed:
        raise AgentNexusError(f"Manifest permissions exceed the allowed tools for '{role}'.")


class ToolGateway:
    def __init__(
        self,
        workspace: GitWorkspace,
        role: str,
        *,
        permissions: frozenset[Permission] | None = None,
        writable_paths: tuple[str, ...] = (),
        test_command: tuple[str, ...] = (),
    ) -> None:
        if permissions is None:
            if role not in ROLE_PERMISSIONS:
                raise AgentNexusError(f"Unknown tool permission profile: {role}")
            permissions = ROLE_PERMISSIONS[role]
        else:
            validate_agent_permissions(role, permissions)
        self._workspace = workspace
        self._role = role
        self._permissions = permissions
        self._writable_paths = frozenset(os.path.normcase(str(Path(path))) for path in writable_paths)
        self._test_command = test_command

    @property
    def command(self) -> tuple[str, ...]:
        return self._test_command

    def read_text(self, path: str, *, preserve_newlines: bool = False) -> str:
        self._require(Permission.read, "read_text")
        with self._path(path, "read_text").open(encoding="utf-8", newline="" if preserve_newlines else None) as stream:
            return stream.read()

    def git_status(self) -> dict[str, str]:
        self._require(Permission.read, "git_status")
        if self._role != "reviewer":
            raise ToolDenied("git_status")
        return self._workspace.git_status()

    def write_text(self, path: str, content: str) -> None:
        self._require(Permission.write, "write_text")
        target = self._path(path, "write_text")
        relative = target.relative_to(self._workspace.root)
        if (
            os.path.normcase(str(relative)) not in self._writable_paths
            or relative.parts[0].casefold() == STATE_DIRECTORY
            or relative.as_posix().casefold() in MANAGED_CONTEXT_FILES
        ):
            raise ToolDenied("write_text")
        target.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(target, content)

    def report(self, text: str) -> str:
        self._require(Permission.report, "report")
        return text

    def run_tests(self, attempt: TestRun, timeout_seconds: float) -> TestRun:
        self._require(Permission.execute_tests, "run_tests")
        if not self.command or tuple(attempt.command) != self.command:
            raise ToolDenied("run_tests")
        return execute_tests(self._workspace.root, attempt, timeout_seconds)

    def _require(self, permission: Permission, tool: str) -> None:
        if permission not in self._permissions:
            raise ToolDenied(tool)

    def _path(self, value: str, tool: str) -> Path:
        relative = Path(value)
        if (
            not relative.parts
            or relative.anchor
            or any(part.casefold() == ".git" or part == ".." for part in relative.parts)
            or relative.as_posix().casefold() in STATE_PATHS
            or (os.name == "nt" and any(_invalid_windows_name(part) for part in relative.parts))
        ):
            raise ToolDenied(tool)
        return self._workspace.managed_path(value)


def _invalid_windows_name(part: str) -> bool:
    is_reserved = getattr(os.path, "isreserved", None)
    if is_reserved is not None:
        return is_reserved(part)
    return ":" in part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
