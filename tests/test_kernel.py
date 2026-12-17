from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from agentnexus.application.run import run_goal
from agentnexus.domain.errors import AgentNexusError, InvalidTransition, ToolDenied
from agentnexus.domain.models import ModelReply, RunLimits, RunRecord, StepResult, TaskStatus
from agentnexus.domain.models import TestRun as RecordedTest
from agentnexus.domain.transitions import transition
from agentnexus.harness.budget import BudgetGuard
from agentnexus.harness.tools import ToolGateway
from agentnexus.memory import sqlite
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.workspace.git import GitWorkspace


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return result.stdout


def cli(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-m", "agentnexus.interfaces.cli", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if check:
        assert result.returncode == 0, result.stderr
    return result


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "Hedef Çalışma Alanı"
    path.mkdir()
    git(path, "init", "--quiet")
    (path / "README.md").write_text("Initial content\n", encoding="utf-8")
    git(path, "add", "README.md")
    git(
        path,
        "-c", "user.name=AgentNexus Test",
        "-c", "user.email=agentnexus@example.invalid",
        "-c", "commit.gpgsign=false",
        "commit", "--quiet", "-m", "Initial commit",
    )
    return path


def test_init_preserves_existing_context_and_tracks_config(repo: Path) -> None:
    original = b"# Existing user instructions\r\n"
    (repo / "AGENTS.md").write_bytes(original)
    child = repo / "nested folder"
    child.mkdir()

    cli(child, "init")
    second = cli(repo, "init", "--workspace", str(child))

    assert (repo / "AGENTS.md").read_bytes() == original
    assert "0 new context and configuration files" in second.stdout
    assert (repo / ".agentnexus" / "skills").is_dir()
    assert git(repo, "check-ignore", ".agentnexus/state.sqlite").strip() == ".agentnexus/state.sqlite"
    trackable = git(repo, "ls-files", "--others", "--exclude-standard")
    assert ".agentnexus/agents/reviewer.yaml" in trackable
    assert ".agentnexus/providers.yaml" in trackable
    assert "state.sqlite" not in trackable


def test_offline_run_and_checkpoint_survive_process_exit(repo: Path) -> None:
    cli(repo, "init")
    (repo / "draft with spaces.txt").write_text("Uncommitted work", encoding="utf-8")

    record = json.loads(cli(repo, "run", "Geliştirme isteğini incele").stdout)
    checkpoint = record["checkpoint"]
    assert record["task"]["status"] == "waiting_for_approval"
    assert record["task"]["remaining_steps"] == []
    assert record["transitions"] == ["pending", "in_progress", "waiting_for_approval"]
    assert record["run"]["provider_id"] == "fake"
    assert checkpoint["head"] == git(repo, "rev-parse", "HEAD").strip()
    assert "draft with spaces.txt" in checkpoint["changed_paths"]
    assert "draft with spaces.txt" in checkpoint["fingerprint"]["files"]
    assert ".agentnexus/state.sqlite" not in checkpoint["changed_paths"]

    read_checkpoint = """
from pathlib import Path
import sys
from agentnexus.memory.sqlite import SqliteRunStore

record = SqliteRunStore(Path('.agentnexus/state.sqlite')).load_run(sys.argv[1])
print(record.model_dump_json())
"""
    persisted = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-c", read_checkpoint, record["run"]["id"]],
        cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True,
    )
    assert json.loads(persisted.stdout) == record


def test_fingerprint_changes_when_file_content_changes_at_same_head(repo: Path) -> None:
    cli(repo, "init")
    path = repo / "README.md"
    path.write_text("First change", encoding="utf-8")
    first = json.loads(cli(repo, "run", "Inspect workspace").stdout)
    repeated = json.loads(cli(repo, "run", "Inspect workspace").stdout)
    path.write_text("Second change", encoding="utf-8")
    second = json.loads(cli(repo, "run", "Inspect workspace").stdout)

    assert first["run"]["result"] == repeated["run"]["result"] == second["run"]["result"]
    before = first["checkpoint"]["fingerprint"]
    after = second["checkpoint"]["fingerprint"]
    assert before == repeated["checkpoint"]["fingerprint"]
    assert before["head"] == after["head"]
    assert before["digest"] != after["digest"]
    assert before["files"]["README.md"] != after["files"]["README.md"]


