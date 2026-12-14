"""Run TaskFlow in freshly initialized temporary Git repositories."""

import argparse
import json
from pathlib import Path
from shutil import copytree, ignore_patterns
from subprocess import CalledProcessError, PIPE, run
import sys
from tempfile import mkdtemp
from time import perf_counter
import tomllib

from agentnexus.domain.models import ClaudeProbe, RunRecord, TaskStatus


CLI = [sys.executable, "-B", "-X", "utf8", "-m", "agentnexus.interfaces.cli"]
GOAL = "Add task priority"
EXPECTED_PATHS = ["taskflow/api.py", "tests/test_priority.py"]
TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens")


def prepare_demo(target: Path, *, claude: bool = False) -> None:
    fixture = Path(__file__).resolve().parent
    copytree(
        fixture, target, dirs_exist_ok=True,
        ignore=ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache", "state.sqlite", "state.sqlite-*"),
    )

    config_path = target / ".agentnexus" / "config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    config["tests"]["command"][0] = sys.executable
    config_path.write_text(f"[tests]\ncommand = {json.dumps(config['tests']['command'])}\n", encoding="utf-8")
    if claude:
        (config_path.parent / "providers.yaml").write_text(
            "providers: [{id: claude, kind: claude}]\n", encoding="utf-8",
        )

    run(["git", "init", "--quiet"], cwd=target, check=True)
    run(["git", "-c", "core.safecrlf=false", "add", "--all"], cwd=target, check=True)
    run([
        "git", "-c", "user.name=AgentNexus Demo", "-c", "user.email=demo@example.invalid",
        "-c", "core.hooksPath=/dev/null",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Add TaskFlow baseline",
    ], cwd=target, check=True)
    run([*CLI, "init"], cwd=target, stdout=PIPE if claude else None, check=True)


def offline_demo() -> int:
    target = Path(mkdtemp(prefix="agentnexus-taskflow-")).resolve()
    print(f"Demo repository: {target}", flush=True)
    prepare_demo(target)
    execution = run([*CLI, "run", GOAL], cwd=target, text=True, encoding="utf-8", stdout=PIPE)
    if not execution.stdout.strip():
        return execution.returncode or 1
    record = json.loads(execution.stdout)
    print(f"Task status: {record['task']['status']}")
    workflow = record["run"]["workflow"]
    if workflow is not None:
        print(f"Plan: {workflow['id']} ({workflow['orchestrator']})")
        for task in workflow["tasks"]:
            print(f"  {task['actor']}  {task['id']}  {task['status']}")
    if record["test_run"] is not None:
        print(record["test_run"]["stdout"].strip())
    if record["run"]["error"]:
        print(record["run"]["error"], file=sys.stderr)
    print(f"Handoff: {target / 'HANDOFF.md'}")
    if execution.returncode:
        return execution.returncode
    if workflow is None or record["test_run"] is None:
        print("The demo workflow or its tests were not selected.", file=sys.stderr)
        return 1
    return 0


def _total(values: list[int | None]) -> int | None:
    return sum(value for value in values if value is not None) if all(value is not None for value in values) else None


def claude_trial() -> dict:
    start = perf_counter()
    target = Path(mkdtemp(prefix="agentnexus-taskflow-claude-")).resolve()
    trial = {
        "repository": str(target), "probe": None, "outcome": "setup_failed", "run_id": None,
        "run_status": None, "provider_error": None, "test_exit_code": None, "changed_paths": [],
        "provider_attempts": 0, "retries": 0, "tokens": dict.fromkeys(TOKEN_FIELDS),
        "elapsed_seconds": None, "run_seconds": None,
    }

    def call(*args: str):
        return run([*CLI, *args], cwd=target, encoding="utf-8", capture_output=True)

    try:
        prepare_demo(target, claude=True)
        trial["outcome"] = "probe_failed"
        check = call("providers", "probe", "claude")
        probe = ClaudeProbe.model_validate_json(check.stdout)
        trial["probe"] = probe.model_dump(mode="json")
        if check.returncode or probe.status != "ready":
            trial["outcome"] = probe.status if probe.status != "ready" else "probe_failed"
            return trial

        trial["outcome"] = "run_failed"
        trial["provider_attempts"] = trial["retries"] = None
        run_started = perf_counter()
        execution = call("run", GOAL, "--provider", "claude")
        trial["run_seconds"] = round(perf_counter() - run_started, 3)
        record = RunRecord.model_validate_json(execution.stdout)
        attempts = record.provider_attempts
        proof = record.run.workspace_verification
        test = record.test_run
        trial.update(
            run_id=record.run.id, run_status=record.task.status, provider_error=record.run.provider_error,
            provider_attempts=len(attempts), retries=max(0, len(attempts) - 1),
            test_exit_code=test.exit_code if test else None, changed_paths=proof.changed_paths if proof else [],
            tokens={
                field: _total([getattr(attempt.usage, field) if attempt.usage else None for attempt in attempts])
                if attempts else None
                for field in TOKEN_FIELDS
            },
        )
        if execution.returncode or record.task.status != TaskStatus.waiting_for_approval:
            return trial
        trial["outcome"] = "verification_failed"
        if not (record.run.provider_id == "claude" and record.run.result and record.run.result.step == "plan_workflow"
                and test and test.exit_code == 0
                and proof and proof.tests_passed and proof.git_verified and proof.changed_paths == EXPECTED_PATHS):
            return trial
        review = call("review", record.run.id)
        if review.returncode:
            return trial
        evidence = json.loads(review.stdout)
        if not isinstance(evidence, dict) or evidence.get("approval_current") is not True:
            return trial

        trial["outcome"] = "approval_failed"
        approval = call("approve", record.run.id)
        if not approval.returncode:
            approved = RunRecord.model_validate_json(approval.stdout)
            if approved.run.id == record.run.id and approved.task.status == TaskStatus.completed:
                trial.update(outcome="completed", run_status=approved.task.status)
    except (OSError, ValueError, CalledProcessError):
        # Keep the report useful without echoing subprocess output or credentials.
        pass
    finally:
        trial["elapsed_seconds"] = round(perf_counter() - start, 3)
    return trial


def claude_demo(count: int) -> int:
    start = perf_counter()
    trials = [claude_trial() for _ in range(count)]
    started = [trial for trial in trials if trial["run_seconds"] is not None]
    completed = sum(trial["outcome"] == "completed" for trial in trials)
    report = {
        "mode": "claude_cli", "trials_requested": count, "runs_started": len(started),
        "runs_completed": completed, "success_rate": completed / len(started) if started else None,
        "provider_attempts": _total([trial["provider_attempts"] for trial in trials]),
        "retries": _total([trial["retries"] for trial in trials]),
        "tokens": {field: _total([trial["tokens"][field] for trial in started]) if started else None for field in TOKEN_FIELDS},
        "elapsed_seconds": round(perf_counter() - start, 3), "trials": trials,
    }
    print(json.dumps(report, indent=2))
    return 0 if completed == count else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claude", action="store_true", help="Use only the installed Claude Code CLI.")
    parser.add_argument("--runs", type=int, default=1, help="Number of independent Claude demo trials (default: 1).")
    args = parser.parse_args()
    if args.runs < 1 or (not args.claude and args.runs != 1):
        parser.error("--runs must be positive and requires --claude for more than one trial")
    return claude_demo(args.runs) if args.claude else offline_demo()


if __name__ == "__main__":
    sys.exit(main())
