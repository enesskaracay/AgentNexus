"""Reproduce the manual Codex to Antigravity handoff in a disposable TaskFlow copy."""

import argparse
import json
from pathlib import Path
from subprocess import CalledProcessError, run
import sys
from xml.etree import ElementTree

from agentnexus.application.run import resume_goal, run_goal
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import RunRecord, TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.interfaces.continuation import manual_handoff, require_run
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.config import select_provider
from agentnexus.workspace.config import load_config
from agentnexus.workspace.git import GitWorkspace
from agentnexus.workspace.lease import workspace_lease

from run_demo import CLI, GOAL, prepare_demo


DEMO_TOKENS = 25_000
STEPS = ["implement-priority", "add-priority-tests", "verify-priority", "review-priority"]
BACKEND = "taskflow/api.py"
MARKER = b"\n# Local edit made after the Backend checkpoint.\n"


def prepare(root: Path, target: Path) -> None:
    root.mkdir()
    prepare_demo(target)
    state = target / ".agentnexus"
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
               "--junitxml", str(root / "pytest.xml")]
    (state / "config.toml").write_text(
        f"[tests]\ncommand = {json.dumps(command)}\n\n[budget]\nmax_tokens = {DEMO_TOKENS}\nmax_attempts = 1\n",
        encoding="utf-8",
    )
    (state / "providers.yaml").write_text(
        "providers: [{id: codex, kind: codex}, {id: agy, kind: antigravity}]\n", encoding="utf-8",
    )
    (target / "handoff-staged.txt").write_text("Staged demo edit.\n", encoding="utf-8")
    run(["git", "-c", "core.safecrlf=false", "add", "--", "handoff-staged.txt"], cwd=target, check=True)
    with (target / "README.md").open("ab") as readme:
        readme.write(b"\nLocal unstaged demo edit.\n")
    (target / "handoff-untracked.txt").write_text("Untracked demo edit.\n", encoding="utf-8")


def summarize(record: RunRecord, **details: object) -> None:
    print(json.dumps({
        "run_id": record.run.id, "status": record.task.status,
        "completed_steps": record.task.completed_steps, "remaining_steps": record.task.remaining_steps,
        "provider_error": record.run.provider_error,
        "usage": [{"provider": attempt.provider_id, "status": attempt.status,
                   "tokens": attempt.usage.model_dump() if attempt.usage else None}
                  for attempt in record.provider_attempts],
        "remaining_tokens": max(0, DEMO_TOKENS - record.run.tokens_used), **details,
    }, indent=2))


def demo(phase: str, root: Path) -> int:
    target = root / "taskflow"
    if phase == "start":
        prepare(root, target)
    target = target.resolve()
    workspace = GitWorkspace.discover(target)
    if workspace.root != target:
        raise AgentNexusError("Expected the disposable TaskFlow Git repository.")
    config = load_config(workspace)
    if config.budget.max_tokens != DEMO_TOKENS:
        raise AgentNexusError("The disposable TaskFlow copy needs its demo budget.")
    store = SqliteRunStore(target / ".agentnexus/state.sqlite")
    tests = ToolGateway(workspace, "harness", test_command=tuple(config.tests.command))
    workflow = load_workflow(workspace, GOAL, None, has_test_command=True)

    with workspace_lease(workspace):
        if phase == "start":
            codex = select_provider(workspace, "codex")

            def pause_after_backend() -> None:
                active = require_run(store, None)
                if active.task.completed_steps == STEPS[:1]:
                    store.request_pause(active.run.id)

            result = run_goal(GOAL, workspace, codex, store, limits=config.budget, tests=tests,
                              workflow=workflow, on_checkpoint=pause_after_backend,
                              stop_requested=lambda run_id: store.control(run_id).pause_requested)
            if result.task.status != TaskStatus.paused:
                manual_handoff(workspace, store, result)
                summarize(result)
                return 1
            with (target / BACKEND).open("ab") as source:
                source.write(MARKER)
            manual_handoff(workspace, store, result)
            summarize(result, checkpoint_id=result.checkpoint.id)
            return 0

        paused = require_run(store, None)
        if paused.task.status != TaskStatus.paused or paused.task.completed_steps != STEPS[:1]:
            raise AgentNexusError("Start the demo and reach the Backend checkpoint before switching.")
        before, _ = workspace.capture()
        package, _ = manual_handoff(workspace, store, paused)
        agy = select_provider(workspace, "agy", package=package, record_probe=store.save_provider_probe)
        # The public resume command can reuse the accepted Codex assessment. Ask for
        # a fresh assessment via the same application API used in the live trial.
        fresh = paused.model_copy(deep=True)
        fresh.run.result = None
        store.switch_provider(paused.run.id, "agy")
        store.request_pause(paused.run.id, False)
        result = resume_goal(fresh, workspace, agy, store, limits=config.budget, tests=tests, workflow=workflow)
        manual_handoff(workspace, store, result)
        after, _ = workspace.capture()

    if result.task.status != TaskStatus.waiting_for_approval:
        summarize(result)
        return 1
    if (result.run.id != paused.run.id or result.task.id != paused.task.id
            or result.task.completed_steps != STEPS or result.run.provider_id != "agy"
            or result.provider_attempts[0] != paused.provider_attempts[0]
            or result.provider_attempts[-1].status != "succeeded"):
        raise AgentNexusError("The saved run did not finish with an Antigravity assessment.")
    changed = {p for p in before.files.keys() | after.files.keys() if before.files.get(p) != after.files.get(p)}
    if (before.head != after.head or before.index_digest != after.index_digest
            or changed != {"tests/test_priority.py"} or not (target / BACKEND).read_bytes().endswith(MARKER)):
        raise AgentNexusError("Unexpected Git change during the handoff.")

    review = run([*CLI, "review", result.run.id, "--workspace", str(target)],
                 capture_output=True, encoding="utf-8", check=True)
    view = json.loads(review.stdout)
    test_run = view["test_run"]
    suite = ElementTree.parse(root / "pytest.xml").find(".//testsuite")
    if (not view["approval_current"] or not test_run or test_run["exit_code"] != 0
            or test_run["verified_digest"] != after.digest or suite is None
            or [suite.get(key) for key in ("tests", "failures", "errors", "skipped")] != ["5", "0", "0", "0"]):
        raise AgentNexusError("Expected five passing pytest tests and current review evidence.")
    summarize(result, backend_completed=1, git_preserved=True, pytest_passed=5, approval_current=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("start", "switch-to-agy"))
    parser.add_argument("directory", type=Path, help="A new temporary directory for this demo")
    args = parser.parse_args()
    try:
        return demo(args.phase, args.directory.resolve())
    except (AgentNexusError, OSError, CalledProcessError, ValueError, ElementTree.ParseError) as exc:
        print(f"Demo stopped: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
