import asyncio
import json
from pathlib import Path
from sqlite3 import connect
import sys

import pytest

from agentnexus.domain.errors import ToolDenied
from agentnexus.harness.tools import ToolGateway
from agentnexus.workspace.git import GitWorkspace
from test_kernel import cli, git, repo


pytest.importorskip("mcp")
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_reviewer_git_status_preserves_worktree_and_index(repo: Path) -> None:
    cli(repo, "init")
    run = json.loads(cli(repo, "run", "Keep run history intact").stdout)
    (repo / "staged.txt").write_text("staged\n", encoding="utf-8")
    git(repo, "add", "staged.txt")
    (repo / "README.md").write_text("edited\n", encoding="utf-8")
    (repo / "untracked file.txt").write_text("untracked\n", encoding="utf-8")
    workspace = GitWorkspace.discover(repo)
    before, _ = workspace.capture()
    index = repo / ".git/index"
    index_before = (index.read_bytes(), index.stat().st_mtime_ns)

    result = cli(repo, "mcp", "git-status")
    changes = json.loads(result.stdout)["changes"]
    assert {path: changes[path] for path in ("staged.txt", "README.md", "untracked file.txt")} == {
        "staged.txt": "A ", "README.md": " M", "untracked file.txt": "??",
    }
    assert workspace.capture()[0] == before
    assert (index.read_bytes(), index.stat().st_mtime_ns) == index_before
    event, = json.loads(cli(repo, "mcp", "events").stdout)
    assert event.pop("duration_ms") >= 0
    assert event == {"kind": "tool_completed", "tool_name": "git_status", "agent_role": "reviewer", "status": "succeeded"}
    assert json.loads(cli(repo, "status", run["run"]["id"]).stdout) == run


@pytest.mark.parametrize("also_reject_failure_event", [False, True])
def test_git_status_keeps_result_when_hook_fails(repo: Path, also_reject_failure_event: bool) -> None:
    cli(repo, "init")
    (repo / "private-untracked-name.txt").write_text("private fixture content", encoding="utf-8")
    predicate = "NEW.kind IN ('tool_completed', 'tool_hook_failed')" if also_reject_failure_event else "NEW.kind = 'tool_completed'"
    with connect(repo / ".agentnexus/state.sqlite") as connection:
        connection.execute(f"""
            CREATE TRIGGER reject_tool_write BEFORE INSERT ON events WHEN {predicate}
            BEGIN SELECT RAISE(ABORT, 'private fixture failure'); END
        """)

    result = cli(repo, "mcp", "git-status")
    assert json.loads(result.stdout)["changes"]["private-untracked-name.txt"] == "??"
    assert "private fixture failure" not in result.stderr
    assert "private-untracked-name.txt" not in result.stderr
    events = json.loads(cli(repo, "mcp", "events").stdout)
    if also_reject_failure_event:
        assert not events
        assert "tool_hook_failed tool=git_status role=reviewer" in result.stderr
        assert "status=succeeded" in result.stderr
    else:
        event, = events
        assert event.pop("duration_ms") >= 0
        assert event == {"kind": "tool_hook_failed", "tool_name": "git_status", "agent_role": "reviewer",
                         "status": "succeeded"}


@pytest.mark.parametrize("role", ["backend", "reviewer"])
def test_mcp_permission_denial_reaches_gateway(repo: Path, role: str) -> None:
    cli(repo, "init")
    if role == "reviewer":
        (repo / ".agentnexus/agents/reviewer.yaml").write_text(
            "id: reviewer\npermissions: [report]\n", encoding="utf-8",
        )
    result = cli(repo, "mcp", "git-status", "--role", role, check=False)
    assert result.returncode == 1
    assert "tool denied: git_status" in result.stderr
    assert not result.stdout
    event, = json.loads(cli(repo, "mcp", "events").stdout)
    assert event["kind"] == "tool_completed" and event["agent_role"] == role and event["status"] == "denied"


def test_backend_cannot_reach_git_through_gateway(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = GitWorkspace.discover(repo)

    def unexpected_status() -> dict[str, str]:
        pytest.fail("A denied call must not run Git")

    monkeypatch.setattr(workspace, "git_status", unexpected_status)
    with pytest.raises(ToolDenied, match="git_status"):
        ToolGateway(workspace, "backend").git_status()


def test_stdio_exposes_only_status_without_role_or_path_arguments(repo: Path) -> None:
    cli(repo, "init")
    child = StdioServerParameters(command=sys.executable, args=[
        "-I", "-B", "-m", "agentnexus.interfaces.cli", "mcp", "serve", "--workspace", str(repo),
    ], env={"GIT_DIR": str(repo.parent / "wrong.git"), "GIT_WORK_TREE": str(repo.parent)})

    async def check() -> None:
        async with asyncio.timeout(30), stdio_client(child) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tool, = (await session.list_tools()).tools
            assert tool.name == "git_status" and tool.annotations.readOnlyHint is True
            redirects = await session.call_tool("git_status", {"workspace": str(repo.parent), "role": "backend"})
            assert redirects.isError and redirects.structuredContent is None
            unknown = await session.call_tool("git_diff", {})
            assert unknown.isError and unknown.structuredContent is None
            result = await session.call_tool("git_status", {})
            assert not result.isError and "changes" in result.structuredContent

    asyncio.run(check())
    event, = json.loads(cli(repo, "mcp", "events").stdout)
    assert event["tool_name"] == "git_status"


def test_mcp_status_disables_external_clean_filters(repo: Path) -> None:
    cli(repo, "init")
    (repo / ".gitattributes").write_text("README.md filter=demo\n", encoding="utf-8")
    git(repo, "config", "filter.demo.clean", "false")
    git(repo, "config", "filter.demo.required", "true")
    (repo / "README.md").write_text("different size from the committed file\n", encoding="utf-8")
    result = cli(repo, "mcp", "git-status")
    assert json.loads(result.stdout)["changes"]["README.md"] == " M"
