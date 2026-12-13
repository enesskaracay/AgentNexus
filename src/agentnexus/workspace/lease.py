"""Keep execution single-writer per workspace, with OS cleanup on interruption."""

from collections.abc import Iterator
from contextlib import contextmanager
import errno
import os

from agentnexus.domain.errors import AgentNexusError
from agentnexus.workspace.git import GitWorkspace, LOCK_NAME, STATE_DIRECTORY


class WorkspaceBusy(AgentNexusError):
    """A different AgentNexus process is running in this workspace."""


@contextmanager
def workspace_lease(workspace: GitWorkspace) -> Iterator[None]:
    path = workspace.managed_path(f"{STATE_DIRECTORY}/{LOCK_NAME}")
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise WorkspaceBusy("An AgentNexus run is already active in this workspace.") from exc
        yield
