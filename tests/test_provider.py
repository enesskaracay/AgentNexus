from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from subprocess import run
from threading import Thread
from time import sleep

import pytest
from typer.testing import CliRunner
import yaml

from agentnexus.application.run import run_goal
from agentnexus.domain.errors import ProviderFailure
from agentnexus.domain.models import ModelRequest, ProviderErrorCode, RunRecord, TaskStatus, TokenUsage
from agentnexus.interfaces.cli import app
from agentnexus.memory.markdown import write_handoff
from agentnexus.memory.sqlite import SqliteRunStore
from agentnexus.providers.openai_compatible import OpenAICompatibleProvider
from agentnexus.workspace.git import GitWorkspace


@dataclass
class Reply:
    body: dict[str, object]
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    delay: float = 0


@dataclass
class ChatServer:
    base_url: str
    requests: list[tuple[str, str | None, dict[str, object]]]


@contextmanager
def compatible_server(replies: list[Reply], on_request: Callable[[], None] | None = None) -> Iterator[ChatServer]:
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            size = int(self.headers["Content-Length"])
            requests.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(size))))
            if on_request is not None:
                on_request()
            reply = replies[len(requests) - 1] if len(requests) <= len(replies) else Reply({}, status=500)
            if reply.delay:
                sleep(reply.delay)
            body = json.dumps(reply.body).encode("utf-8")
            try:
                self.send_response(reply.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for name, value in reply.headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # The timeout test intentionally closes its socket first.

        def log_message(self, format, *args) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield ChatServer(f"http://127.0.0.1:{server.server_port}/v1", requests)
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "Provider workspace"
    root.mkdir()
    run(["git", "init", "--quiet"], cwd=root, check=True)
    run([
        "git", "-c", "user.name=AgentNexus Test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "--allow-empty", "-m", "Baseline",
    ], cwd=root, check=True)
    initialized = CliRunner().invoke(app, ["init", "--workspace", str(root)])
    assert initialized.exit_code == 0, initialized.output
    return root


def profile(workspace: Path, server: ChatServer, **settings) -> None:
    entry = {"id": "local", "kind": "openai_compatible", "model": "test-model", "base_url": server.base_url} | settings
    file = workspace / ".agentnexus" / "providers.yaml"
    file.write_text(yaml.safe_dump({"providers": [entry]}), encoding="utf-8")


def message(content: str, **metadata) -> dict[str, object]:
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]} | metadata


def invoke(workspace: Path):
    return CliRunner().invoke(app, ["run", "Assess the change", "--provider", "local", "--workspace", str(workspace)])


