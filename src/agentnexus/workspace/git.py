"""Read Git workspaces without changing their index or files."""

import hashlib
import json
import os
from pathlib import Path
from shutil import which
import stat
import subprocess

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import WorkspaceFingerprint
from agentnexus.harness.process import platform_environment
from agentnexus.workspace.files import HANDOFF_PATHS, HANDOFF_TEMP_PREFIX, owns_handoff


STATE_DIRECTORY = ".agentnexus"
STATE_DATABASE = "state.sqlite"
LOCK_NAME = "run.lock"
STATE_FILES = tuple(f"{STATE_DATABASE}{suffix}" for suffix in ("", "-journal", "-shm", "-wal"))
STATE_PATHS = frozenset(f"{STATE_DIRECTORY}/{file}" for file in (*STATE_FILES, LOCK_NAME))


class GitWorkspace:
    def __init__(self, root: Path, *, env: dict[str, str] | None = None) -> None:
        self.root = root
        self._env = env

    @classmethod
    def discover(cls, path: Path, *, env: dict[str, str] | None = None) -> "GitWorkspace":
        output = _git(path, "rev-parse", "--show-toplevel", env=env)
        return cls(Path(os.fsdecode(output.rstrip(b"\r\n"))).resolve(), env=env)

    def managed_path(self, relative_path: str) -> Path:
        relative = Path(relative_path)
        if relative.anchor or ".." in relative.parts:
            raise AgentNexusError(f"Invalid managed path: {relative_path}")

        path = self.root
        for part in relative.parts:
            path /= part
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            reparse_tag = getattr(info, "st_reparse_tag", 0)
            is_junction = reparse_tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)
            if stat.S_ISLNK(info.st_mode) or is_junction:
                raise AgentNexusError(f"A managed path cannot be a link or junction: {path}")
        return path

    def diff_summary(self) -> str:
        output = _git(self.root, "diff", "--no-ext-diff", "--no-textconv", "--stat", "HEAD", "--", env=self._env)
        return output.decode("utf-8", errors="replace").strip()

    def git_status(self) -> dict[str, str]:
        env = scoped_git_environment()
        worktree = f"--work-tree={self.root}"
        keys = _git(self.root, worktree, "config", "--null", "--name-only", "--list", env=env).split(b"\0")
        # Git can run clean filters while it refreshes cached stat information.
        filters = sorted({os.fsdecode(key) for key in keys if key.startswith(b"filter.")
                          and key.endswith((b".clean", b".process", b".required"))})
        for index, key in enumerate(filters):
            env[f"GIT_CONFIG_KEY_{index}"] = key
            env[f"GIT_CONFIG_VALUE_{index}"] = "false" if key.endswith(".required") else ""
        env["GIT_CONFIG_COUNT"] = str(len(filters))
        status = _git(
            self.root, worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all",
            "--no-renames", "--no-branch", "--no-show-stash", "--ignore-submodules=all", env=env,
        )
        return _status_paths(status, safe_text=True)

    def capture(self) -> tuple[WorkspaceFingerprint, list[str]]:
        try:
            head = _git(self.root, "rev-parse", "--verify", "HEAD", env=self._env).decode("ascii").strip()
        except AgentNexusError as exc:
            raise AgentNexusError(f"A task needs a target repository with a valid Git HEAD. {exc}") from exc
        status = _git(
            self.root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", env=self._env,
        )
        owned_reports = set()
        for name in HANDOFF_PATHS:
            try:
                path = self.managed_path(name)
            except AgentNexusError:
                continue
            if owns_handoff(path):
                owned_reports.add(name)
        excluded = STATE_PATHS | owned_reports
        temporary_prefix = f"{STATE_DIRECTORY}/{HANDOFF_TEMP_PREFIX}"
        changes = _status_paths(status)
        changes = {path: state for path, state in changes.items()
                   if path not in excluded and not path.startswith(temporary_prefix)}

        listed = _git(self.root, "ls-files", "--cached", "--others", "--exclude-standard", "-z", env=self._env)
        paths = {os.fsdecode(entry) for entry in listed.split(b"\0") if entry} - excluded
        files = {}
        for name in sorted(paths):
            if name.startswith(temporary_prefix):
                continue
            path = self.root / name
            if not path.parent.resolve().is_relative_to(self.root):
                continue
            if path.is_symlink():
                files[name] = hashlib.sha256(b"link\0" + os.fsencode(os.readlink(path))).hexdigest()
            elif path.is_file():
                with path.open("rb") as stream:
                    files[name] = hashlib.file_digest(stream, "sha256").hexdigest()

        excluded_paths = [f":(exclude,literal){path}" for path in sorted(excluded)]
        excluded_paths.append(f":(exclude,glob){temporary_prefix}*")
        index = _git(self.root, "ls-files", "--stage", "-z", "--", ".", *excluded_paths, env=self._env)
        index_digest = hashlib.sha256(index).hexdigest()
        snapshot = json.dumps(
            {
                "head": head,
                "files": files,
                "changes": changes,
                "index": index_digest,
            },
            sort_keys=True,
        )
        digest = hashlib.sha256(snapshot.encode("ascii")).hexdigest()
        return WorkspaceFingerprint(
            head=head, files=files, digest=digest, index_digest=index_digest, path_status=changes,
        ), sorted(changes)


def scoped_git_environment() -> dict[str, str]:
    return {**platform_environment(), "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}


def _status_paths(status: bytes, *, safe_text: bool = False) -> dict[str, str]:
    return {
        (entry[3:].decode("utf-8", errors="replace") if safe_text else os.fsdecode(entry[3:])):
            entry[:2].decode("ascii")
        for entry in status.split(b"\0") if entry
    }


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> bytes:
    program = "git"
    if env is not None:
        found = which("git", path=env.get("PATH", ""))
        if not found or not Path(found).is_absolute() or Path(found).resolve().is_relative_to(cwd):
            raise AgentNexusError("A Git executable outside the inspected repository is required on PATH.")
        program = found
    try:
        result = subprocess.run(
            [program, "--no-pager", "--no-optional-locks", "-C", str(cwd), "-c", "core.fsmonitor=false", *args],
            capture_output=True,
            check=True,
            stdin=subprocess.DEVNULL if env is not None else None,
            env=env,
            timeout=15 if env is not None else None,
        )
    except FileNotFoundError as exc:
        raise AgentNexusError("Git was not found on PATH.") from exc
    except subprocess.CalledProcessError as exc:
        reason = exc.stderr.decode("utf-8", errors="replace").strip() or f"exit code {exc.returncode}"
        raise AgentNexusError(f"git {args[0]} in {cwd}: {reason}") from exc
    except subprocess.TimeoutExpired as exc:
        raise AgentNexusError("Git inspection timed out.") from exc
    return result.stdout
