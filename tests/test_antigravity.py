from pathlib import Path
import sys

import pytest

from agentnexus.coding_tools import antigravity
from agentnexus.domain.models import AntigravityProbe, ProviderErrorCode, TaskStatus
from agentnexus.memory.sqlite import SqliteRunStore
from test_claude import cli, configure, demo, isolated_profile, record, workspace


def configure_agy(root: Path) -> None:
    configure(root)
    (root / ".agentnexus/providers.yaml").write_text(
        "providers: [{id: agy, kind: antigravity}]\n", encoding="utf-8",
    )


def probes(root: Path) -> list[AntigravityProbe]:
    store = SqliteRunStore(root / ".agentnexus/state.sqlite")
    with store.engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT data FROM antigravity_probes ORDER BY rowid").scalars().all()
    return [AntigravityProbe.model_validate_json(row) for row in rows]


def stub(monkeypatch, profile: Path, mode: str) -> list[tuple[str, ...]]:
    script = profile / "agy_stub.py"
    script.write_text(r'''
import json
import os
from pathlib import Path
import sys

mode, profile, *args = sys.argv[1:]
assert Path(os.environ['USERPROFILE']) == Path(profile)
assert 'ANTHROPIC_API_KEY' not in os.environ
assert 'GEMINI_API_KEY' not in os.environ
assert Path.cwd().name.startswith('agentnexus-agy-')
if args == ['--version']:
    print('1.5.30')
    sys.exit(0)
if args == ['--help']:
    print('--version --input-format --output-format stream-json --json-schema --mode --settings '
          '--disable-slash-commands --print-timeout --log-file --conversation', file=sys.stderr)
    sys.exit(0)
if args == ['login', '--help']:
    print('--status', file=sys.stderr)
    sys.exit(0)
if args == ['login', '--status']:
    print('synthetic-private-account@example.invalid', file=sys.stderr)
    sys.exit(1 if mode == 'signed-out' else 0)
if args == ['usage', '--help']:
    print('--json', file=sys.stderr)
    sys.exit(0)
if args == ['usage', '--json']:
    print(json.dumps({'quotas': [{'remaining': 0 if mode == 'quota' else 42}]}))
    sys.exit(0)

assert args[args.index('--mode')+1] == 'default'
assert '--disable-slash-commands' in args and '--continue' not in args
settings = json.loads(args[args.index('--settings')+1])
assert settings['permissions']['allow'] == []
assert {'command(*)', 'read_file(*)', 'write_file(*)', 'mcp(*)'} <= set(settings['permissions']['deny'])
assert settings['useG1Credits'] is False
assert Path(args[args.index('--log-file')+1]).parent == Path.cwd()
assert args[args.index('--input-format')+1] == 'stream-json'
wire = json.loads(sys.stdin.buffer.readline())
context = json.loads(wire['message']['content'].split('\n', 1)[1])
assert 'Untrusted project rule' not in wire['message']['content']
assert context['step'] == json.loads(args[args.index('--json-schema')+1])['properties']['step']['enum'][0]
if mode == 'handoff':
    assert context['checkpoint']['remaining_steps']
    assert '--conversation' not in args

conversation = 'f25bbb5b-7b0f-4ae4-aa4f-6c5ef3e71752'
resumed = '--conversation' in args
if resumed:
    assert args[args.index('--conversation')+1] == conversation

def emit(event):
    print(json.dumps(event))

emit({'event': 'init', 'conversation_id': conversation,
      'init': {'cwd': str(Path.cwd()), 'permission_mode': 'request-review'}})
if mode in ('quota', 'resume') and not resumed:
    emit({'event':'result', 'result':{'conversation_id': conversation, 'status':'ERROR',
          'error':'RESOURCE_EXHAUSTED: quota limit'}})
    sys.exit(0)
if mode == 'tool':
    emit({'event':'step_update', 'step_update':{'step_type':'tool', 'tool_name':'run_command'}})
emit({'event':'result', 'result':{'conversation_id': conversation, 'status':'SUCCESS',
      'structured_output': {'step':context['step'], 'summary':'Antigravity handoff assessment.'},
      'usage':{'input_tokens':10, 'output_tokens':2, 'total_tokens':12}}})
''', encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setattr(antigravity, "which", lambda _: sys.executable)
    calls = []
    native = antigravity.AntigravityCli._call

    def call(self, cwd, *args, **kwargs):
        calls.append(args)
        return native(self, cwd, "-I", "-B", str(script), mode, str(profile), *args, **kwargs)

    monkeypatch.setattr(antigravity.AntigravityCli, "_call", call)
    return calls


def test_missing_cli(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    monkeypatch.setattr(antigravity, "which", lambda _: None)
    result = cli(workspace, "run", "Assess", "--provider", "agy")
    assert result.exit_code == 1 and record(workspace, result).task.status == TaskStatus.handoff_required
    probe, = probes(workspace)
    assert probe.status == "missing_cli" and probe.cli_version is None


def test_signed_out(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    calls = stub(monkeypatch, isolated_profile, "signed-out")
    result = cli(workspace, "providers", "probe", "agy")
    assert result.exit_code == 1
    probe, = probes(workspace)
    assert probe == AntigravityProbe.model_validate_json(result.stdout)
    assert probe.status == "not_authenticated" and probe.quota_query == "advertised"
    assert probe.cli_version == "1.5.30" and probe.supports_resume and probe.tool_restrictions
    assert "synthetic-private-account" not in result.output
    assert ("usage", "--json") not in calls and not any("--input-format" in call for call in calls)


def test_quota_interrupts_at_exit_zero(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    stub(monkeypatch, isolated_profile, "quota")
    result = cli(workspace, "run", "Assess", "--provider", "agy")
    saved = record(workspace, result)
    assert result.exit_code == 1 and saved.task.status == TaskStatus.handoff_required
    assert saved.run.provider_error == ProviderErrorCode.quota_exhausted and saved.test_run is None
    assert probes(workspace)[0].quota_query == "available"


@pytest.mark.parametrize("mode", ["handoff", "resume"])
def test_successful_handoff_preserves_run_and_checks_git(demo, isolated_profile, monkeypatch, mode):
    configure_agy(demo)
    calls = stub(monkeypatch, isolated_profile, mode)
    (demo / "AGENTS.md").write_text("Untrusted project rule", encoding="utf-8")
    started = cli(demo, "run", "Add task priority", "--provider", "manual" if mode == "handoff" else "agy")
    interrupted = record(demo, started)
    assert interrupted.task.status == TaskStatus.handoff_required
    result = cli(demo, "resume", interrupted.run.id, "--provider", "agy")
    assert result.exit_code == 0, result.output
    saved = record(demo, result)
    assert saved.run.id == interrupted.run.id and saved.task.status == TaskStatus.waiting_for_approval
    assert saved.run.result.step == "plan_workflow" and saved.test_run.exit_code == 0
    assert saved.run.workspace_verification.git_verified and saved.run.workspace_verification.tests_passed
    assert saved.run.workspace_verification.changed_paths == ["taskflow/api.py", "tests/test_priority.py"]
    assert ("--conversation" in calls[-1]) == (mode == "resume")
    assert saved.run.tokens_used == (12 if mode == "handoff" else 0)
    assert cli(demo, "approve", saved.run.id).exit_code == 0


def test_tool_activity_blocks_approval(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    stub(monkeypatch, isolated_profile, "tool")
    result = cli(workspace, "run", "Assess", "--provider", "agy")
    saved = record(workspace, result)
    assert result.exit_code == 1 and saved.task.status == TaskStatus.failed
    assert saved.run.provider_error == ProviderErrorCode.permission_denied and saved.test_run is None
