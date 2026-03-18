# SemiAI — Semiconductor Test Intelligence Platform

Full-stack AI platform for semiconductor test intelligence.  
**Arctic Light theme** · **6 local AI models** · **MCP protocol** · **Real-time WebSocket streaming**

---

## Architecture

```
Browser (Arctic Light UI)
    │
    │  WebSocket — token-by-token streaming
    ▼
API Gateway  :8080  (FastAPI)
    │
    ├──► Agent  (qwen2.5:14b via Ollama)
    │      1. Reads user question
    │      2. Selects which MCP tool(s) to call
    │      3. Calls tools via MCP Client
    │      4. Synthesises results
    │      5. Streams tokens back to UI
    │
    └──► MCP Client  ──HTTP──►  MCP Server  :8090  (FastMCP)
                                    │
                                    ├── classify_failures    →  deepseek-r1:7b
                                    ├── detect_anomalies     →  mistral:7b
                                    ├── predict_yield        →  llama3.1:8b
                                    ├── optimize_test_plan   →  gemma2:9b
                                    ├── get_equipment_health →  phi3:mini
                                    └── get_dashboard_data   →  (data only)
```

Each tool runs **two steps**:
1. **ML Engine** — deterministic computation from real data (rule-based / regression)
2. **Local LLM** — explains the computed results in natural language

---

## Local Model Assignments

| Service | Model | Reason |
|---|---|---|
| Failure Classification | `deepseek-r1:7b` | Chain-of-thought reasoning for failure trees |
| Anomaly Detection | `mistral:7b` | Fast, clean JSON, handles high query volume |
| Yield Prediction | `llama3.1:8b` | Strong causal and numerical reasoning |
| Test Optimisation | `gemma2:9b` | Sequential planning and ordering |
| Equipment Health | `phi3:mini` | Lightweight — suitable for 30-second polling |
| Agent / Orchestrator | `qwen2.5:14b` | Best local model for multi-tool agentic tasks |

---

## Quick Start

### 1 — Install Ollama
```bash
# macOS / Linux
curl -fsSL https://ollama.ai/install.sh | sh

# Windows: download from https://ollama.ai
```

### 2 — Download models
```bash
ollama pull deepseek-r1:7b
ollama pull mistral:7b
ollama pull llama3.1:8b
ollama pull gemma2:9b
ollama pull phi3:mini
ollama pull qwen2.5:14b
```
Total download: ~30 GB. Minimum RAM: 16 GB (32 GB recommended for qwen2.5:14b).

### 3 — Install Python deps
```bash
pip install -r requirements.txt
```

### 4 — Start everything

**Mac / Linux (one command):**
```bash
bash start.sh
```

**Windows:**
```
start.bat
```

**Manual (three terminals):**
```bash
# Terminal 1 — MCP Server
python mcp_server/server.py --http

# Terminal 2 — API Gateway + UI
python agent/api_gateway.py

# Open browser
open http://localhost:8080
```

---

## Project Structure

```
semiAI/
├── start.sh                    ← One-command startup (Mac/Linux)
├── start.bat                   ← One-command startup (Windows)
├── requirements.txt            ← Python dependencies
├── .env.example                ← Environment config template
│
├── config/
│   └── settings.py             ← All model assignments and ports
│
├── data/
│   └── mock_store.py           ← Mock fab data (→ replace with real DB)
│
├── services/
│   ├── ollama_client.py        ← Async Ollama wrapper (chat, stream, JSON)
│   └── ml_engines.py          ← 5 deterministic ML computation engines
│
├── mcp_server/
│   └── server.py               ← FastMCP: 6 tools, each with own model
│
├── mcp_client/
│   └── client.py               ← HTTP + stdio MCP clients
│
├── agent/
│   ├── agent.py                ← Agent: select tools → call MCP → stream
│   └── api_gateway.py         ← FastAPI: REST + WebSocket gateway
│
└── ui/
    └── index.html              ← Arctic Light dashboard + agent chat UI
```

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Serve dashboard UI |
| `GET` | `/dashboard` | Live fab data snapshot |
| `GET` | `/health` | System status + model info |
| `GET` | `/tools` | MCP tool list + model assignments |
| `POST` | `/chat` | Synchronous agent query |
| `WS` | `/ws/chat` | Streaming agent (token-by-token) |
| `GET` | `/docs` | FastAPI Swagger UI |

---

## MCP Tools

| Tool | Model | Computes | LLM Explains |
|---|---|---|---|
| `classify_failures` | deepseek-r1:7b | Failure mode, fail %, confidence, severity | Root cause, actions |
| `detect_anomalies` | mistral:7b | Sigma deviation, SPC rule violated | Likely physical cause |
| `predict_yield` | llama3.1:8b | Predicted %, CI, limiters (regression) | Yield driver narrative |
| `optimize_test_plan` | gemma2:9b | Ranked sequence, time saved (greedy sort) | Why this order is optimal |
| `get_equipment_health` | phi3:mini | Health score 0-100, grade A-F | Maintenance work orders |
| `get_dashboard_data` | none | Raw KPIs, lots, anomalies, equipment | — |

---

## Configuration

Edit `.env` to change models or ports:

```env
# Models
MODEL_FAILURE=deepseek-r1:7b
MODEL_ANOMALY=mistral:7b
MODEL_YIELD=llama3.1:8b
MODEL_TEST_OPT=gemma2:9b
MODEL_EQUIPMENT=phi3:mini
MODEL_AGENT=qwen2.5:14b

# Ports
MCP_SERVER_PORT=8090
API_GATEWAY_PORT=8080

# Ollama
OLLAMA_HOST=http://localhost:11434
```

### Use smaller models (lower RAM):
```env
MODEL_FAILURE=llama3.2:3b
MODEL_ANOMALY=qwen2.5:3b
MODEL_YIELD=llama3.2:3b
MODEL_TEST_OPT=gemma2:2b
MODEL_EQUIPMENT=qwen2.5:0.5b
MODEL_AGENT=qwen2.5:7b
```

### Use larger models (more RAM, better quality):
```env
MODEL_FAILURE=deepseek-r1:14b
MODEL_AGENT=qwen2.5:32b
```

---

## Connecting Real Data

Replace functions in `data/mock_store.py` with real queries:

```python
# Example: replace get_lot_data() with a real MES query
def get_lot_data(lot_id: str) -> dict:
    return mes_client.query(f"SELECT * FROM lots WHERE lot_id = '{lot_id}'")

# Example: replace get_active_anomalies() with real SPC stream
def get_active_anomalies() -> list[dict]:
    return spc_stream.get_active(severity_min="LOW")
```

---

## System Requirements

| Component | Minimum | Recommended |
|---|---|---|
| RAM | 16 GB | 32 GB |
| Storage | 35 GB (models) | 50 GB |
| Python | 3.10+ | 3.11+ |
| OS | Linux / macOS / Windows | Linux / macOS |
| GPU | Optional | NVIDIA 8GB+ VRAM |
