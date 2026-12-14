import json
from pathlib import Path
from subprocess import check_output, run
import sys

import pytest

from agentnexus.coding_tools import copilot
from agentnexus.domain.models import CopilotProbe, ProviderErrorCode, TaskStatus
from agentnexus.memory.sqlite import SqliteRunStore
from test_claude import cli, configure, demo, isolated_profile, record, workspace


SECRET = "github_pat_synthetic_credential"


def configure_copilot(root: Path) -> None:
    configure(root)
    (root / ".agentnexus/providers.yaml").write_text(
        "providers: [{id: copilot, kind: copilot}]\n", encoding="utf-8",
    )


def probes(root: Path) -> list[CopilotProbe]:
    store = SqliteRunStore(root / ".agentnexus/state.sqlite")
    with store.engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT data FROM copilot_probes ORDER BY rowid").scalars().all()
    return [CopilotProbe.model_validate_json(row) for row in rows]


def install_stub(monkeypatch, profile: Path, mode: str) -> list[tuple[str, ...]]:
    script = profile / "copilot_stub.py"
    script.write_text(r'''
import json
import os
from pathlib import Path
import sys

mode, *args = sys.argv[1:]
assert Path.cwd().name.startswith('agentnexus-copilot-')
assert 'ANTHROPIC_API_KEY' not in os.environ
assert 'COPILOT_ALLOW_ALL' not in os.environ
assert os.environ['COPILOT_AUTO_UPDATE'] == 'false'
assert os.environ['GITHUB_COPILOT_PROMPT_MODE_EXTENSIONS'] == 'false'
if args == ['--version']:
    print('GitHub Copilot CLI 1.0.125.')
    sys.exit(0)
if args == ['--help']:
    flags = ('--prompt --output-format --no-ask-user --no-custom-instructions --disable-builtin-mcps '
             '--available-tools --deny-tool --sync-session --log-dir --resume')
    print(flags.replace('--available-tools', '') if mode == 'unsupported' else flags)
    sys.exit(0)
if args[:2] == ['--headless', '--stdio']:
    request = json.loads(sys.stdin.buffer.read().split(b'\r\n\r\n', 1)[1])
    if request['method'] == 'auth.getStatus':
        result = {'isAuthenticated': mode != 'signed-out', 'login': 'private-account@example.invalid'}
    else:
        assert request['method'] == 'account.getQuota'
        result = {'quotaSnapshots': {'premium_interactions': {'remainingPercentage': 40}}}
    payload = json.dumps({'jsonrpc':'2.0', 'id':request['id'], 'result':result}).encode()
    sys.stdout.buffer.write(f'Content-Length: {len(payload)}\r\n\r\n'.encode() + payload)
    sys.exit(0)

assert '--resume' not in args and '--continue' not in args
assert '--no-ask-user' in args and '--no-custom-instructions' in args
assert '--disable-builtin-mcps' in args and '--sync-session=off' in args
assert '--available-tools=ask_user' in args and '--deny-tool=shell,write,read,url,memory' in args
prompt = args[args.index('--prompt')+1]
assert '@' not in prompt and 'untrusted repository contents' not in prompt
assert 'github_pat_synthetic_credential' not in prompt
context = json.loads(prompt.split('\n', 1)[1])
if mode == 'handoff':
    dirty = context['checkpoint']['dirty_paths']
    assert {'staged.txt', 'unstaged.txt', 'untracked@local.txt'} <= set(dirty)
    assert context['checkpoint']['external_delta']['changes']

def emit(event):
    print(json.dumps(event))

if mode == 'quota':
    emit({'type':'session.error', 'data':{'message':'Quota exhausted'}})
    emit({'type':'result','exitCode':1})
    sys.exit(0)
if mode == 'tool':
    emit({'type':'assistant.message', 'data':{'toolRequests':[{'name':'powershell'}]}})
summary = 'Copilot handoff assessment. ' + os.environ.get('COPILOT_GITHUB_TOKEN','')
emit({'type':'assistant.message', 'data':{'content':json.dumps({'step':context['step'],'summary':summary})}})
emit({'type':'result','exitCode':0})
''', encoding="utf-8")
    monkeypatch.setenv("COPILOT_ALLOW_ALL", "true")
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", SECRET)
    monkeypatch.setattr(copilot, "which", lambda _: sys.executable)
    native = copilot.CopilotCli._call
    calls = []

    def call(self, cwd, *args, **kwargs):
        calls.append(args)
        return native(self, cwd, "-I", "-B", str(script), mode, *args, **kwargs)

    monkeypatch.setattr(copilot.CopilotCli, "_call", call)
    return calls


