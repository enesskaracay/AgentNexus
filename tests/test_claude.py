import json
import os
from pathlib import Path
import sys

import pytest
from typer.testing import CliRunner

from agentnexus.coding_tools import claude
from agentnexus.domain.models import ClaudeProbe, ProviderErrorCode, RunRecord, TaskStatus
from agentnexus.interfaces.cli import app
from agentnexus.memory.sqlite import SqliteRunStore
from test_provider import workspace
from test_workflow import demo


KEY = "synthetic-claude-credential-for-test"
REPO_INSTRUCTION = "Untrusted repository rule sentinel"


@pytest.fixture
def isolated_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    profile = tmp_path / "isolated Claude user"
    for folder in ("AppData/Roaming", "AppData/Local", "claude"):
        (profile / folder).mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv("HOMEDRIVE", profile.drive)
    monkeypatch.setenv("HOMEPATH", str(profile)[len(profile.drive):])
    monkeypatch.setenv("APPDATA", str(profile / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(profile / "AppData" / "Local"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(profile / "claude"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("AGENTNEXUS_TEST_PRIVATE_ENV", KEY)
    return profile


def cli(root: Path, *args: str):
    return CliRunner().invoke(app, [*args, "--workspace", str(root)])


def configure(root: Path, *, with_tests: bool = True) -> None:
    settings = root / ".agentnexus"
    (settings / "providers.yaml").write_text("providers: [{id: claude, kind: claude}]\n", encoding="utf-8")
    if with_tests:
        command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        (settings / "config.toml").write_text(f"[tests]\ncommand = {json.dumps(command)}\n", encoding="utf-8")


def record(root: Path, result) -> RunRecord:
    assert result.stdout, result.output
    value = RunRecord.model_validate_json(result.stdout)
    assert SqliteRunStore(root / ".agentnexus" / "state.sqlite").load_run(value.run.id) == value
    return value


def saved_probes(root: Path) -> list[ClaudeProbe]:
    store = SqliteRunStore(root / ".agentnexus" / "state.sqlite")
    with store.engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT data FROM claude_probes ORDER BY rowid").scalars().all()
    return [ClaudeProbe.model_validate_json(row) for row in rows]


def install_stub(monkeypatch: pytest.MonkeyPatch, profile: Path, root: Path, mode: str) -> list[tuple[str, ...]]:
    script = profile / "claude_stub.py"
    script.write_text(r'''
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

mode, target, profile, *args = sys.argv[1:]
target = Path(target).resolve()
profile = Path(profile).resolve()
assert Path(os.environ['CLAUDE_CONFIG_DIR']).resolve() == profile / 'claude'
assert Path(os.environ['USERPROFILE']).resolve() == profile
assert Path(os.environ['APPDATA']).resolve().is_relative_to(profile)
assert Path(os.environ['LOCALAPPDATA']).resolve().is_relative_to(profile)
assert not Path.cwd().resolve().is_relative_to(target)
assert not list(Path.cwd().iterdir())
assert 'AGENTNEXUS_TEST_PRIVATE_ENV' not in os.environ
secret = os.environ['ANTHROPIC_API_KEY']
assert os.environ['CLAUDE_CODE_SAFE_MODE'] == '1'
assert os.environ['CLAUDE_CODE_RESTRICTED'] == '1'
assert os.environ['CLAUDE_CODE_DISABLE_CLAUDE_MDS'] == '1'
assert os.environ['CLAUDE_CODE_DISABLE_ATTACHMENTS'] == '1'

if args == ['--version']:
    print('2.1.333 (Claude Code)')
    sys.exit(0)
if args == ['--help']:
    flags = ''' + repr("""
--print --restricted --output-format stream-json --verbose --tools --disallowedTools --permission-mode dontAsk
--disable-slash-commands --strict-mcp-config --mcp-config --settings --system-prompt --system-prompt-snapshot
--max-turns --json-schema --resume --session-id --no-session-persistence
""") + r'''
    if mode == 'unsupported':
        flags = flags.replace('--restricted', '')
    if mode == 'no-resume':
        flags = flags.replace('--resume', '').replace('--session-id', '')
    print(flags)
    sys.exit(0)
if args == ['auth', 'status']:
    logged_in = mode != 'no-login'
    print(json.dumps({'loggedIn': logged_in, 'authMethod': 'claude.ai' if logged_in else 'none', 'email': secret}))
    sys.exit(0 if logged_in else 1)

assert '--restricted' in args and '--strict-mcp-config' in args
assert args[args.index('--tools') + 1] == ''
assert args[args.index('--disallowedTools') + 1] == 'mcp__*'
assert args[args.index('--permission-mode') + 1] == 'dontAsk'
assert args[args.index('--system-prompt-snapshot') + 1] == 'off'
settings = json.loads(args[args.index('--settings') + 1])
assert settings['disableAllHooks'] is True
assert settings['pluginConfigs']['cc-plugin-agents-md@builtin']['options']['instructionFiles'] == 'managed-only'
assert json.loads(args[args.index('--mcp-config') + 1]) == {'mcpServers': {}}
assert 'untrusted' in args[args.index('--system-prompt') + 1]
assert int(os.environ['CLAUDE_CODE_MAX_OUTPUT_TOKENS']) > 0
prompt = sys.stdin.buffer.read().decode('utf-8')
assert 'Untrusted repository rule sentinel' not in prompt and secret not in prompt
assert str(target) not in prompt
data = json.loads(prompt)
schema = json.loads(args[args.index('--json-schema') + 1])
assert schema['additionalProperties'] is False
assert schema['properties']['step']['enum'] == [data['step']]

if '--resume' in args:
    session = args[args.index('--resume') + 1]
    assert (profile / 'claude' / 'session').read_text(encoding='utf-8') == session
elif '--session-id' in args:
    session = args[args.index('--session-id') + 1]
    (profile / 'claude' / 'session').write_text(session, encoding='utf-8')
else:
    assert '--no-session-persistence' in args
    session = str(uuid4())

def emit(message):
    print(json.dumps(dict(message, session_id=session)), flush=True)

tools = ['StructuredOutput', 'Bash'] if mode == 'tool-policy' else ['StructuredOutput']
emit({'type': 'system', 'subtype': 'init', 'tools': tools, 'mcp_servers': []})
if mode == 'permission-event':
    emit({'type': 'system', 'subtype': 'permission_denied', 'tool_name': 'Bash'})
if mode == 'quota' or mode == 'resume' and '--resume' not in args:
    emit({'type': 'rate_limit_event', 'rate_limit_info': {'status': 'rejected', 'errorCode': 'credits_required'}})
    emit({'type': 'result', 'subtype': 'error_during_execution', 'is_error': True, 'errors': [secret]})
    sys.exit(0)
if mode == 'git-policy':
    (target / 'unexpected-change.txt').write_text('outside planner scope', encoding='utf-8')
summary = 'Structured Claude assessment. ' + secret
structured = {'step': data['step'], 'summary': summary}
if mode == 'bad-schema':
    structured['command'] = secret
emit({'type': 'result', 'subtype': 'success', 'is_error': False, 'permission_denials': [],
      'structured_output': structured, 'usage': {'input_tokens': 3, 'output_tokens': 2}})
print(secret, file=sys.stderr)
''', encoding="utf-8")

    calls: list[tuple[str, ...]] = []
    native = claude._invoke

    def invoke(executable, args, cwd, env, timeout, prompt=None):
        calls.append(args)
        prefix = ("-I", "-B", str(script), mode, str(root), str(profile))
        return native(executable, (*prefix, *args), cwd, env, timeout, prompt)

    monkeypatch.setattr(claude, "which", lambda _: sys.executable)
    monkeypatch.setattr(claude, "_invoke", invoke)
    return calls


def test_missing_claude_is_probed_and_parks_for_handoff(workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(workspace)
    monkeypatch.setattr(claude, "which", lambda _: None)
    result = cli(workspace, "providers", "probe", "claude")
    probe = ClaudeProbe.model_validate_json(result.stdout)
    assert result.exit_code == 1 and probe.status == "missing_cli"
    assert probe.cli_version is None and probe.quota_query == "unsupported"
    assert probe.documentation_checked_on == claude.DOCUMENTATION_CHECKED_ON
    assert saved_probes(workspace) == [probe]
    parked = record(workspace, cli(workspace, "run", "Assess", "--provider", "claude"))
    assert parked.task.status == TaskStatus.handoff_required
    assert "Copyable continuation prompt" in (workspace / "HANDOFF.md").read_text(encoding="utf-8")


def test_unsigned_in_claude_is_probed_without_a_model_call(workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(workspace)
    calls = install_stub(monkeypatch, isolated_profile, workspace, "no-login")
    result = cli(workspace, "run", "Assess", "--provider", "claude")
    assert record(workspace, result).task.status == TaskStatus.handoff_required
    probe, = saved_probes(workspace)
    assert probe.status == "not_authenticated" and probe.authentication == "not_authenticated"
    assert probe.cli_version == "2.1.333"
    assert calls == [("--version",), ("--help",), ("auth", "status")]
    assert KEY not in result.output and KEY not in probe.model_dump_json()


def test_missing_isolation_feature_blocks_authentication_and_model_call(workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(workspace)
    calls = install_stub(monkeypatch, isolated_profile, workspace, "unsupported")
    result = cli(workspace, "run", "Assess", "--provider", "claude")
    assert record(workspace, result).task.status == TaskStatus.handoff_required
    probe, = saved_probes(workspace)
    assert probe.status == "unsupported_feature" and "--restricted" in probe.missing_flags
    assert calls == [("--version",), ("--help",)]


def test_subprocess_quota_event_blocks_success_at_exit_zero(workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(workspace)
    calls = install_stub(monkeypatch, isolated_profile, workspace, "quota")
    result = cli(workspace, "run", "Assess", "--provider", "claude")
    task = record(workspace, result)
    assert result.exit_code == 1 and task.task.status == TaskStatus.handoff_required
    assert task.run.provider_error == ProviderErrorCode.quota_exhausted
    assert task.test_run is None and len(calls) == 4
    assert saved_probes(workspace)[0].quota_query == "unsupported"
    assert KEY not in result.output and KEY not in (workspace / "HANDOFF.md").read_text(encoding="utf-8")


def test_success_requires_real_tests_schema_and_assigned_git_changes(demo: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(demo)
    (demo / "CLAUDE.md").write_text(REPO_INSTRUCTION, encoding="utf-8")
    (demo / "AGENTS.md").write_text(REPO_INSTRUCTION, encoding="utf-8")
    (demo / ".claude").mkdir()
    (demo / ".claude" / "settings.json").write_text('{"permissions":{"allow":["Bash"]}}', encoding="utf-8")
    (demo / "tests" / "test_profile.py").write_text("""
import os
from pathlib import Path

def test_isolated_execution():
    assert 'ANTHROPIC_API_KEY' not in os.environ
    assert 'AGENTNEXUS_TEST_PRIVATE_ENV' not in os.environ
    Path(os.environ['USERPROFILE'], 'pytest-ran').write_text('yes', encoding='utf-8')
    print('synthetic-private-test-output')
""", encoding="utf-8")
    install_stub(monkeypatch, isolated_profile, demo, "success")
    result = cli(demo, "run", "Add task priority", "--provider", "claude")
    assert result.exit_code == 0, result.output
    task = record(demo, result)
    assert task.task.status == TaskStatus.waiting_for_approval
    assert task.run.result.summary == "Structured Claude assessment. [redacted]"
    evidence = task.run.workspace_verification
    assert evidence.git_verified and evidence.tests_passed
    assert evidence.changed_paths == ["taskflow/api.py", "tests/test_priority.py"]
    assert task.test_run.exit_code == 0 and (isolated_profile / "pytest-ran").is_file()
    assert task.test_run.stdout == task.test_run.stderr == ""
    probe, = saved_probes(demo)
    assert probe.status == "ready" and probe.authentication == "authenticated"
    assert probe.structured_output and probe.tool_restrictions and probe.supports_resume
    assert probe.cli_version == "2.1.333" and probe.documentation_checked_on == claude.DOCUMENTATION_CHECKED_ON
    assert KEY not in result.output and KEY not in (demo / "HANDOFF.md").read_text(encoding="utf-8")


def test_documentation_workflow_keeps_its_roles_and_gets_final_verification(
    demo: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure(demo)
    install_stub(monkeypatch, isolated_profile, demo, "success")
    result = cli(demo, "run", "Sadece README", "--provider", "claude")
    assert result.exit_code == 0, result.output
    task = record(demo, result)
    assert [step.actor for step in task.run.workflow.tasks] == ["documentation"]
    assert task.run.workspace_verification.changed_paths == ["README.md"]
    assert task.run.workspace_verification.tests_passed and task.test_run.private_output
    approval = cli(demo, "approve", task.run.id)
    assert approval.exit_code == 0, approval.output


@pytest.mark.parametrize(("mode", "error"), [
    ("bad-schema", ProviderErrorCode.invalid_output),
    ("git-policy", ProviderErrorCode.permission_denied),
    ("tool-policy", ProviderErrorCode.permission_denied),
    ("permission-event", ProviderErrorCode.permission_denied),
])
def test_exit_zero_cannot_override_output_or_git_policy(
    workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch, mode: str, error: ProviderErrorCode,
) -> None:
    configure(workspace)
    install_stub(monkeypatch, isolated_profile, workspace, mode)
    result = cli(workspace, "run", "Assess", "--provider", "claude")
    task = record(workspace, result)
    assert result.exit_code == 1 and task.task.status == TaskStatus.failed
    assert task.run.provider_error == error and task.test_run is None
    assert KEY not in result.output
    if mode == "git-policy":
        assert "unexpected-change.txt" in task.run.workspace_verification.changed_paths
        assert not task.run.workspace_verification.git_verified


@pytest.mark.parametrize("change_from_test", [False, True])
def test_passing_or_failing_process_without_valid_test_evidence_cannot_approve(
    workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch, change_from_test: bool,
) -> None:
    configure(workspace)
    target = workspace / "test_evidence.py"
    code = ("from pathlib import Path\n\ndef test_evidence():\n    Path('outside.txt').touch(exist_ok=True)\n"
            if change_from_test else "def test_evidence():\n    assert False\n")
    target.write_text(code, encoding="utf-8")
    install_stub(monkeypatch, isolated_profile, workspace, "success")
    result = cli(workspace, "run", "Assess", "--provider", "claude")
    task = record(workspace, result)
    assert result.exit_code == 1 and task.task.status == TaskStatus.failed
    assert task.test_run.exit_code == (0 if change_from_test else 1)
    assert not task.run.workspace_verification.tests_passed
    if change_from_test:
        assert task.run.provider_error == ProviderErrorCode.permission_denied
        assert not task.run.workspace_verification.git_verified
        resumed = cli(workspace, "resume", task.run.id, "--provider", "claude")
        assert resumed.exit_code == 1
        assert not record(workspace, resumed).run.workspace_verification.git_verified


def test_native_resume_requires_probed_flags_and_its_own_session(workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(workspace)
    (workspace / "test_sample.py").write_text("def test_value():\n    assert 2 + 3 == 5\n", encoding="utf-8")
    calls = install_stub(monkeypatch, isolated_profile, workspace, "resume")
    interrupted = record(workspace, cli(workspace, "run", "Assess", "--provider", "claude"))
    assert interrupted.task.status == TaskStatus.handoff_required
    assert interrupted.provider_attempts[0].session_id.startswith("claude:")
    resumed = cli(workspace, "resume", interrupted.run.id, "--provider", "claude")
    assert resumed.exit_code == 0, resumed.output
    done = record(workspace, resumed)
    assert done.run.id == interrupted.run.id and done.task.status == TaskStatus.waiting_for_approval
    assert "--resume" in calls[-1] and "--session-id" not in calls[-1]


def test_unsupported_native_resume_uses_ephemeral_print_mode(workspace: Path, isolated_profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configure(workspace)
    (workspace / "test_sample.py").write_text("def test_value():\n    assert True\n", encoding="utf-8")
    calls = install_stub(monkeypatch, isolated_profile, workspace, "no-resume")
    result = cli(workspace, "run", "Assess", "--provider", "claude")
    assert result.exit_code == 0, result.output
    assert record(workspace, result).provider_attempts[0].session_id is None
    assert not saved_probes(workspace)[0].supports_resume
    assert "--no-session-persistence" in calls[-1]