def test_concurrent_init_can_share_one_database(repo: Path) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(cli, repo, "init") for _ in range(2)]
        for result in pending:
            result.result()

    result = json.loads(cli(repo, "run", "Inspect workspace").stdout)
    assert result["task"]["status"] == "waiting_for_approval"


def test_run_requires_initialized_workspace(repo: Path) -> None:
    result = cli(repo, "run", "Inspect workspace", check=False)
    assert result.returncode == 1
    assert "agentnexus init" in result.stderr
    assert not (repo / ".agentnexus").exists()


def test_init_accepts_empty_repository_and_run_explains_missing_head(tmp_path: Path) -> None:
    git(tmp_path, "init", "--quiet")
    cli(tmp_path, "init")
    result = cli(tmp_path, "run", "Inspect workspace", check=False)
    assert result.returncode == 1
    assert "valid Git HEAD" in result.stderr


def test_wrong_provider_step_retains_remaining_work(repo: Path) -> None:
    class WrongStepProvider:
        id = "wrong-step"

        def complete(self, goal: str, step: str) -> StepResult:
            return StepResult(step="unrelated", summary="Wrong step")

    cli(repo, "init")
    store = SqliteRunStore(repo / ".agentnexus" / "state.sqlite")
    record = run_goal("Inspect workspace", GitWorkspace.discover(repo), WrongStepProvider(), store)

    assert record.task.status == TaskStatus.failed
    assert record.run.result is None
    assert "unexpected step" in record.run.error
    assert record.task.remaining_steps == record.checkpoint.remaining_steps == ["analyze_goal"]
    assert store.load_run(record.run.id) == record


def test_failed_checkpoint_insert_rolls_back_entire_run(repo: Path) -> None:
    cli(repo, "init")
    record = RunRecord.model_validate_json(cli(repo, "run", "Inspect workspace").stdout)
    store = SqliteRunStore(repo / ".agentnexus" / "state.sqlite")
    task_id = uuid4().hex
    run_id = uuid4().hex
    duplicate_checkpoint = RunRecord(
        task=record.task.model_copy(update={"id": task_id}),
        run=record.run.model_copy(update={"id": run_id, "task_id": task_id}),
        transitions=record.transitions,
        checkpoint=record.checkpoint.model_copy(update={"task_id": task_id}),
    )

    with pytest.raises(IntegrityError):
        store.save_run(duplicate_checkpoint)

    with store.engine.connect() as connection:
        counts = connection.exec_driver_sql("""
            SELECT (SELECT count(*) FROM tasks), (SELECT count(*) FROM runs),
                   (SELECT count(*) FROM events), (SELECT count(*) FROM checkpoints)
        """).one()
    assert tuple(counts) == (1, 1, len(record.transitions), 2)


@pytest.mark.parametrize("status", [TaskStatus.in_progress, TaskStatus.reviewing])
def test_only_waiting_task_can_be_completed(status: TaskStatus) -> None:
    with pytest.raises(InvalidTransition):
        transition(status, TaskStatus.completed)
    assert transition(TaskStatus.waiting_for_approval, TaskStatus.completed) == TaskStatus.completed


