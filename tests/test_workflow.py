import json
from pathlib import Path
from shutil import copyfile, copytree, ignore_patterns
from subprocess import run
import sys

import pytest
from typer.testing import CliRunner
import yaml

from agentnexus.application.run import run_goal
from agentnexus.domain.models import RunRecord, TaskStatus, WorkflowTaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.interfaces.cli import app
from agentnexus.memory.markdown import write_handoff
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.fake import FakeProvider
from agentnexus.workspace.git import GitWorkspace
from test_kernel import repo


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    fixture = Path(__file__).resolve().parents[1] / "examples" / "taskflow"
    target = tmp_path / "TaskFlow copy"
    copytree(fixture, target, ignore=ignore_patterns("__pycache__", ".pytest_cache"))
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    (target / ".agentnexus" / "config.toml").write_text(
        f"[tests]\ncommand = {json.dumps(command)}\n", encoding="utf-8"
    )
    run(["git", "init", "--quiet"], cwd=target, check=True)
    run(["git", "-c", "core.safecrlf=false", "add", "--all"], cwd=target, check=True)
    run([
        "git", "-c", "user.name=AgentNexus Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Add fixture",
    ], cwd=target, check=True)
    initialized = CliRunner().invoke(app, ["init", "--workspace", str(target)])
    assert initialized.exit_code == 0, initialized.output
    return target


def test_priority_workflow_runs_dependency_order_and_persists_results(demo: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["run", "Görevlere öncelik ekle", "--workspace", str(demo)])
    assert result.exit_code == 0, result.output
    record = RunRecord.model_validate_json(result.stdout)
    assert record.task.status == TaskStatus.waiting_for_approval
    assert record.transitions == [
        TaskStatus.pending, TaskStatus.in_progress, TaskStatus.reviewing, TaskStatus.waiting_for_approval,
    ]
    assert record.test_run is not None and record.test_run.exit_code == 0
    assert "5 passed" in record.test_run.stdout
    assert record.run.tokens_used == 0
    assert record.run.workflow is not None
    plan = record.run.workflow
    assert plan.orchestrator == "orchestrator"
    assert [task.actor for task in plan.tasks] == ["backend", "qa", "harness", "reviewer"]
    assert all(task.status == WorkflowTaskStatus.completed for task in plan.tasks)
    assert plan.tasks[-1].depends_on == ["verify-priority"]
    assert plan.tasks[-1].summary and "Verified 2 review check(s)" in plan.tasks[-1].summary

    source = demo / "taskflow" / "api.py"
    test = demo / "tests" / "test_priority.py"
    assert 'priority: str = "normal"' in source.read_text(encoding="utf-8")
    assert "test_rejects_unknown_priorities" in test.read_text(encoding="utf-8")
    handoff = (demo / "HANDOFF.md").read_text(encoding="utf-8")
    assert "Verified 2 review check(s)" in handoff
    assert record.checkpoint.id in handoff
    assert SqliteRunStore(demo / ".agentnexus" / "state.sqlite").load_run(record.run.id) == record

    changes = source.read_bytes(), test.read_bytes()
    repeated = runner.invoke(app, ["run", "Repeat priority", "--workflow", "task-priority", "--workspace", str(demo)])
    assert repeated.exit_code == 0, repeated.output
    assert (source.read_bytes(), test.read_bytes()) == changes


def test_new_manifest_can_handle_readme_without_other_roles_or_tests(demo: Path) -> None:
    config = demo / ".agentnexus"
    (config / "agents" / "release_writer.yaml").write_text(
        "id: release_writer\npermissions: [read, report, write]\nskills: [readme-usage]\n", encoding="utf-8"
    )
    recipe = config / "workflows" / "readme.yaml"
    recipe.write_text(recipe.read_text(encoding="utf-8").replace("agent: documentation", "agent: release_writer"),
                      encoding="utf-8")
    runner = CliRunner()
    listed = runner.invoke(app, ["agents", "list", "--workspace", str(demo)])
    assert listed.exit_code == 0, listed.output
    assert {"id": "release_writer", "permissions": ["read", "report", "write"],
            "skills": ["readme-usage"]} in json.loads(listed.stdout)

    source = demo / "taskflow" / "api.py"
    original = source.read_bytes()
    result = runner.invoke(app, ["run", "Sadece README", "--workspace", str(demo)])
    assert result.exit_code == 0, result.output
    record = RunRecord.model_validate_json(result.stdout)
    assert record.run.workflow is not None
    assert record.run.workflow.orchestrator == "orchestrator"
    assert [task.actor for task in record.run.workflow.tasks] == ["release_writer"]
    assert record.test_run is None
    assert source.read_bytes() == original
    assert not (demo / "tests" / "test_priority.py").exists()
    assert "Call `create_task(title)`" in (demo / "README.md").read_text(encoding="utf-8")


