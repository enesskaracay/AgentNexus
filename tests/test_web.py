from contextlib import contextmanager
import json
import re
import sys
from threading import Event
from time import monotonic, sleep

import pytest
from typer.testing import CliRunner

pytest.importorskip("starlette")
pytest.importorskip("httpx")
from starlette.testclient import TestClient

from agentnexus.application.operations import WorkspaceService
from agentnexus.interfaces.cli import app as cli
from agentnexus.interfaces.web import create_app
from agentnexus.workspace.git import GitWorkspace, scoped_git_environment
from agentnexus.workspace.lease import workspace_lease
from test_provider import Reply, compatible_server, message, profile, workspace
from test_workflow import demo


PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"
START = {"goal": "Add task priority", "workflow": "task-priority", "provider": "fake"}


@contextmanager
def control_center(root):
    service = WorkspaceService(GitWorkspace.discover(root, env=scoped_git_environment()))
    with TestClient(create_app(service, PORT), base_url=ORIGIN) as client:
        page = client.get("/")
        assert page.status_code == 200
        token = re.search(r'name="agentnexus-session" content="([\w-]+)"', page.text)[1]
        client.headers.update({"Origin": ORIGIN, "X-AgentNexus-Session": token})
        yield client, service


def start(client, **overrides):
    response = client.post("/api/runs", json=START | overrides)
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def wait_for_job(client, run_id):
    deadline = monotonic() + 50
    while monotonic() < deadline:
        response = client.get("/api/runs")
        assert response.status_code == 200, response.text
        job = response.json()["job"]
        if job and job["run_id"] == run_id and not job["running"]:
            return job
        sleep(0.08)
    pytest.fail(f"The web operation for {run_id} did not finish.")


def test_local_session_validates_host_origin_session_and_request_contract(workspace):
    with control_center(workspace) as (client, service):
        page = client.get("/")
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["cache-control"] == "no-store"
        assert client.get("/assets/control.js").status_code == 200
        assert client.get("/assets/control.css").status_code == 200
        assert client.get("/", headers={"Host": "example.invalid"}).status_code == 403
        assert client.get("/api/runs", headers={"X-AgentNexus-Session": "wrong"}).status_code == 403
        assert client.post("/api/runs", json=START, headers={"Origin": "https://example.invalid"}).status_code == 403
        assert client.post("/api/runs", json=START, headers={"Origin": ""}).status_code == 403
        foreign = client.options("/api/runs", headers={"Origin": "https://example.invalid"})
        assert foreign.status_code == 403
        assert "access-control-allow-origin" not in foreign.headers
        assert client.post("/api/runs", data=START).status_code == 415
        assert client.post("/api/runs", json=START | {"workspace": "..", "command": ["git"]}).status_code == 422
        assert client.post("/api/runs", json=START | {"goal": "x" * 25_000}).status_code == 413
        assert client.post("/api/runs", json=START | {"provider": "unconfigured"}).status_code == 400
        assert client.get("/api/runs/unknown").status_code == 404
        config = client.get("/api/workspace").json()
        assert config["workspace"]["path"] == str(workspace)
        assert config["providers"] == [{"id": "fake", "kind": "model", "model": None}]
        assert service.history(10) == []


def test_taskflow_evidence_handoff_and_stale_approval(demo, monkeypatch):
    with control_center(demo) as (client, service):
        assert {item["id"] for item in client.get("/api/workspace").json()["workflows"]} == {"task-priority", "readme", "verify"}
        run_id = start(client)
        path = f"/api/runs/{run_id}"
        assert wait_for_job(client, run_id)["error"] is None
        first = client.get(path).json()
        assert first["task"]["status"] == "waiting_for_approval"
        assert first["test_run"]["exit_code"] == 0
        assert "5 passed" in first["test_run"]["stdout"]
        with monkeypatch.context() as environment:
            environment.setenv("GIT_DIR", str(demo.parent / "different.git"))
            environment.setenv("GIT_WORK_TREE", str(demo.parent))
            review = client.get(path + "/review").json()
        assert review["approval_current"] and review["checkpoint_id"] == first["checkpoint_id"]
        assert "taskflow/api.py" in review["diff_summary"]
        assert "tests/test_priority.py" in review["dirty_paths"]
        handoff = client.post(path + "/handoff", json={}).json()
        assert first["checkpoint_id"] in handoff["prompt"]
        assert "Continuation package" in (demo / "HANDOFF.md").read_text(encoding="utf-8")

        source = demo / "taskflow/api.py"
        source.write_text(source.read_text(encoding="utf-8") + "\n# User edit after verification\n", encoding="utf-8")
        approval = {"checkpoint_id": review["checkpoint_id"]}
        refused = client.post(path + "/approve", json=approval)
        assert refused.status_code == 409 and "revalidate" in refused.json()["error"]
        assert not client.get(path + "/review").json()["approval_current"]
        assert service.status(run_id).checkpoint.id == first["checkpoint_id"]

        assert client.post(path + "/resume", json={}).status_code == 202
        assert wait_for_job(client, run_id)["error"] is None
        resumed = client.get(path).json()
        assert resumed["test_run"]["id"] != first["test_run"]["id"]
        assert resumed["task"]["completed_steps"] == first["task"]["completed_steps"]
        assert service.status(run_id).run.attempts == 1
        new_review = client.get(path + "/review").json()
        assert new_review["approval_current"]
        outdated = client.post(path + "/approve", json=approval)
        assert outdated.status_code == 409 and "checkpoint changed" in outdated.json()["error"]
        approved = client.post(path + "/approve", json={"checkpoint_id": new_review["checkpoint_id"]})
        assert approved.status_code == 200 and approved.json()["task"]["status"] == "completed"
        assert "# User edit after verification" in source.read_text(encoding="utf-8")
        cli_view = CliRunner().invoke(cli, ["status", run_id, "--workspace", str(demo)])
        assert cli_view.exit_code == 0 and '"status": "completed"' in cli_view.stdout