@pytest.mark.parametrize(("passes", "creates_file"), [(True, False), (False, False), (True, True)])
def test_cli_persists_real_pytest_output_and_projects_handoff(repo: Path, passes: bool, creates_file: bool) -> None:
    cli(repo, "init")
    target = repo / ".agentnexus"
    test_command = [sys.executable, "-B", "-X", "utf8", "-m", "pytest", "-q", "-s", "-p",
                    "no:cacheprovider", "test_target.py"]
    (target / "config.toml").write_text(f"[tests]\ncommand = {json.dumps(test_command)}\n", encoding="utf-8")
    manual_handoff = b"# Existing handoff\r\nKeep these notes.\r\n"
    if not passes:
        (repo / "HANDOFF.md").write_bytes(manual_handoff)
    # A stable pre-existing artifact and a newly created artifact exercise both evidence outcomes.
    if not creates_file:
        (repo / "actual-test-created.txt").write_text("Ran here", encoding="utf-8")
    (repo / "test_target.py").write_text(f"""
from pathlib import Path
import sqlite3
import sys

def test_target():
    with sqlite3.connect('.agentnexus/state.sqlite') as connection:
        assert connection.execute('SELECT COUNT(*) FROM checkpoints').fetchone() == (2,)
        assert connection.execute('SELECT name FROM tool_invocations').fetchone() == ('run_tests',)
    Path('actual-test-created.txt').write_text('Ran here', encoding='utf-8')
    print('Actual pytest stdout')
    print('Actual pytest stderr', file=sys.stderr)
    assert {passes}
""", encoding="utf-8")

    result = cli(repo, "run", "Verify the target", check=False)
    assert result.returncode == (0 if passes and not creates_file else 1), result.stderr
    record = RunRecord.model_validate_json(result.stdout)
    expected_status = TaskStatus.waiting_for_approval if passes and not creates_file else TaskStatus.failed
    assert record.task.status == expected_status
    assert record.checkpoint.remaining_steps == ([] if passes and not creates_file else ["run_tests"])
    assert "actual-test-created.txt" in record.checkpoint.changed_paths
    assert record.test_run is not None
    assert record.test_run.exit_code == (0 if passes else 1)
    assert "Actual pytest stdout" in record.test_run.stdout
    assert "Actual pytest stderr" in record.test_run.stderr

    store = SqliteRunStore(target / "state.sqlite")
    assert store.load_run(record.run.id) == record
    with store.engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM checkpoints").scalar_one() == 3

    report = repo / "HANDOFF.md" if passes else target / "HANDOFF.md"
    if not passes:
        assert (repo / "HANDOFF.md").read_bytes() == manual_handoff
    handoff = report.read_text(encoding="utf-8")
    assert record.checkpoint.id in handoff
    assert record.checkpoint.head in handoff
    assert expected_status.value in handoff
    assert "Actual pytest stdout" in handoff
    assert "Actual pytest stderr" in handoff


def test_gateway_applies_permissions_before_touching_workspace(repo: Path) -> None:
    workspace = GitWorkspace.discover(repo)
    executable = (sys.executable, "-c", "raise SystemExit('unexpected subprocess')")
    attempt = RecordedTest(id="test", command=list(executable), started_at=datetime.now(UTC))
    reviewer = ToolGateway(workspace, "reviewer", writable_paths=("README.md",), test_command=executable)
    assert reviewer.read_text("README.md") == "Initial content\n"
    assert reviewer.report("Review complete") == "Review complete"
    with pytest.raises(ToolDenied, match="write_text"):
        reviewer.write_text("README.md", "Changed")
    with pytest.raises(ToolDenied, match="run_tests"):
        reviewer.run_tests(attempt, 1)

    writer = ToolGateway(workspace, "backend", writable_paths=("generated/result.txt", "HANDOFF.md"))
    with pytest.raises(ToolDenied):
        writer.write_text("HANDOFF.md", "Changed")
    with pytest.raises(ToolDenied):
        writer.write_text("unassigned.txt", "Changed")
    with pytest.raises(ToolDenied):
        reviewer.read_text("../outside.txt")
    writer.write_text("generated/result.txt", "Authorized")
    assert (repo / "generated" / "result.txt").read_text(encoding="utf-8") == "Authorized"


def test_test_timeout_captures_output_and_terminates_child(repo: Path) -> None:
    command_line = (sys.executable, "-u", "-c", "import time; print('started'); time.sleep(20)")
    tool = ToolGateway(GitWorkspace.discover(repo), "harness", test_command=command_line)
    attempt = RecordedTest(id="test", command=list(command_line), started_at=datetime.now(UTC))

    result = tool.run_tests(attempt, 1)
    assert result.timed_out
    assert result.exit_code is None
    assert result.finished_at is not None
    assert "started" in result.stdout
    assert (result.finished_at - attempt.started_at).total_seconds() < 15