def test_documentation_skill_only_updates_readme_and_can_repeat(demo: Path) -> None:
    runner = CliRunner()
    readme = demo / "README.md"
    original = readme.read_text(encoding="utf-8").replace("\n", "\r\n").encode()
    readme.write_bytes(original)
    workspace = GitWorkspace.discover(demo)
    before = workspace.capture()[0]
    result = runner.invoke(app, ["run", "Sadece README", "--workspace", str(demo)])
    assert result.exit_code == 0, result.output
    record = RunRecord.model_validate_json(result.stdout)
    assert record.task.status == TaskStatus.waiting_for_approval and record.test_run is None
    step, = record.run.workflow.tasks
    assert (step.actor, step.skill, step.status) == ("documentation", "readme-usage", WorkflowTaskStatus.completed)
    assert record.task.completed_steps == [step.id] and not record.task.remaining_steps
    after = workspace.capture()[0]
    assert after.head == before.head and after.index_digest == before.index_digest
    assert {p for p in before.files.keys() | after.files.keys() if before.files.get(p) != after.files.get(p)} == {"README.md"}
    updated = readme.read_bytes()
    assert updated.startswith(original + b"\r\n## Usage\r\n\r\n")
    assert b'create_task("Write release notes")' in updated
    assert "Skill `readme-usage`" in (demo / "HANDOFF.md").read_text(encoding="utf-8")

    repeated = runner.invoke(app, ["run", "Update README only", "--workspace", str(demo)])
    assert repeated.exit_code == 0, repeated.output
    assert readme.read_bytes() == updated


def test_skill_can_be_copied_to_another_target_repository(repo: Path) -> None:
    runner = CliRunner()
    initialized = runner.invoke(app, ["init", "--workspace", str(repo)])
    assert initialized.exit_code == 0, initialized.output
    source = Path(__file__).resolve().parents[1] / "examples/taskflow/.agentnexus"
    config = repo / ".agentnexus"
    copyfile(source / "agents/documentation.yaml", config / "agents/documentation.yaml")
    copyfile(source / "skills/readme-usage.yaml", config / "skills/readme-usage.yaml")
    (config / "workflows").mkdir(exist_ok=True)
    (config / "workflows/usage.yaml").write_text("""
id: usage
steps:
  - id: add-project-usage
    kind: skill
    agent: documentation
    skill: readme-usage
    writable_paths: [README.md]
    content: Run `example --help` to list options.
""", encoding="utf-8")
    result = runner.invoke(app, ["run", "Document this project", "--workflow", "usage", "--workspace", str(repo)])
    assert result.exit_code == 0, result.output
    assert (repo / "README.md").read_text(encoding="utf-8") == (
        "Initial content\n\n## Usage\n\nRun `example --help` to list options.\n"
    )


@pytest.mark.parametrize(("problem", "message"), [
    ("role", "is not assigned skill 'readme-usage'"),
    ("file", "Missing skill 'readme-usage'"),
    ("path", "outside its assigned paths"),
])
def test_readme_skill_needs_role_binding_definition_and_path_allowlist(demo: Path, problem: str, message: str) -> None:
    config = demo / ".agentnexus"
    if problem == "role":
        (config / "agents/documentation.yaml").write_text("id: documentation\npermissions: [read, report, write]\n", encoding="utf-8")
    elif problem == "file":
        (config / "skills/readme-usage.yaml").unlink()
    else:
        recipe = config / "workflows/readme.yaml"
        recipe.write_text(recipe.read_text(encoding="utf-8").replace("[README.md]", "[taskflow/api.py]"), encoding="utf-8")
    workspace = GitWorkspace.discover(demo)
    before = workspace.capture()[0]
    result = CliRunner().invoke(app, ["run", "Update README only", "--workspace", str(demo)])
    assert result.exit_code == 1 and message in result.stderr
    assert workspace.capture()[0] == before


@pytest.mark.parametrize(("problem", "message"), [
    ("cycle", "dependency cycle"),
    ("unassigned", "outside its assigned paths"),
    ("reviewer_write", "permissions exceed the allowed tools"),
])
def test_invalid_plan_is_rejected_before_file_changes(demo: Path, problem: str, message: str) -> None:
    config = demo / ".agentnexus"
    path = config / "workflows" / "task-priority.yaml"
    recipe = yaml.safe_load(path.read_text(encoding="utf-8"))
    edit = next(task for task in recipe["steps"] if task["id"] == "implement-priority")
    if problem == "cycle":
        edit["depends_on"] = ["review-priority"]
    elif problem == "unassigned":
        edit["writable_paths"] = ["README.md"]
    else:
        (config / "agents" / "reviewer.yaml").write_text("id: reviewer\npermissions: [read, write]\n", encoding="utf-8")
    path.write_text(yaml.safe_dump(recipe), encoding="utf-8")

    source = demo / "taskflow" / "api.py"
    original = source.read_bytes()
    result = CliRunner().invoke(app, ["run", "Add task priority", "--workspace", str(demo)])
    assert result.exit_code == 1
    assert message in result.stderr
    assert source.read_bytes() == original
    assert not (demo / "tests" / "test_priority.py").exists()


