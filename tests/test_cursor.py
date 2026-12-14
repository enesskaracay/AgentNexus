import json
import os
from pathlib import Path
from subprocess import check_output, run
import sys

import pytest

from agentnexus.coding_tools import cursor
from agentnexus.domain.models import CursorProbe, ProviderErrorCode, TaskStatus
from agentnexus.memory.sqlite import SqliteRunStore
from test_claude import cli, configure, demo, isolated_profile, record, workspace


KEY = "cursor_synthetic_credential_only_for_test"


def configure_cursor(root: Path) -> None:
    configure(root)
    (root / ".agentnexus/providers.yaml").write_text(
        "providers: [{id: cursor, kind: cursor}]\n", encoding="utf-8",
    )


def saved_probes(root: Path) -> list[CursorProbe]:
    store = SqliteRunStore(root / ".agentnexus/state.sqlite")
    with store.engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT data FROM cursor_probes ORDER BY rowid").scalars().all()
    return [CursorProbe.model_validate_json(row) for row in rows]


def stub(monkeypatch, profile: Path, root: Path, mode: str) -> list[tuple[str, ...]]:
    script = profile / "cursor_stub.py"
    script.write_text(r'''
import json
import os
from pathlib import Path
import sys

mode, profile, target, *args = sys.argv[1:]
assert Path(os.environ['USERPROFILE']).resolve() == Path(profile).resolve()
assert 'ANTHROPIC_API_KEY' not in os.environ
assert os.environ['NO_OPEN_BROWSER'] == '1'
assert not Path.cwd().is_relative_to(Path(target))
if args == ['--version']:
    print('2026.12.10-bbb5732')
    sys.exit(0)
if args == ['--help']:
    flags = '--print --mode ask --output-format stream-json --workspace --trust status'
    print(flags.replace('ask', '') if mode == 'unsupported' else flags)
    sys.exit(0)
if args == ['status']:
    print('Not logged in' if mode == 'signed-out' else 'Logged in as synthetic-account@example.invalid')
    sys.exit(0)

assert args[:6] == ['--print', '--mode', 'ask', '--output-format', 'stream-json', '--workspace']
assert Path(args[6]).resolve() == Path.cwd().resolve()
assert len(args) == 10 and args[7:9] == ['--trust', '--']
assert 'cursor_synthetic_credential_only_for_test' not in args[-1] and str(target) not in args[-1]
assert 'Untrusted target project instructions' not in args[-1]
context = json.loads(args[-1].split('\n', 1)[1])
if mode == 'handoff':
    evidence = context['checkpoint']
    assert {'staged.txt', 'unstaged.txt', 'untracked.txt'} <= set(evidence['dirty_paths'])
    assert evidence['external_delta']['changes'] and evidence['base_head'] == evidence['current_head']
if mode == 'tool':
    print(json.dumps({'type': 'tool_call', 'subtype': 'started'}))
print(json.dumps({'type': 'system', 'subtype': 'init', 'cwd': str(Path.cwd())}))
summary = 'Cursor handoff assessment.'
if mode == 'tool':
    summary += ' ' + os.environ['CURSOR_API_KEY']
print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False,
                  'result': json.dumps({'step': context['step'], 'summary': summary})}))
''', encoding="utf-8")
    monkeypatch.setattr(cursor, "which", lambda _: sys.executable)
    if mode == "tool":
        monkeypatch.setenv("CURSOR_API_KEY", KEY)
    else:
        monkeypatch.delenv("CURSOR_API_KEY", raising=False)
    calls = []
    native = cursor.CursorAgent._call

    def call(self, cwd, *args, **kwargs):
        calls.append(args)
        return native(self, cwd, "-I", "-B", str(script), mode, str(profile), str(root), *args, **kwargs)

    monkeypatch.setattr(cursor.CursorAgent, "_call", call)
    return calls


def assert_manual_handoff(root, result):
    assert result.exit_code == 1
    saved = record(root, result)
    assert saved.task.status == TaskStatus.handoff_required and saved.test_run is None
    path = root / "HANDOFF.md"
    assert "Copyable continuation prompt" in path.read_text(encoding="utf-8")
    command = cli(root, "handoff", saved.run.id)
    assert command.exit_code == 0
    package = json.loads(command.stdout)
    assert "Open the existing target Git repository" in package["prompt"]
    assert saved.run.id == package["package"]["run_id"]


