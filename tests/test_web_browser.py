"""Exercise the packaged UI with an installed Chromium and Playwright for Node."""
from contextlib import contextmanager
import os
from pathlib import Path
from shutil import which
import socket
import subprocess
from threading import Thread
from time import monotonic, sleep

import pytest

uvicorn = pytest.importorskip("uvicorn")
from agentnexus.application.operations import WorkspaceService
from agentnexus.interfaces.web import create_app
from agentnexus.workspace.git import GitWorkspace, scoped_git_environment
from test_provider import Reply, compatible_server, message, profile
from test_workflow import demo


@contextmanager
def browser_server(service):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(service, port), log_level="error", ws="none"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started:
                assert thread.is_alive() and monotonic() < deadline, "UI server failed to start"
                sleep(0.05)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(10)


@pytest.mark.parametrize("scenario", ["taskflow", "provider-switch", "pause-resume"])
def test_studio_in_chromium(demo, scenario):
    node = which("node")
    if not node or subprocess.run([node, "-e", "require.resolve('playwright')"], capture_output=True).returncode:
        pytest.skip("Install Playwright for Node to run the Chromium UI tests.")
    browser = os.environ.get("AGENTNEXUS_TEST_CHROMIUM")
    if not browser:
        probe = subprocess.check_output([node, "-p", "require('playwright').chromium.executablePath()"], text=True)
        browser = probe.strip()
    if not Path(browser).is_file():
        pytest.skip("Install Chromium or set AGENTNEXUS_TEST_CHROMIUM to its executable.")

    service = WorkspaceService(GitWorkspace.discover(demo, env=scoped_git_environment()))
    def wait_for_pause():
        deadline = monotonic() + 20
        while monotonic() < deadline:
            if service.store.control(service.status(None).run.id).pause_requested:
                break
            sleep(0.05)

    reply = Reply(message('{"step":"plan_workflow","summary":"Verified provider assessment."}',
                          usage={"total_tokens": 9})) if scenario == "pause-resume" else Reply({}, status=429)
    with compatible_server([reply], wait_for_pause if scenario == "pause-resume" else None) as local, browser_server(service) as origin:
        if scenario != "taskflow":
            profile(demo, local)
        completed = subprocess.run(
            [node, str(Path(__file__).with_name("web_browser.cjs")), origin, browser, scenario, str(demo)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=100,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        record = service.status(None)
        assert record.task.status == "completed" and record.run.approved_at
        assert record.test_run.exit_code == 0 and "5 passed" in record.test_run.stdout
        providers = {"taskflow": ["fake"], "provider-switch": ["local", "fake"], "pause-resume": ["local"]}
        assert [a.provider_id for a in record.provider_attempts] == providers[scenario]
        if scenario == "pause-resume":
            assert "paused" in record.transitions and len(local.requests) == 1 and record.run.tokens_used == 9

