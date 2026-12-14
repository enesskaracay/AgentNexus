"""Expose the Reviewer Git status tool over local MCP stdio."""

from asyncio import timeout
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import McpError

from agentnexus.agents.registry import AgentRegistry
from agentnexus.domain.errors import AgentNexusError, ToolDenied
from agentnexus.harness.tools import ToolGateway
from agentnexus.interfaces.tool_hooks import log_tool_completion
from agentnexus.workspace.git import GitWorkspace, scoped_git_environment


GIT_STATUS = types.Tool(
    name="git_status",
    description="Read changed paths and their Git porcelain status in the launch workspace.",
    inputSchema={"type": "object", "additionalProperties": False},
    outputSchema={
        "type": "object", "required": ["changes"], "additionalProperties": False,
        "properties": {"changes": {"type": "object", "additionalProperties": {"type": "string"}}},
    },
    annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False),
)


def create_server(path: Path, role: str) -> Server:
    requested = path.resolve()
    workspace = GitWorkspace.discover(requested, env=scoped_git_environment())
    if requested != workspace.root:
        raise AgentNexusError("Pass the root of the target Git repository to the MCP server.")
    manifest = AgentRegistry(workspace).require(role)
    tools = ToolGateway(workspace, manifest.id, permissions=manifest.permissions)
    server = Server("agentnexus-reviewer")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [GIT_STATUS]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> dict | types.CallToolResult:
        if name != GIT_STATUS.name:
            return _error("Unknown tool.")
        try:
            with log_tool_completion(workspace, GIT_STATUS.name, manifest.id):
                return {"changes": tools.git_status()}
        except ToolDenied as exc:
            return _error(str(exc))
        except (AgentNexusError, OSError):
            return _error("Could not read Git status for the launch workspace.")

    return server


async def serve(path: Path, role: str) -> None:
    server = create_server(path, role)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


async def read_status(path: Path, role: str) -> dict:
    server = StdioServerParameters(command=sys.executable, args=[
        "-I", "-B", "-m", "agentnexus.interfaces.cli", "mcp", "serve", "--workspace", str(path.resolve()),
        "--role", role,
    ])
    try:
        async with timeout(45), stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(GIT_STATUS.name, {})
    except (McpError, ExceptionGroup, OSError, TimeoutError) as exc:
        raise AgentNexusError("Could not complete the local MCP request.") from exc
    if result.isError:
        error = next((item.text for item in result.content if isinstance(item, types.TextContent)), None)
        raise AgentNexusError(error or "MCP Git status failed.")
    if result.structuredContent is None:
        raise AgentNexusError("MCP Git status returned no structured result.")
    return result.structuredContent


def _error(message: str) -> types.CallToolResult:
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=message)])
