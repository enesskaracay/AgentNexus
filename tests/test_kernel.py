from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from agentnexus.application.run import run_goal
from agentnexus.domain.errors import InvalidTransition
from agentnexus.domain.models import RunRecord, StepResult, TaskStatus
from agentnexus.domain.transitions import transition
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
    assert tuple(counts) == (1, 1, len(record.transitions), 1)


@pytest.mark.parametrize("status", [TaskStatus.in_progress, TaskStatus.reviewing])
def test_only_waiting_task_can_be_completed(status: TaskStatus) -> None:
    with pytest.raises(InvalidTransition):
        transition(status, TaskStatus.completed)
    assert transition(TaskStatus.waiting_for_approval, TaskStatus.completed) == TaskStatus.completed
