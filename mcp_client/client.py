"""
mcp_client/client.py
════════════════════════════════════════════════════════════════════════════
SemiAI MCP Client — Official SDK, correct async lifecycle

Uses the official `mcp` Python SDK:
  from mcp import ClientSession
  from mcp.client.sse import sse_client

The SSE transport requires:
  1. sse_client(url) opened as async context manager → (read, write) streams
  2. ClientSession(read, write) opened as async context manager → session
  3. session.initialize() handshake
  4. session.list_tools() / session.call_tool() as needed

KEY: Both context managers must stay OPEN for the lifetime of all calls.
We open them once at startup and close them at shutdown.
════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations
import sys, json, asyncio
from pathlib import Path
from typing import Any

root = Path(__file__).parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))


class MCPClient:
    """
    MCP client using the official SDK SSE transport.
    Manages the async context lifetime properly.
    """

    def __init__(self, base_url: str = "http://localhost:8090"):
        self.base_url    = base_url.rstrip("/")
        self.sse_url     = f"{self.base_url}/sse"
        self._session    = None
        self._transport  = None
        self._session_cm = None
        self._tools_cache: list[dict] | None = None
        # Fake session_id for gateway health display
        self._session_id = "sse"

    async def initialize(self, timeout: float = 15.0) -> bool:
        """Open SSE transport + session, perform MCP handshake."""
        from mcp import ClientSession
        from mcp.client.sse import sse_client

        # Open transport (keeps SSE connection alive)
        self._transport = sse_client(self.sse_url)
        read, write     = await asyncio.wait_for(
            self._transport.__aenter__(), timeout=timeout
        )

        # Open session
        self._session_cm = ClientSession(read, write)
        self._session    = await asyncio.wait_for(
            self._session_cm.__aenter__(), timeout=timeout
        )

        # Handshake
        result = await asyncio.wait_for(self._session.initialize(), timeout=timeout)
        print(f"[MCP] SSE connected to {self.sse_url}", file=sys.stderr, flush=True)
        self._session_id = "sse-ok"
        return True

    async def list_tools(self) -> list[dict]:
        if self._tools_cache is None:
            result = await asyncio.wait_for(self._session.list_tools(), timeout=15.0)
            self._tools_cache = [
                {"name": t.name, "description": getattr(t, "description", "") or ""}
                for t in result.tools
            ]
            print(f"[MCP] {len(self._tools_cache)} tools: {[t['name'] for t in self._tools_cache]}",
                  file=sys.stderr, flush=True)
        return self._tools_cache

    async def call_tool(self, name: str, arguments: dict,
                        timeout: float = 120.0) -> str:
        """Call a tool. Returns JSON string from the tool's text content."""
        result  = await asyncio.wait_for(
            self._session.call_tool(name, arguments),
            timeout=timeout,
        )
        # result.content is a list of content blocks
        texts = [
            block.text
            for block in result.content
            if hasattr(block, "text") and block.text
        ]
        return "\n".join(texts) if texts else json.dumps({"status": "ok"})

    async def close(self):
        """Close session and transport in reverse order."""
        if self._session_cm:
            try:
                await self._session_cm.__aexit__(None, None, None)
            except Exception:
                pass
        if self._transport:
            try:
                await self._transport.__aexit__(None, None, None)
            except Exception:
                pass
        self._session    = None
        self._session_cm = None
        self._transport  = None

    async def __aenter__(self):
        await self.initialize()
        return self

    async def __aexit__(self, *_):
        await self.close()


# ── Factory ───────────────────────────────────────────────────────────────────

def create_mcp_client(mode: str = "sse", url: str = "http://localhost:8090"):
    return MCPClient(base_url=url)


async def connect_mcp(url: str = "http://localhost:8090",
                      timeout: float = 10.0):
    """Connect and return (client, 'sse') or (None, 'none') on failure."""
    client = MCPClient(base_url=url)
    try:
        await client.initialize(timeout=timeout)
        tools = await client.list_tools()
        return client, "sse"
    except Exception as e:
        print(f"[MCP] connect failed: {e}", file=sys.stderr, flush=True)
        try:
            await client.close()
        except Exception:
            pass
        return None, "none"


# Backwards compat
HttpMCPClient  = MCPClient
SseMCPClient   = MCPClient
StdioMCPClient = MCPClient
connect_with_fallback = connect_mcp