@pytest.mark.parametrize("failure", ["qa_conflict", "pytest", "review"])
def test_workflow_checkpoints_failure_and_skips_dependents(demo: Path, failure: str) -> None:
    priority_tests = demo / "tests" / "test_priority.py"
    if failure == "qa_conflict":
        priority_tests.write_bytes(b"# Existing user tests\r\n")
        expected = ["completed", "failed", "pending", "pending"]
    elif failure == "pytest":
        (demo / "tests" / "test_failure.py").write_text("def test_failure():\n    assert False\n", encoding="utf-8")
        expected = ["completed", "completed", "failed", "pending"]
    else:
        path = demo / ".agentnexus" / "workflows" / "task-priority.yaml"
        recipe = yaml.safe_load(path.read_text(encoding="utf-8"))
        recipe["steps"][0]["checks"][0]["contains"] = "Unmet reviewer check"
        path.write_text(yaml.safe_dump(recipe), encoding="utf-8")
        expected = ["completed", "completed", "completed", "failed"]

    result = CliRunner().invoke(app, ["run", "Add task priority", "--workspace", str(demo)])
    assert result.exit_code == 1, result.output
    record = RunRecord.model_validate_json(result.stdout)
    assert record.task.status == TaskStatus.failed
    assert record.run.workflow is not None
    assert [task.status.value for task in record.run.workflow.tasks] == expected
    assert record.checkpoint.remaining_steps == [
        task.id for task in record.run.workflow.tasks if task.status != WorkflowTaskStatus.completed
    ]
    assert "taskflow/api.py" in record.checkpoint.changed_paths
    if failure == "qa_conflict":
        assert priority_tests.read_bytes() == b"# Existing user tests\r\n"
        assert record.test_run is None
    else:
        assert record.test_run is not None and record.test_run.exit_code == (1 if failure == "pytest" else 0)
    assert SqliteRunStore(demo / ".agentnexus" / "state.sqlite").load_run(record.run.id) == record


def test_interrupt_between_roles_preserves_latest_checkpoint_and_handoff(demo: Path) -> None:
    target = GitWorkspace.discover(demo)
    store = SqliteRunStore(demo / ".agentnexus" / "state.sqlite")
    workflow = load_workflow(target, "Add task priority", None, has_test_command=True)
    assert workflow is not None
    tests = ToolGateway(target, "harness", test_command=(sys.executable, "-m", "pytest"))
    interrupted: RunRecord | None = None

    def publish_checkpoint() -> None:
        nonlocal interrupted
        with store.latest_for_projection() as record:
            assert record is not None
            write_handoff(target, record)
            if record.task.completed_steps == ["implement-priority"]:
                interrupted = record
        if interrupted is not None:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_goal("Add task priority", target, FakeProvider(), store, tests=tests,
                 workflow=workflow, on_checkpoint=publish_checkpoint)

    assert interrupted is not None
    assert interrupted.task.status == TaskStatus.in_progress
    assert interrupted.checkpoint.remaining_steps == ["add-priority-tests", "verify-priority", "review-priority"]
    assert not (demo / "tests" / "test_priority.py").exists()
    assert store.load_run(interrupted.run.id) == interrupted
    handoff = (demo / "HANDOFF.md").read_text(encoding="utf-8")
    assert interrupted.checkpoint.id in handoff
    assert "Updated taskflow/api.py." in handoff


def test_file_changed_after_import_invalidates_passing_tests(demo: Path) -> None:
    # Collection imports the old code. A separate test process changes the
    # file only after that import, so no timing assumption is needed.
    (demo / "tests/test_external_edit.py").write_text(
        """from pathlib import Path
from taskflow.api import create_task

def test_loaded_version():
    source = Path("taskflow/api.py")
    source.write_text(source.read_text().replace('"open"', '"closed"'))
    assert create_task("example")["status"] == "open"
""",
        encoding="utf-8",
    )
    runner = CliRunner()
    args = ["--workspace", str(demo)]
    result = runner.invoke(app, ["run", "Add task priority", "--workflow", "task-priority", *args])
    record = RunRecord.model_validate_json(result.stdout)
    assert record.test_run.exit_code == 0 and "6 passed" in record.test_run.stdout
    assert '"closed"' in (demo / "taskflow/api.py").read_text()
    assert not json.loads(runner.invoke(app, ["review", *args]).stdout)["approval_current"]
    assert runner.invoke(app, ["approve", *args]).exit_code != 0
    assert record.task.status == TaskStatus.failed
