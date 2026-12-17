import json
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest
from typer.testing import CliRunner
import yaml

from agentnexus.application.run import run_goal
from agentnexus.coding_tools import codex
from agentnexus.domain.models import RunRecord, TaskStatus
from agentnexus.harness.tools import ToolGateway
from agentnexus.interfaces.cli import app
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.orchestration.workflow import load_workflow
from agentnexus.providers.fake import FakeProvider
from agentnexus.workspace.config import load_config
from agentnexus.workspace.git import GitWorkspace
from test_provider import Reply, compatible_server, message, profile, workspace
from test_workflow import demo


def cli(root: Path, *args: str):
    return CliRunner().invoke(app, [*args, "--workspace", str(root)])


def get_record(result) -> RunRecord:
    assert result.stdout, result.output
    return RunRecord.model_validate_json(result.stdout)


def test_cooperative_pause_resumes_with_the_captured_model_reply(workspace: Path) -> None:
    got_request = Event()
    release = Event()

    def on_request() -> None:
        got_request.set()
        release.wait(timeout=15)

    content = json.dumps({"step": "analyze_goal", "summary": "The completed model reply."})
    reply = Reply(message(content, usage={"total_tokens": 9}))
    with compatible_server([reply], on_request) as server:
        profile(workspace, server)
        command = [sys.executable, "-B", "-m", "agentnexus.interfaces.cli", "run", "Pause at checkpoint",
                   "--workspace", str(workspace), "--provider", "local"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8") as run:
            try:
                assert got_request.wait(timeout=15)
                paused = cli(workspace, "pause")
                assert paused.exit_code == 0, paused.output
                assert json.loads(paused.stdout)["pause_requested"] is True
            finally:
                release.set()
            stdout, stderr = run.communicate(timeout=15)
            assert run.returncode == 0, stderr
        stopped = RunRecord.model_validate_json(stdout)
        assert stopped.task.status == TaskStatus.paused
        assert stopped.run.result is not None
        result = cli(workspace, "resume", stopped.run.id)
        assert result.exit_code == 0, result.output
        resumed = get_record(result)
        assert resumed.run.id == stopped.run.id
        assert resumed.task.id == stopped.task.id
        assert resumed.task.status == TaskStatus.waiting_for_approval
        assert resumed.run.tokens_used == 9
        assert len(resumed.provider_attempts) == 1
        assert len(server.requests) == 1


def test_handoff_records_external_edit_and_keeps_completed_work(demo: Path) -> None:
    target = GitWorkspace.discover(demo)
    store = SqliteRunStore(demo / ".agentnexus" / "state.sqlite")
    workflow = load_workflow(target, "Add task priority", None, has_test_command=True)
    command = tuple(load_config(target).tests.command)

    def interrupt() -> None:
        latest = store.load_run()
        if latest.task.completed_steps == ["implement-priority"]:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_goal("Add task priority", target, FakeProvider(), store, workflow=workflow,
                 tests=ToolGateway(target, "harness", test_command=command), on_checkpoint=interrupt)
    original = store.load_run()
    source = demo / "taskflow" / "api.py"
    source.write_text(source.read_text(encoding="utf-8") + "\n# External edit\n", encoding="utf-8")
    before = source.read_bytes()
    paused = cli(demo, "pause", original.run.id)
    assert get_record(paused).task.status == TaskStatus.paused

    handoff = cli(demo, "handoff", original.run.id)
    payload = json.loads(handoff.stdout)
    package = payload["package"]
    assert package["completed_steps"] == ["implement-priority"]
    assert package["remaining_steps"][0] == "add-priority-tests"
    assert package["external_delta"]["changes"][0]["path"] == "taskflow/api.py"
    assert "Read" in payload["prompt"] or "read" in payload["prompt"]
    assert package["id"] == json.loads(cli(demo, "handoff", original.run.id).stdout)["package"]["id"]

    resumed = cli(demo, "resume", original.run.id)
    assert resumed.exit_code == 0, resumed.output
    record = get_record(resumed)
    assert record.run.id == original.run.id
    assert record.run.attempts == original.run.attempts
    assert "5 passed" in record.test_run.stdout
    assert record.run.external_delta.changes[0].path == "taskflow/api.py"
    assert source.read_bytes() == before


def test_quota_uses_next_ready_provider_with_cumulative_tokens(workspace: Path) -> None:
    quota = Reply({"error": {"code": "insufficient_quota"}, "usage": {"total_tokens": 4}}, status=429)
    valid = Reply(message(json.dumps({"step": "analyze_goal", "summary": "Continued on the next provider."}),
                          usage={"total_tokens": 5}))
    with compatible_server([quota]) as first, compatible_server([valid]) as second:
        state = workspace / ".agentnexus"
        (state / "config.toml").write_text("[budget]\nmax_tokens = 9\n", encoding="utf-8")
        (state / "providers.yaml").write_text(yaml.safe_dump({"providers": [
            {"id": "first", "kind": "openai_compatible", "base_url": first.base_url, "model": "local"},
            {"id": "missing_key", "kind": "openai_compatible", "base_url": first.base_url, "model": "local",
             "api_key_env": "AGENTNEXUS_TEST_INTENTIONALLY_UNSET"},
            {"id": "second", "kind": "openai_compatible", "base_url": second.base_url, "model": "local"},
        ]}), encoding="utf-8")
        result = cli(workspace, "run", "Continue after quota", "--provider", "first")

    assert result.exit_code == 0, result.output
    record = get_record(result)
    assert record.run.provider_id == "second"
    assert record.run.tokens_used == 9
    assert [attempt.provider_id for attempt in record.provider_attempts] == ["first", "second"]
    assert len(first.requests) == len(second.requests) == 1
    assert second.requests[0][2]["max_completion_tokens"] == 5
    assert len(json.loads(cli(workspace, "history").stdout)) == 1


def test_manual_package_preserves_custom_handoff_and_can_switch_provider(workspace: Path) -> None:
    custom = workspace / "HANDOFF.md"
    custom.write_bytes(b"# Personal notes\r\n")
    quota = Reply({"error": {"code": "insufficient_quota"}}, status=429)
    with compatible_server([quota]) as server:
        profile(workspace, server)
        failed = cli(workspace, "run", "Manual package", "--provider", "local")
        record = get_record(failed)
        assert record.task.status == TaskStatus.handoff_required
        bundle = workspace / ".agentnexus" / "HANDOFF.md"
        assert "Copyable continuation prompt" in bundle.read_text(encoding="utf-8")
        assert custom.read_bytes() == b"# Personal notes\r\n"
        assert cli(workspace, "switch-provider", "fake", record.run.id).exit_code == 0
        resumed = cli(workspace, "resume", record.run.id)
        assert resumed.exit_code == 0, resumed.output
    assert len(server.requests) == 1
    resumed_record = get_record(resumed)
    assert resumed_record.run.id == record.run.id
    assert resumed_record.run.provider_id == "fake"
    assert [item.provider_id for item in resumed_record.provider_attempts] == ["local", "fake"]


def test_approval_noop_and_changed_tree_revalidation_keep_test_history(demo: Path) -> None:
    initial = get_record(cli(demo, "run", "Add task priority"))
    run_id = initial.run.id
    approved = get_record(cli(demo, "approve", run_id))
    assert approved.task.status == TaskStatus.completed
    assert approved.run.approved_at is not None
    assert get_record(cli(demo, "resume", run_id)) == approved

    source = demo / "taskflow" / "api.py"
    source.write_text(source.read_text(encoding="utf-8") + "\n# User comment\n", encoding="utf-8")
    before = source.read_bytes()
    review = json.loads(cli(demo, "review", run_id).stdout)
    assert not review["approval_current"]
    assert "taskflow/api.py" in review["diff_summary"]
    assert review["delta"]["changes"][0]["path"] == "taskflow/api.py"
    denied = cli(demo, "approve", run_id)
    assert denied.exit_code == 1 and "revalidate" in denied.stderr
    revalidated = get_record(cli(demo, "resume", run_id))
    assert source.read_bytes() == before
    assert revalidated.task.status == TaskStatus.waiting_for_approval
    assert revalidated.run.attempts == initial.run.attempts
    assert revalidated.test_run.id != initial.test_run.id
    store = SqliteRunStore(demo / ".agentnexus" / "state.sqlite")
    with store.engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM test_runs").scalar_one() == 2


def test_codex_uses_fresh_assessment_and_records_cache_with_the_checkpoint(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    new_session = "0199a213-81c0-7800-8aa1-bbab2a035a54"
    calls = []
    monkeypatch.setattr(codex, "which", lambda _: sys.executable)
    monkeypatch.setattr(codex.CodexCli, "_probe", lambda *args: subprocess.CompletedProcess(
        [], 0, stdout="--json --output-schema --ignore-user-config --skip-git-repo-check --config --disable",
    ))
    stub = tmp_path / "codex_stub.py"
    stub.write_text(f"""
import json
from pathlib import Path
import sys

attempt, target, *args = sys.argv[1:]
assert args[:5] == ['--sandbox', 'read-only', '--ask-for-approval', 'never', 'exec']
assert args[-1] == '-'
assert 'resume' not in args and '--skip-git-repo-check' in args
assert not Path.cwd().is_relative_to(Path(target))
assert not (Path.cwd() / 'AGENTS.md').exists()
assert 'shell_tool' in args and 'project_doc_max_bytes=0' in args
context = json.loads(sys.stdin.buffer.read())
assert 'dirty_paths' not in context and 'base_head' not in context
schema = json.loads(Path(args[args.index('--output-schema') + 1]).read_text(encoding='utf-8'))
assert schema['additionalProperties'] is False
instruction = next(option.split('=', 1)[1] for option in args if option.startswith('model_instructions_file='))
assert 'Use no tools' in Path(json.loads(instruction)).read_text(encoding='utf-8')
if attempt == '1':
    print(json.dumps({{'type': 'thread.started', 'thread_id': '{session}'}}), flush=True)
    print(json.dumps({{'type': 'turn.failed', 'error': {{'message': 'quota exhausted'}}}}), flush=True)
    sys.exit(1)
assert context['remaining_steps']
print(json.dumps({{'type': 'thread.started', 'thread_id': '{new_session}'}}), flush=True)
final = Path(args[args.index('-o') + 1])
final.write_text(json.dumps({{'step': 'analyze_goal', 'summary': 'Codex continuation.'}}), encoding='utf-8')
print(json.dumps({{'type': 'turn.completed', 'usage': {{
    'input_tokens': 2, 'output_tokens': 3, 'cached_input_tokens': 1, 'cache_write_input_tokens': 1,
}}}}), flush=True)
""", encoding="utf-8")
    run_process = codex._run

    def execute(args, root, prompt, timeout):
        calls.append((args, prompt))
        return run_process([sys.executable, "-B", str(stub), str(len(calls)), str(workspace), *args[1:]], root, prompt, timeout)

    monkeypatch.setattr(codex, "_run", execute)
    (workspace / "AGENTS.md").write_text("Unexpected project instructions", encoding="utf-8")
    (workspace / ".agentnexus" / "providers.yaml").write_text("providers: [{id: codex, kind: codex}]\n", encoding="utf-8")
    started = get_record(cli(workspace, "run", "Continue this goal", "--provider", "codex"))
    assert started.task.status == TaskStatus.handoff_required
    assert started.provider_attempts[0].session_id == session
    resumed = get_record(cli(workspace, "resume", started.run.id, "--provider", "codex"))
    assert resumed.task.status == TaskStatus.waiting_for_approval
    assert resumed.run.tokens_used == 5
    assert resumed.provider_attempts[-1].session_id == new_session
    assert resumed.provider_attempts[-1].usage.cached_input_tokens == 1
    assert resumed.provider_attempts[-1].usage.cache_write_input_tokens == 1
    store = SqliteRunStore(workspace / ".agentnexus" / "state.sqlite")
    assert store.load_run(resumed.run.id).provider_attempts == resumed.provider_attempts
    assert len(calls) == 2
    assert calls[0][0][1:6] == list(codex.SAFE_FLAGS)
    assert "resume" not in calls[0][0]
    assert "resume" not in calls[1][0] and session not in calls[1][0]
    assert "remaining_steps" in calls[1][1]


def test_codex_rejects_tool_activity_with_a_completed_turn() -> None:
    result = codex.CodexResult(returncode=0, stdout="")
    events = [
        {"type": "item.started", "item": {"type": "command_execution"}},
        {"type": "turn.completed", "usage": {"input_tokens": 257, "cached_input_tokens": 128, "output_tokens": 3}},
    ]
    assert codex._failure_kind(result, events).value == "permission_denied"
    assert codex._usage(events).known_tokens == 260


def test_missing_codex_publishes_manual_package(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(codex, "which", lambda _: None)
    (workspace / ".agentnexus" / "providers.yaml").write_text("providers: [{id: codex, kind: codex}]\n", encoding="utf-8")
    record = get_record(cli(workspace, "run", "Continue this goal", "--provider", "codex"))
    assert record.task.status == TaskStatus.handoff_required
    assert "Copyable continuation prompt" in (workspace / "HANDOFF.md").read_text(encoding="utf-8")


def test_legacy_passing_test_requires_new_start_evidence(demo: Path) -> None:
    initial = get_record(cli(demo, "run", "Add task priority"))
    run_id = initial.run.id
    store = SqliteRunStore(demo / ".agentnexus/state.sqlite")
    with store.engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE test_runs SET data = json_remove(data, '$.started_digest') WHERE id = ?",
            (initial.test_run.id,),
        )
    assert not json.loads(cli(demo, "review", run_id).stdout)["approval_current"]
    assert cli(demo, "approve", run_id).exit_code == 1
    resumed = get_record(cli(demo, "resume", run_id))
    assert resumed.test_run.id != initial.test_run.id
    assert resumed.test_run.started_digest == resumed.test_run.verified_digest == resumed.checkpoint.fingerprint.digest
    assert get_record(cli(demo, "approve", run_id)).task.status == TaskStatus.completed
