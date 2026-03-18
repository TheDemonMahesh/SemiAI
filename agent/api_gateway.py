"""
agent/api_gateway.py
════════════════════════════════════════════════════════════════════════════
SemiAI API Gateway

MCP Flow:
  1. At startup: connect to MCP server via SSE (official mcp SDK)
  2. Keep ONE client alive for the full app lifetime
  3. All /chat and /ws/chat requests reuse that client
  4. The SSE connection (and its async context) must never be closed
     between requests — that would invalidate the session

Endpoints:
  GET  /            → Dashboard UI
  GET  /dashboard   → Live fab data (no AI)
  GET  /health      → Full status: MCP + Ollama + models
  GET  /tools       → Tool list + model assignments
  POST /chat        → Sync agent query
  POST /reconnect   → Reconnect MCP after server restart
  WS   /ws/chat     → Streaming agent (token-by-token)
════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations
import sys, json, asyncio
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config.settings import settings
from agent.agent import SemiAIAgent
from mcp_client.client import MCPClient
from data.mock_store import get_dashboard_summary

# ── Global MCP client ─────────────────────────────────────────────────────────
_mcp:       MCPClient | None = None
_mcp_error: str              = ""

UI_DIR = Path(__file__).parent.parent / "ui"


# ── Connect ───────────────────────────────────────────────────────────────────

async def _connect() -> MCPClient | None:
    global _mcp, _mcp_error

    # Close existing cleanly
    if _mcp:
        try:
            await _mcp.close()
        except Exception:
            pass
        _mcp = None

    url = f"http://127.0.0.1:{settings.ports.mcp_server}"
    try:
        client = MCPClient(base_url=url)
        await client.initialize(timeout=10.0)
        tools  = await client.list_tools()
        _mcp       = client
        _mcp_error = ""
        print(f"MCP connected via SSE — {len(tools)} tools: {[t['name'] for t in tools]}",
              flush=True)
    except Exception as e:
        _mcp       = None
        _mcp_error = str(e)
        print(f"⚠   MCP not reachable: {e}", flush=True)
    return _mcp


async def _get_mcp() -> MCPClient | None:
    global _mcp
    if _mcp and _mcp._session:
        return _mcp
    return await _connect()


# ── Ollama health ─────────────────────────────────────────────────────────────

async def _ollama_health() -> dict:
    try:
        async with httpx.AsyncClient(timeout=5.0) as h:
            r = await h.get(f"{settings.ollama.base_url}/api/tags")
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
            return {"status": "online", "models": models}
    except Exception as e:
        return {"status": "offline", "error": str(e)}


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("SemiAI Gateway starting...", flush=True)

    # Check Ollama
    ol = await _ollama_health()
    if ol["status"] == "online":
        print(f"Ollama — models: {ol['models']}", flush=True)
    else:
        print(f"⚠   Ollama offline: {ol.get('error','')}", flush=True)

    # Connect to MCP
    await _connect()

    yield  # ← app runs

    # Shutdown
    if _mcp:
        await _mcp.close()
    print("Gateway stopped", flush=True)


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="SemiAI", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware,
                   allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
if UI_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/")
async def root():
    idx = UI_DIR / "index.html"
    return HTMLResponse(idx.read_text()) if idx.exists() else {"status": "running"}


@app.get("/dashboard")
async def dashboard():
    return get_dashboard_summary()


@app.get("/health")
async def health():
    mcp  = await _get_mcp()
    ol   = await _ollama_health()
    tools = []
    if mcp:
        try:
            tools = await mcp.list_tools()
        except Exception:
            pass
    return {
        "status":        "ok",
        "mcp_connected": mcp is not None,
        "mcp": {
            "connected": mcp is not None,
            "mode":      "sse",
            "url":       f"http://127.0.0.1:{settings.ports.mcp_server}",
            "tools":     len(tools),
            "error":     _mcp_error if not mcp else None,
        },
        "ollama":      ol,
        "agent_model": settings.models.ui_agent,
        "models": {
            "agent":     settings.models.ui_agent,
            "failure":   settings.models.failure_classification,
            "anomaly":   settings.models.anomaly_detection,
            "yield":     settings.models.yield_prediction,
            "test_opt":  settings.models.test_optimization,
            "equipment": settings.models.equipment_health,
        },
    }


@app.get("/tools")
async def tools_list():
    mcp = await _get_mcp()
    raw = []
    if mcp:
        try:
            raw = await mcp.list_tools()
        except Exception:
            pass
    return {
        "mcp_connected": mcp is not None,
        "tools": [{"name": t["name"], "description": t.get("description","")[:80]} for t in raw],
        "model_assignments": {
            "classify_failures":    settings.models.failure_classification,
            "detect_anomalies":     settings.models.anomaly_detection,
            "predict_yield":        settings.models.yield_prediction,
            "optimize_test_plan":   settings.models.test_optimization,
            "get_equipment_health": settings.models.equipment_health,
            "get_dashboard_data":   "no model",
            "agent":                settings.models.ui_agent,
        },
    }


@app.post("/reconnect")
async def reconnect():
    mcp = await _connect()
    tools = []
    if mcp:
        try:
            tools = await mcp.list_tools()
        except Exception:
            pass
    return {
        "connected": mcp is not None,
        "tools":     len(tools),
        "error":     _mcp_error if not mcp else None,
    }


# ── REST chat ─────────────────────────────────────────────────────────────────

class ChatReq(BaseModel):
    message: str


@app.post("/chat")
async def chat(req: ChatReq):
    mcp   = await _get_mcp()
    agent = SemiAIAgent(mcp_client=mcp)
    return await agent.run(req.message)


# ── WebSocket streaming ───────────────────────────────────────────────────────

@app.websocket("/ws/chat")
async def ws_chat(ws: WebSocket):
    await ws.accept()
    mcp = await _get_mcp()
    try:
        while True:
            data = json.loads(await ws.receive_text())
            msg  = data.get("message", "").strip()
            if not msg:
                continue
            agent = SemiAIAgent(mcp_client=mcp)
            async for event in agent.stream(msg):
                await ws.send_text(json.dumps(event))
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_text(json.dumps({"type":"error","data":{"message":str(e)}}))
        except Exception:
            pass


# ── Entry ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"🌐  http://0.0.0.0:{settings.ports.api_gateway}")
    print(f"    MCP → http://127.0.0.1:{settings.ports.mcp_server}/sse")
    uvicorn.run(app, host="0.0.0.0", port=settings.ports.api_gateway, log_level="info")
