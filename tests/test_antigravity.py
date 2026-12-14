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


def stub(monkeypatch, profile: Path, mode: str, version: str = "1.5.31") -> list[tuple[str, ...]]:
    script = profile / "agy_stub.py"
    script.write_text(r'''
import json
import os
from pathlib import Path
import sys

mode, profile, version, *args = sys.argv[1:]
assert Path(os.environ['USERPROFILE']) == Path(profile)
assert 'ANTHROPIC_API_KEY' not in os.environ
assert 'GEMINI_API_KEY' not in os.environ
assert Path.cwd().name.startswith('agentnexus-agy-')
if args == ['--version']:
    print(version)
    sys.exit(0)
if args == ['--help']:
    schema = '--json-schema' if mode == 'signed-out' else ''
    print(f'--version --input-format --output-format stream-json {schema} --mode --settings '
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
assert '--json-schema' not in args
assert 'correction' not in context or (mode == 'invalid' and context['correction'] is True)
if mode == 'handoff':
    checkpoint = context['checkpoint']
    assert checkpoint['remaining_steps']
    assert checkpoint['assigned_paths']
    assert 'base_head' not in checkpoint and 'current_head' not in checkpoint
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
usage = {'input_tokens':10, 'output_tokens':2, 'total_tokens':12, 'cache_read_tokens':8}
if resumed:
    step = {'conversation_id': conversation, 'step_index': 3, 'usage': usage}
    for state in ['ACTIVE', 'DONE', 'DONE']:
        emit({'event':'step_update', 'step_update':dict(step, state=state)})
    usage = {'input_tokens':1000, 'output_tokens':100, 'total_tokens':1100, 'cache_read_tokens':900}
step = 'wrong' if mode == 'invalid' else context['step']
emit({'event':'result', 'result':{'conversation_id': conversation, 'status':'SUCCESS',
      'response': json.dumps({'step':step, 'summary':'Antigravity handoff assessment.'}),
      'usage':usage}})
''', encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-key")
    monkeypatch.setattr(antigravity, "which", lambda _: sys.executable)
    calls = []
    native = antigravity.AntigravityCli._call

    def call(self, cwd, *args, **kwargs):
        calls.append(args)
        return native(self, cwd, "-I", "-B", str(script), mode, str(profile), version, *args, **kwargs)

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
    assert probe.cli_version == "1.5.31" and probe.supports_resume and probe.tool_restrictions and probe.structured_output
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
    assert saved.run.tokens_used == 12
    assert saved.provider_attempts[-1].usage.cached_input_tokens == 8
    assert cli(demo, "approve", saved.run.id).exit_code == 0


def test_tool_activity_blocks_approval(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    stub(monkeypatch, isolated_profile, "tool")
    result = cli(workspace, "run", "Assess", "--provider", "agy")
    saved = record(workspace, result)
    assert result.exit_code == 1 and saved.task.status == TaskStatus.failed
    assert saved.run.provider_error == ProviderErrorCode.permission_denied and saved.test_run is None


def test_preflight_stops_calibrated_version_before_inference(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    calls = stub(monkeypatch, isolated_profile, "handoff", version="1.5.30")
    result = cli(workspace, "run", "Assess", "--provider", "agy")
    saved = record(workspace, result)
    attempt, = saved.provider_attempts
    assert saved.run.provider_error == ProviderErrorCode.budget_exhausted
    assert attempt.usage is None and attempt.session_id is None and saved.run.tokens_used == 0
    assert "1024 reserved output tokens > 8000 remaining" in attempt.error
    assert not any("--input-format" in call for call in calls)


def test_preflight_reserves_output_even_without_calibration(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    calls = stub(monkeypatch, isolated_profile, "handoff")
    adapter = antigravity.AntigravityCli(antigravity.GitWorkspace.discover(workspace), "agy")
    request = antigravity.ModelRequest(goal="Assess", step="analyze_goal", timeout_seconds=30, remaining_tokens=1024)
    with pytest.raises(antigravity.ProviderFailure, match="prompt bytes only") as error:
        adapter.complete_with_limits(request)
    assert error.value.code == ProviderErrorCode.budget_exhausted
    assert not any("--input-format" in call for call in calls)


def test_invalid_result_still_counts_actual_usage(workspace, isolated_profile, monkeypatch):
    configure_agy(workspace)
    stub(monkeypatch, isolated_profile, "invalid")
    result = cli(workspace, "run", "Assess", "--provider", "agy")
    saved = record(workspace, result)
    assert saved.run.provider_error == ProviderErrorCode.invalid_output and saved.test_run is None
    assert saved.run.tokens_used == 12 * len(saved.provider_attempts)
    assert all(attempt.usage.cached_input_tokens == 8 for attempt in saved.provider_attempts)
