"""Publish a human-readable handoff from the committed run checkpoint."""

import json
from pathlib import Path
import re

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.handoff import HandoffPackage
from agentnexus.domain.models import RunRecord, TaskStatus, TestRun
from agentnexus.workspace.files import HANDOFF_MARKER, HANDOFF_PATHS, owns_handoff, write_text_atomic
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY


OUTPUT_EXCERPT_CHARS = 2000


def published_handoff(workspace: GitWorkspace, package: HandoffPackage) -> Path | None:
    """Locate this package only while its managed projection is still published."""
    marker = f"Package `{package.id}` · Checkpoint `{package.checkpoint_id}`"
    for name in HANDOFF_PATHS:
        try:
            path = workspace.managed_path(name)
            if path.is_file() and owns_handoff(path):
                with path.open(encoding="utf-8") as stream:
                    if any(line.rstrip() == marker for line in stream):
                        return path
        except (AgentNexusError, OSError, UnicodeError):
            continue
    return None


def write_handoff(workspace: GitWorkspace, record: RunRecord, package: HandoffPackage | None = None) -> Path:
    for name in HANDOFF_PATHS:
        try:
            destination = workspace.managed_path(name)
        except AgentNexusError:
            continue
        if not destination.exists() or owns_handoff(destination):
            content = _render(record)
            if package is not None:
                content += _render_package(package, name)
            write_text_atomic(destination, content, staging_directory=workspace.managed_path(STATE_DIRECTORY))
            return destination
    raise AgentNexusError("Both handoff locations contain existing work. The SQLite checkpoint is available.")


def _render(record: RunRecord) -> str:
    run = record.run
    task = record.task
    checkpoint = record.checkpoint
    if task.status == TaskStatus.waiting_for_approval:
        next_step = "Review the recorded result and the target worktree before approving."
    elif task.status == TaskStatus.in_progress:
        next_step = "Check whether the current process is still running before continuing from this checkpoint."
    elif task.status == TaskStatus.handoff_required:
        next_step = "Use this checkpoint to continue once the provider limit is resolved."
    elif task.status == TaskStatus.paused:
        next_step = "Resume the run when ready to continue the remaining steps."
    elif task.status == TaskStatus.completed:
        next_step = "The recorded working tree was approved."
    else:
        next_step = "Resolve the recorded error and continue with the remaining steps."

    lines = [
        HANDOFF_MARKER.rstrip(),
        "# AgentNexus handoff",
        "",
        "## Task and goal",
        f"\nTask `{task.id}` · Run `{run.id}` · Status `{task.status.value}`\n",
        _code(task.goal),
        "\n## Completed work\n",
        _items(task.completed_steps),
        "\n## Remaining work\n",
        _items(checkpoint.remaining_steps),
    ]
    if run.workflow is not None:
        lines.extend(["\n## Agent plan and reports\n", _workflow_details(record)])
    if run.result is not None:
        lines.extend(["\n## Model result\n", _code(run.result.summary)])
    if record.provider_attempts:
        lines.extend(["\n## Provider attempts\n", _attempt_details(record)])
    if run.workspace_verification is not None:
        evidence = run.workspace_verification
        lines.extend([
            "\n## Workspace verification\n",
            f"Git scope verified `{evidence.git_verified}` · Tests passed `{evidence.tests_passed}`",
            "\nAssigned paths\n", _items(evidence.allowed_paths),
            "\nObserved changes\n", _items(evidence.changed_paths),
        ])
    lines.extend([
        "\n## Changed files\n",
        _items(checkpoint.changed_paths),
        "\n## Decisions\n",
        "No decisions recorded.\n",
        "## Tests and results\n",
        _test_details(record.test_run),
        "\n## Errors\n",
        _code(run.error) if run.error is not None else "None.",
        "\n## Git state\n",
        f"- HEAD `{checkpoint.head}`",
        f"- Fingerprint `{checkpoint.fingerprint.digest}`",
        f"- Checkpoint `{checkpoint.id}`",
        "\n## Next steps and constraints\n",
        next_step,
        f"\nProvider `{run.provider_id}` · Attempts `{run.attempts}` · Reported tokens `{run.tokens_used}`",
        "",
    ])
    return "\n".join(lines)


