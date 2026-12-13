"""Copy the fixture to a temporary Git repo and run the installed CLI."""

import json
from pathlib import Path
from shutil import copytree, ignore_patterns
from subprocess import PIPE, run
import sys
from tempfile import mkdtemp
import tomllib


def main() -> int:
    fixture = Path(__file__).resolve().parent
    target = Path(mkdtemp(prefix="agentnexus-taskflow-")).resolve()
    print(f"Demo repository: {target}", flush=True)
    copytree(
        fixture, target, dirs_exist_ok=True,
        ignore=ignore_patterns(".git", ".venv", "__pycache__", ".pytest_cache", "state.sqlite", "state.sqlite-*"),
    )

    config_path = target / ".agentnexus" / "config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    config["tests"]["command"][0] = sys.executable
    config_path.write_text(f"[tests]\ncommand = {json.dumps(config['tests']['command'])}\n", encoding="utf-8")

    run(["git", "init", "--quiet"], cwd=target, check=True)
    run(["git", "-c", "core.safecrlf=false", "add", "--all"], cwd=target, check=True)
    run([
        "git", "-c", "user.name=AgentNexus Demo", "-c", "user.email=demo@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Add TaskFlow baseline",
    ], cwd=target, check=True)

    cli = [sys.executable, "-B", "-X", "utf8", "-m", "agentnexus.interfaces.cli"]
    run([*cli, "init"], cwd=target, check=True)
    execution = run([*cli, "run", "Add task priority"], cwd=target, text=True, encoding="utf-8", stdout=PIPE)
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


if __name__ == "__main__":
    sys.exit(main())