def test_cli_rejects_a_shell_command_string_before_saving_a_run(repo: Path) -> None:
    cli(repo, "init")
    state = repo / ".agentnexus"
    (state / "config.toml").write_text('[tests]\ncommand = "python -m pytest"\n', encoding="utf-8")
    result = cli(repo, "run", "Verify configuration", check=False)
    assert result.returncode == 1
    assert "Invalid .agentnexus/config.toml" in result.stderr
    with SqliteRunStore(state / "state.sqlite").engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM runs").scalar_one() == 0


@pytest.mark.parametrize(("attempt_limit", "token_limit", "error", "attempts", "usage"), [
    (2, 8, None, 2, 8),
    (1, 8, "Invalid provider output", 1, 3),
    (2, 3, "Token budget exhausted", 1, 3),
    (2, 7, "exceeded the token budget", 2, 8),
])
def test_budget_enforces_retry_and_token_limits(attempt_limit, token_limit, error, attempts, usage) -> None:
    class Provider:
        id = "test"

        def __init__(self) -> None:
            self.responses = iter([ModelReply(output={}, tokens_used=3),
                                   ModelReply(output={"step": "step", "summary": "Valid"}, tokens_used=5)])

        def complete(self, goal: str, step: str) -> ModelReply:
            return next(self.responses)

    budget = BudgetGuard(RunLimits(max_attempts=attempt_limit, max_tokens=token_limit))
    if error is None:
        assert budget.complete(Provider(), "Goal", "step").summary == "Valid"
    else:
        with pytest.raises(AgentNexusError, match=error):
            budget.complete(Provider(), "Goal", "step")
    assert budget.attempts == attempts
    assert budget.tokens_used == usage


def test_phase_one_database_is_upgraded_on_run_without_losing_checkpoint(repo: Path) -> None:
    state = repo / ".agentnexus"
    state.mkdir()
    store = SqliteRunStore(state / "state.sqlite")
    head = git(repo, "rev-parse", "HEAD").strip()
    task = {"id": "old-task", "goal": "Previous run", "status": "waiting_for_approval", "remaining_steps": []}
    old_run = {"id": "old-run", "task_id": "old-task", "provider_id": "fake",
               "started_at": "2026-12-13T00:00:00Z", "finished_at": "2026-12-13T00:00:01Z"}
    old_checkpoint = {"id": "old-checkpoint", "task_id": "old-task", "head": head, "remaining_steps": [],
                      "changed_paths": [], "fingerprint": {"head": head, "files": {}, "digest": "legacy"}}
    with store.engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        config = Config()
        config.set_main_option("script_location", Path(sqlite.__file__).with_name("migrations").as_posix())
        config.attributes["connection"] = connection
        command.upgrade(config, "0001_kernel")
        connection.exec_driver_sql("INSERT INTO tasks VALUES (?, ?)", ("old-task", json.dumps(task)))
        connection.exec_driver_sql("INSERT INTO runs VALUES (?, ?, ?)", ("old-run", "old-task", json.dumps(old_run)))
        connection.exec_driver_sql("INSERT INTO events VALUES (?, ?, ?)", ("old-run", 0, "waiting_for_approval"))
        connection.exec_driver_sql("INSERT INTO checkpoints VALUES (?, ?, ?)",
                                   ("old-checkpoint", "old-run", json.dumps(old_checkpoint)))

    current = RunRecord.model_validate_json(cli(repo, "run", "New task").stdout)
    assert store.load_run(current.run.id) == current
    persisted = store.load_run("old-run")
    assert persisted is not None
    assert persisted.task.goal == "Previous run"
    assert persisted.checkpoint.id == "old-checkpoint"
    assert persisted.test_run is None
