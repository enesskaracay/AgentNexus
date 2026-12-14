"""Record tool completion without changing the tool's outcome."""

from collections.abc import Iterator
from contextlib import contextmanager
import logging
from time import perf_counter_ns
from typing import Literal

from agentnexus.domain.errors import ToolDenied
from agentnexus.domain.models import ToolCompletion
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.workspace.git import GitWorkspace


logger = logging.getLogger(__name__)


@contextmanager
def log_tool_completion(workspace: GitWorkspace, tool_name: str, agent_role: str) -> Iterator[None]:
    started = perf_counter_ns()
    status: Literal["succeeded", "denied", "failed"] = "failed"
    try:
        yield
    except ToolDenied:
        status = "denied"
        raise
    else:
        status = "succeeded"
    finally:
        duration_ms = (perf_counter_ns() - started) // 1_000_000
        completion = ToolCompletion(
            tool_name=tool_name, agent_role=agent_role, duration_ms=duration_ms, status=status,
        )
        try:
            _record_completion(workspace, completion)
        except Exception:
            _report_failure(workspace, completion)


def _record_completion(workspace: GitWorkspace, completion: ToolCompletion) -> None:
    store = SqliteRunStore.for_workspace(workspace)
    store.require_database()
    store.initialize()
    store.save_tool_event(completion)


def _report_failure(workspace: GitWorkspace, completion: ToolCompletion) -> None:
    try:
        store = SqliteRunStore.for_workspace(workspace)
        store.require_database()
        store.save_tool_event(completion, hook_failed=True)
        return
    except Exception:
        pass
    try:
        logger.warning("tool_hook_failed tool=%s role=%s duration_ms=%d status=%s",
                       completion.tool_name, completion.agent_role, completion.duration_ms, completion.status)
    except Exception:
        # A failed diagnostic handler must not replace the tool result either.
        pass