def test_pause_and_resume_use_same_durable_run_and_reject_duplicate_execution(demo):
    entered = Event()
    release = Event()

    def block_response():
        entered.set()
        release.wait(20)

    reply = Reply(message('{"step":"plan_workflow","summary":"Provider assessment"}', usage={"total_tokens": 9}))
    with compatible_server([reply], block_response) as provider, control_center(demo) as (client, service):
        profile(demo, provider)
        available = client.get("/api/workspace").json()["providers"]
        assert {item["id"] for item in available} == {"fake", "local"}
        run_id = start(client, provider="local")
        path = f"/api/runs/{run_id}"
        try:
            assert entered.wait(15)
            before = service.status(run_id)
            assert before.provider_attempts[0].status == "in_progress"
            assert client.post("/api/runs", json=START).status_code == 409
            assert client.post(path + "/resume", json={}).status_code == 409
            assert client.get(path + "/review").status_code == 409
            assert client.post(path + "/handoff", json={}).status_code == 409
            assert client.post(path + "/pause", json={}).json()["pause_requested"] is True
        finally:
            release.set()
        assert wait_for_job(client, run_id)["error"] is None
        paused = service.status(run_id)
        assert paused.task.status == "paused"
        assert paused.run.result.summary == "Provider assessment"
        assert paused.checkpoint.id != before.checkpoint.id

        assert client.post(path + "/resume", json={"provider": "fake"}).status_code == 202
        assert wait_for_job(client, run_id)["error"] is None
        resumed = service.status(run_id)
        assert resumed.task.status == "waiting_for_approval"
        assert resumed.run.tokens_used == 9 and resumed.run.attempts == 1
        assert resumed.test_run.exit_code == 0 and "5 passed" in resumed.test_run.stdout
        assert len(provider.requests) == 1 and len(service.history(10)) == 1


def test_web_worker_respects_workspace_lease_owned_outside_web(demo):
    with control_center(demo) as (client, service):
        with workspace_lease(service.workspace):
            run_id = start(client)
            job = wait_for_job(client, run_id)
        assert "already active" in job["error"]
        assert service.history(10) == []
        assert not (demo / "tests/test_priority.py").exists()


def test_verify_duplicate_listings_handoff_resume_and_approve(workspace):
    recipe = workspace / ".agentnexus/workflows/verify.yaml"
    recipe.write_text(recipe.read_text() + "# Project-specific note\n")
    original_recipe = recipe.read_bytes()
    assert CliRunner().invoke(cli, ["init", "--workspace", str(workspace)]).exit_code == 0
    assert recipe.read_bytes() == original_recipe
    source = workspace / "jobs.py"
    source.write_text("def listings(items):\n    return items\n")
    (workspace / "test_jobs.py").write_text(
        "from jobs import listings\ndef test_unique():\n    assert listings(['A', 'A']) == ['A']\n"
    )
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    (workspace / ".agentnexus/config.toml").write_text("[tests]\ncommand = " + json.dumps(command))
    with control_center(workspace) as (client, service):
        run_id = start(client, workflow="verify", goal="Check duplicate listings")
        path = f"/api/runs/{run_id}"
        wait_for_job(client, run_id)
        first = service.status(run_id)
        assert first.task.status == "failed" and first.test_run.exit_code == 1
        assert "1 failed" in first.test_run.stdout
        assert first.checkpoint.id in client.post(path + "/handoff", json={}).json()["prompt"]
        fix = "def listings(items):\n    return list(dict.fromkeys(items))\n"
        source.write_text(fix)
        assert client.post(path + "/resume", json={}).status_code == 202
        wait_for_job(client, run_id)
        review = client.get(path + "/review").json()
        assert review["test_current"] and review["approval_current"]
        assert CliRunner().invoke(cli, ["approve", run_id, "--workspace", str(workspace)]).exit_code == 0
        final = service.status(run_id)
        assert final.task.status == "completed" and final.test_run.id != first.test_run.id
        assert "1 passed" in final.test_run.stdout and len(final.provider_attempts) == 1
        assert source.read_text() == fix and len(service.history(10)) == 1