def _render_package(package: HandoffPackage, path: str) -> str:
    lines = [
        "\n## Continuation package\n",
        f"Package `{package.id}` · Checkpoint `{package.checkpoint_id}`",
        f"\nSaved HEAD `{package.base_head}` · Current HEAD `{package.current_head}`",
        f"\nObserved fingerprint `{package.fingerprint}`",
        "\nCurrent dirty paths\n", _items(package.dirty_paths),
        "\nRemaining task paths\n", _items(package.assigned_paths),
        "\nProtected paths\n", _items(package.protected_paths),
        "\nRecorded decisions and outcomes\n", _items(package.decisions),
    ]
    if package.external_delta is not None:
        updates = [f"{item.change} {item.path}" for item in package.external_delta.changes]
        lines.extend(["\nObserved external changes\n", _items(updates)])
    if package.test_command:
        evidence = "matches the observed files" if package.test_current else "needs revalidation before approval"
        lines.append(f"\nRecorded test evidence {evidence}.")
    lines.extend(["\nNext step\n", package.next_step, "\nCopyable continuation prompt\n", _code(package.continuation_prompt(path)), ""])
    return "\n".join(lines)


def _attempt_details(record: RunRecord) -> str:
    lines = []
    for attempt in record.provider_attempts:
        usage = attempt.usage
        count = "usage unavailable"
        if usage is not None:
            counts = [
                (usage.total_tokens, "total"), (usage.input_tokens, "input"), (usage.output_tokens, "output"),
                (usage.cached_input_tokens, "cached input"), (usage.cache_write_input_tokens, "cache write"),
            ]
            count = ", ".join(f"{value} {label}" for value, label in counts if value is not None) + " tokens"
        line = f"- Attempt {attempt.sequence} · `{attempt.status}` · {count}"
        if attempt.error_code is not None:
            line += f" · `{attempt.error_code.value}`"
        if attempt.retry_after_seconds is not None:
            line += f" · Retry-After {attempt.retry_after_seconds:g}s"
        lines.append(line)
    return "\n".join(lines)


def _workflow_details(record: RunRecord) -> str:
    plan = record.run.workflow
    assert plan is not None
    lines = [f"Workflow `{plan.id}` · Orchestrator `{plan.orchestrator}`"]
    for task in plan.tasks:
        lines.append(f"\n### {task.id}\n\nActor `{task.actor}` · Status `{task.status.value}`")
        if task.skill is not None:
            lines.append(f"\nSkill `{task.skill}`")
        if task.depends_on:
            lines.append("\nDependencies\n\n" + _items(task.depends_on))
        if task.writable_paths:
            lines.append("\nAssigned paths\n\n" + _items(task.writable_paths))
        if task.summary is not None:
            lines.append("\n" + _code(task.summary))
    return "\n".join(lines)


def _test_details(result: TestRun | None) -> str:
    if result is None:
        return "No test execution recorded."
    if result.finished_at is None:
        outcome = "Test invocation started. No exit code has been recorded."
    elif result.timed_out:
        outcome = "Wall-clock budget exceeded."
    elif result.exit_code is None:
        outcome = "Test invocation ended without an exit code."
    else:
        outcome = f"Exit code `{result.exit_code}`."
    return "\n".join([
        "Command",
        _code(json.dumps(result.command, ensure_ascii=False)),
        outcome,
        "\nStandard output\n",
        _code(_excerpt(result.stdout)),
        "\nStandard error\n",
        _code(_excerpt(result.stderr)),
    ])


def _items(values: list[str]) -> str:
    return _code("\n".join(values)) if values else "None."


def _excerpt(output: str) -> str:
    if len(output) <= OUTPUT_EXCERPT_CHARS:
        return output or "(empty)"
    return output[:OUTPUT_EXCERPT_CHARS] + "\n[Output excerpt. Full output is stored in SQLite.]"


def _code(value: str) -> str:
    size = max((len(match) for match in re.findall(r"`+", value)), default=2) + 1
    fence = "`" * max(3, size)
    return f"{fence}\n{value}\n{fence}"