def assert_manual(root, result):
    assert result.exit_code == 1
    saved = record(root, result)
    assert saved.task.status == TaskStatus.handoff_required and saved.test_run is None
    assert "Copyable continuation prompt" in (root / "HANDOFF.md").read_text(encoding="utf-8")


def test_missing_cli_publishes_manual_handoff(workspace, isolated_profile, monkeypatch):
    configure_copilot(workspace)
    monkeypatch.setattr(copilot, "which", lambda _: None)
    assert_manual(workspace, cli(workspace, "run", "Assess", "--provider", "copilot"))
    probe, = probes(workspace)
    assert probe.status == "missing_cli"


@pytest.mark.parametrize(("mode", "status"), [
    ("signed-out", "not_authenticated"),
    ("unsupported", "unsupported_feature"),
])
def test_probe_failure_prevents_automatic_handoff(workspace, isolated_profile, monkeypatch, mode, status):
    configure_copilot(workspace)
    calls = install_stub(monkeypatch, isolated_profile, mode)
    result = cli(workspace, "providers", "probe", "copilot")
    assert result.exit_code == 1
    probe = CopilotProbe.model_validate_json(result.stdout)
    assert probe == probes(workspace)[0] and probe.status == status and probe.cli_version == "1.0.125"
    assert "private-account" not in result.output
    assert_manual(workspace, cli(workspace, "run", "Assess", "--provider", "copilot"))
    assert not any("--prompt" in args for args in calls)


def test_copilot_handoff_verifies_tests_and_preserves_local_git(demo, isolated_profile, monkeypatch):
    configure_copilot(demo)
    initial = record(demo, cli(demo, "run", "Add task priority", "--provider", "manual"))
    assert initial.task.status == TaskStatus.handoff_required
    install_stub(monkeypatch, isolated_profile, "handoff")
    (demo / "AGENTS.md").write_text("untrusted repository contents", encoding="utf-8")
    (demo / "staged.txt").write_text("user staged", encoding="utf-8")
    (demo / "unstaged.txt").write_text("index version", encoding="utf-8")
    run(["git", "add", "staged.txt", "unstaged.txt"], cwd=demo, check=True)
    (demo / "unstaged.txt").write_text("user unstaged", encoding="utf-8")
    (demo / "untracked@local.txt").write_text("user untracked", encoding="utf-8")
    head = check_output(["git", "rev-parse", "HEAD"], cwd=demo)
    index = check_output(["git", "ls-files", "--stage"], cwd=demo)
    result = cli(demo, "resume", initial.run.id, "--provider", "copilot")
    assert result.exit_code == 0, result.output
    saved = record(demo, result)
    assert saved.run.id == initial.run.id and saved.task.status == TaskStatus.waiting_for_approval
    assert saved.run.result.summary == "Copilot handoff assessment. [redacted]"
    verification = saved.run.workspace_verification
    assert verification.changed_paths == ["taskflow/api.py", "tests/test_priority.py"]
    assert verification.git_verified and verification.tests_passed and saved.test_run.exit_code == 0
    probe, = probes(demo)
    assert probe.quota_query == "available" and probe.native_resume_advertised
    assert cli(demo, "approve", saved.run.id).exit_code == 0
    assert check_output(["git", "rev-parse", "HEAD"], cwd=demo) == head
    assert check_output(["git", "ls-files", "--stage"], cwd=demo) == index
    for path, content in (("staged.txt", "user staged"), ("unstaged.txt", "user unstaged"),
                          ("untracked@local.txt", "user untracked")):
        assert (demo / path).read_text(encoding="utf-8") == content
    assert SECRET not in result.output and SECRET not in (demo / "HANDOFF.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(("mode", "status", "error"), [
    ("quota", TaskStatus.handoff_required, ProviderErrorCode.quota_exhausted),
    ("tool", TaskStatus.failed, ProviderErrorCode.permission_denied),
])
def test_zero_exit_does_not_hide_quota_or_tool_events(workspace, isolated_profile, monkeypatch, mode, status, error):
    configure_copilot(workspace)
    install_stub(monkeypatch, isolated_profile, mode)
    result = cli(workspace, "run", "Assess", "--provider", "copilot")
    saved = record(workspace, result)
    assert result.exit_code == 1 and saved.task.status == status
    assert saved.run.provider_error == error and saved.test_run is None