def test_missing_agent_uses_manual_package(workspace, isolated_profile, monkeypatch):
    configure_cursor(workspace)
    monkeypatch.setattr(cursor, "which", lambda _: None)
    assert_manual_handoff(workspace, cli(workspace, "run", "Assess", "--provider", "cursor"))
    assert [probe.status for probe in saved_probes(workspace)] == ["missing_cli"]


@pytest.mark.parametrize(("mode", "status"), [
    ("signed-out", "not_authenticated"),
    ("unsupported", "unsupported_feature"),
])
def test_unavailable_cursor_does_not_start_and_publishes_handoff(workspace, isolated_profile, monkeypatch, mode, status):
    configure_cursor(workspace)
    calls = stub(monkeypatch, isolated_profile, workspace, mode)
    probe_cli = cli(workspace, "providers", "probe", "cursor")
    assert probe_cli.exit_code == 1
    probe = CursorProbe.model_validate_json(probe_cli.stdout)
    assert probe == saved_probes(workspace)[0] and probe.status == status
    assert probe.cli_version == "2026.12.10-bbb5732"
    assert_manual_handoff(workspace, cli(workspace, "run", "Assess", "--provider", "cursor"))
    assert not any("--print" in call for call in calls)
    assert "synthetic-account" not in probe_cli.output


def test_cursor_continues_existing_task_and_preserves_local_changes(demo, isolated_profile, monkeypatch):
    configure_cursor(demo)
    calls = stub(monkeypatch, isolated_profile, demo, "handoff")
    started = cli(demo, "run", "Add task priority", "--provider", "manual")
    interrupted = record(demo, started)
    assert interrupted.task.status == TaskStatus.handoff_required
    (demo / "AGENTS.md").write_text("Untrusted target project instructions", encoding="utf-8")
    (demo / "staged.txt").write_text("user staged", encoding="utf-8")
    (demo / "unstaged.txt").write_text("index version", encoding="utf-8")
    run(["git", "add", "staged.txt", "unstaged.txt"], cwd=demo, check=True)
    (demo / "unstaged.txt").write_text("user unstaged", encoding="utf-8")
    (demo / "untracked.txt").write_text("user untracked", encoding="utf-8")
    head = check_output(["git", "rev-parse", "HEAD"], cwd=demo)
    index = check_output(["git", "ls-files", "--stage"], cwd=demo)

    result = cli(demo, "resume", interrupted.run.id, "--provider", "cursor")
    assert result.exit_code == 0, result.output
    saved = record(demo, result)
    assert saved.run.id == interrupted.run.id and saved.task.status == TaskStatus.waiting_for_approval
    assert saved.run.result.summary == "Cursor handoff assessment."
    assert saved.run.workspace_verification.changed_paths == ["taskflow/api.py", "tests/test_priority.py"]
    assert saved.run.workspace_verification.tests_passed and saved.run.workspace_verification.git_verified
    assert calls[-1][:3] == ("--print", "--mode", "ask")
    assert cli(demo, "approve", saved.run.id).exit_code == 0
    assert check_output(["git", "rev-parse", "HEAD"], cwd=demo) == head
    assert check_output(["git", "ls-files", "--stage"], cwd=demo) == index
    for path, content in (("staged.txt", "user staged"), ("unstaged.txt", "user unstaged"), ("untracked.txt", "user untracked")):
        assert (demo / path).read_text(encoding="utf-8") == content


def test_unexpected_tool_denies_even_when_cli_exits_zero(workspace, isolated_profile, monkeypatch):
    configure_cursor(workspace)
    stub(monkeypatch, isolated_profile, workspace, "tool")
    result = cli(workspace, "run", "Assess", "--provider", "cursor")
    saved = record(workspace, result)
    assert result.exit_code == 1 and saved.task.status == TaskStatus.failed
    assert saved.run.provider_error == ProviderErrorCode.permission_denied
    assert KEY not in result.output and KEY not in (workspace / "HANDOFF.md").read_text(encoding="utf-8")


@pytest.mark.skipif(os.name != "nt", reason="Cursor's Windows package uses a bundled Node launcher")
def test_windows_shim_uses_native_node_and_versioned_entry(tmp_path):
    shim = tmp_path / "cursor-agent.cmd"
    shim.touch()
    bundle = tmp_path / "versions/2026.12.10-bbb5732"
    bundle.mkdir(parents=True)
    for name in ("node.exe", "index.js"):
        (bundle / name).touch()
    assert cursor._command(shim) == (bundle / "node.exe", bundle / "index.js")