def test_selected_provider_uses_strict_schema_and_persists_usage(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "agentnexus-synthetic-key"
    monkeypatch.setenv("AGENTNEXUS_TEST_API_KEY", sentinel)
    store = SqliteRunStore(workspace / ".agentnexus" / "state.sqlite")
    snapshots = []

    def observe_request() -> None:
        with store.latest_for_projection() as record:
            snapshots.append(record)

    content = json.dumps({"step": "analyze_goal", "summary": f"Assess the proposed change. {sentinel}"})
    body = message(content, model="returned-model", usage={"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19})
    with compatible_server([Reply(body, headers={"x-request-id": "test-request"})], observe_request) as server:
        profile(workspace, server, api_key_env="AGENTNEXUS_TEST_API_KEY", max_output_tokens=48)
        result = invoke(workspace)
        assert result.exit_code == 0, result.output

    assert len(server.requests) == len(snapshots) == 1
    path, authorization, body = server.requests[0]
    assert path == "/v1/chat/completions"
    assert authorization == f"Bearer {sentinel}"
    assert body["model"] == "test-model"
    assert body["max_completion_tokens"] == 48
    assert body["response_format"]["json_schema"]["strict"] is True
    schema = body["response_format"]["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["step"]["enum"] == ["analyze_goal"]
    assert json.loads(body["messages"][1]["content"]) == {"goal": "Assess the change", "step": "analyze_goal"}
    assert sentinel not in json.dumps(body)

    assert snapshots[0].provider_attempts[0].status == "in_progress"
    record = RunRecord.model_validate_json(result.stdout)
    assert record.task.status == TaskStatus.waiting_for_approval
    assert record.run.tokens_used == 19
    attempt = record.provider_attempts[0]
    assert attempt.status == "succeeded"
    assert attempt.request_id == "test-request"
    assert attempt.model == "returned-model"
    assert attempt.usage == TokenUsage(total_tokens=19, input_tokens=12, output_tokens=7)
    assert store.load_run(record.run.id) == record
    with store.engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT input_tokens, output_tokens, total_tokens FROM token_ledger").one() == (12, 7, 19)
    handoff = (workspace / "HANDOFF.md").read_text(encoding="utf-8")
    assert "19 total, 12 input, 7 output tokens" in handoff
    assert "[redacted]" in handoff and sentinel not in handoff and sentinel not in result.stdout


def test_invalid_json_spends_tokens_and_gets_one_budgeted_correction(workspace: Path) -> None:
    state = workspace / ".agentnexus"
    (state / "config.toml").write_text("[budget]\nmax_tokens = 17\n", encoding="utf-8")
    malformed = message("unstructured text", usage={"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9})
    valid = message(json.dumps({"step": "analyze_goal", "summary": "Review the change."}),
                    usage={"prompt_tokens": 6, "completion_tokens": 2})
    with compatible_server([Reply(malformed), Reply(valid)]) as server:
        profile(workspace, server, response_format="prompt", token_field="max_tokens", max_output_tokens=40)
        result = invoke(workspace)
        assert result.exit_code == 0, result.output

    first = server.requests[0][2]
    second = server.requests[1][2]
    assert len(server.requests) == 2
    assert first["max_tokens"] == 17 and second["max_tokens"] == 8
    assert "response_format" not in first and "response_format" not in second
    assert "previous response failed validation" in second["messages"][0]["content"]
    assert "unstructured text" not in json.dumps(second)
    record = RunRecord.model_validate_json(result.stdout)
    assert record.run.tokens_used == 17
    assert [attempt.status for attempt in record.provider_attempts] == ["failed", "succeeded"]
    assert record.provider_attempts[0].error_code == ProviderErrorCode.invalid_output
    assert [attempt.usage.total_tokens for attempt in record.provider_attempts] == [9, 8]
    assert SqliteRunStore(state / "state.sqlite").load_run(record.run.id) == record


@pytest.mark.parametrize(("code", "detail", "kind", "status"), [
    (401, "invalid_api_key", ProviderErrorCode.authentication, TaskStatus.failed),
    (429, "rate_limit_exceeded", ProviderErrorCode.rate_limited, TaskStatus.handoff_required),
    (429, "insufficient_quota", ProviderErrorCode.quota_exhausted, TaskStatus.handoff_required),
    (503, "server_error", ProviderErrorCode.unavailable, TaskStatus.failed),
    (302, None, ProviderErrorCode.rejected_request, TaskStatus.failed),
])
def test_http_failures_checkpoint_without_retrying(workspace: Path, code, detail, kind, status) -> None:
    secret_remote_text = "raw server response stays out of the record"
    headers = {"Retry-After": "5", "x-request-id": "failing-request", "Location": "/other"}
    reply = Reply({"error": {"code": detail, "message": secret_remote_text}}, status=code, headers=headers)
    with compatible_server([reply]) as server:
        profile(workspace, server)
        result = invoke(workspace)
    assert result.exit_code == 1, result.output
    assert len(server.requests) == 1
    record = RunRecord.model_validate_json(result.stdout)
    assert record.task.status == status
    assert record.checkpoint.remaining_steps == ["analyze_goal"]
    assert record.run.provider_error == kind
    assert record.provider_attempts[0].http_status == code
    assert record.provider_attempts[0].retry_after_seconds == 5
    assert record.provider_attempts[0].request_id == "failing-request"
    assert secret_remote_text not in result.stdout
    handoff = (workspace / "HANDOFF.md").read_text(encoding="utf-8")
    assert kind.value in handoff and record.checkpoint.id in handoff
    assert secret_remote_text not in handoff


@pytest.mark.parametrize("usage", [None, {"completion_tokens": 5}])
def test_missing_and_partial_usage_are_distinct(workspace: Path, usage) -> None:
    content = json.dumps({"step": "analyze_goal", "summary": "Summarize the goal."})
    with compatible_server([Reply(message(content, usage=usage))]) as server:
        profile(workspace, server, response_format="json_object")
        result = invoke(workspace)
    assert result.exit_code == 0, result.output
    assert server.requests[0][1] is None
    assert server.requests[0][2]["response_format"] == {"type": "json_object"}
    record = RunRecord.model_validate_json(result.stdout)
    expected = TokenUsage(output_tokens=5) if usage is not None else None
    assert record.provider_attempts[0].usage == expected
    assert record.run.tokens_used == (5 if usage is not None else 0)
    store = SqliteRunStore(workspace / ".agentnexus" / "state.sqlite")
    assert store.load_run(record.run.id) == record
    with store.engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM token_ledger").scalar_one() == int(bool(usage))


def test_model_timeout_is_applied_to_real_transport() -> None:
    with compatible_server([Reply({}, delay=0.5)]) as server:
        provider = OpenAICompatibleProvider(provider_id="test", base_url=server.base_url, model="local")
        request = ModelRequest(goal="Test timeout", step="analyze_goal", timeout_seconds=0.1, remaining_tokens=10)
        with pytest.raises(ProviderFailure) as failure:
            provider.complete_with_limits(request)
    assert failure.value.code == ProviderErrorCode.timeout
    assert len(server.requests) == 1


def test_interruption_after_a_model_reply_preserves_its_summary_and_token_ledger(workspace: Path) -> None:
    target = GitWorkspace.discover(workspace)
    store = SqliteRunStore(workspace / ".agentnexus" / "state.sqlite")
    last = None

    def publish_checkpoint() -> None:
        nonlocal last
        with store.latest_for_projection() as record:
            assert record is not None
            write_handoff(target, record)
            last = record
        if last.provider_attempts and last.provider_attempts[0].status == "succeeded":
            raise KeyboardInterrupt

    response = message(json.dumps({"step": "analyze_goal", "summary": "Model summary survives."}),
                       usage={"total_tokens": 13})
    with compatible_server([Reply(response)]) as server:
        provider = OpenAICompatibleProvider(provider_id="test", base_url=server.base_url, model="local")
        with pytest.raises(KeyboardInterrupt):
            run_goal("Assess the change", target, provider, store, on_checkpoint=publish_checkpoint)

    assert last is not None and last.task.status == TaskStatus.in_progress
    assert last.run.result is not None and last.run.result.summary == "Model summary survives."
    assert last.provider_attempts[0].usage == TokenUsage(total_tokens=13)
    assert store.load_run(last.run.id) == last
    assert "Model summary survives." in (workspace / "HANDOFF.md").read_text(encoding="utf-8")


def test_listing_and_default_run_never_contact_configured_provider(workspace: Path) -> None:
    cli = CliRunner()
    with compatible_server([]) as server:
        profile(workspace, server, api_key_env="AGENTNEXUS_UNSET_TEST_KEY")
        listed = cli.invoke(app, ["providers", "list", "--workspace", str(workspace)])
        result = cli.invoke(app, ["run", "Use the default", "--workspace", str(workspace)])
    assert listed.exit_code == result.exit_code == 0
    assert {"id": "local", "kind": "openai_compatible", "model": "test-model"} in json.loads(listed.stdout)
    assert server.requests == []
    assert RunRecord.model_validate_json(result.stdout).run.provider_id == "fake"


def test_official_key_cannot_be_sent_to_a_compatible_host(workspace: Path) -> None:
    with compatible_server([]) as server:
        profile(workspace, server, api_key_env="OPENAI_API_KEY")
        result = invoke(workspace)
    assert result.exit_code == 1
    assert "reserved for the official OpenAI HTTPS endpoint" in result.stderr
    assert server.requests == []


def test_invalid_provider_config_does_not_print_credential_values(workspace: Path) -> None:
    sentinel = "synthetic-secret-in-invalid-config"
    with compatible_server([]) as server:
        profile(workspace, server, api_key=sentinel)
        result = invoke(workspace)
    assert result.exit_code == 1
    assert "Invalid YAML document" in result.stderr
    assert "api_key" in result.stderr and sentinel not in result.output
    assert server.requests == []
