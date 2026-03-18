#!/usr/bin/env bash
# ═══════════════════════════════════════════════════
#  SemiAI — Start Script
#  2 models: tinyllama + qwen2.5:0.5b (~1 GB total)
#  MCP: SSE transport via official mcp SDK
# ═══════════════════════════════════════════════════
set -e

C='\033[0;36m'; G='\033[0;32m'; Y='\033[1;33m'; R='\033[0;31m'; N='\033[0m'

export OLLAMA_NUM_GPU=0
export CUDA_VISIBLE_DEVICES=""
export OLLAMA_HOST="http://127.0.0.1:11434"

GW_PORT=${API_GATEWAY_PORT:-8080}
MCP_PORT=${MCP_SERVER_PORT:-8090}

echo -e "${C}"
echo "  ███████╗███████╗███╗   ███╗██╗  █████╗ ██╗"
echo "  ██╔════╝██╔════╝████╗ ████║██║ ██╔══██╗██║"
echo "  ███████╗█████╗  ██╔████╔██║██║ ███████║██║"
echo "  ╚════██║██╔══╝  ██║╚██╔╝██║██║ ██╔══██║██║"
echo "  ███████║███████╗██║ ╚═╝ ██║██║ ██║  ██║██║"
echo "  ╚══════╝╚══════╝╚═╝     ╚═╝╚═╝ ╚═╝  ╚═╝╚═╝"
echo -e "${N}"
echo "  Semiconductor Test Intelligence Platform"
echo -e "  2 models · CPU only · SSE MCP"
echo ""

# ─── .env ────────────────────────────────────────
[ ! -f .env ] && cp .env.example .env && echo -e "${G}✅  .env created${N}"
source .env 2>/dev/null || true

# ─── Python ──────────────────────────────────────
command -v python3 &>/dev/null || { echo -e "${R}❌  python3 required${N}"; exit 1; }

# ─── Ollama install ───────────────────────────────
if ! command -v ollama &>/dev/null; then
    echo -e "${Y}⚠  Installing Ollama...${N}"
    curl -fsSL https://ollama.ai/install.sh | sh
    export PATH="$PATH:/usr/local/bin"
fi

# ─── Start Ollama ────────────────────────────────
if ! curl -sf http://127.0.0.1:11434/api/tags -o /dev/null 2>/dev/null; then
    echo -e "${C}▶  Starting Ollama (CPU)...${N}"
    OLLAMA_NUM_GPU=0 CUDA_VISIBLE_DEVICES="" ollama serve &>/tmp/ollama.log &
    for i in $(seq 1 20); do
        sleep 1
        curl -sf http://127.0.0.1:11434/api/tags -o /dev/null 2>/dev/null && break
    done
    echo -e "${G}✅  Ollama ready${N}"
else
    echo -e "${G}✅  Ollama running${N}"
fi

# ─── Python deps ─────────────────────────────────
echo -e "${C}📦  Installing Python deps...${N}"
pip install -r requirements.txt -q --break-system-packages 2>/dev/null \
    || pip install -r requirements.txt -q

# ─── Models ──────────────────────────────────────
echo ""
echo -e "${C}🤖  Models (2 total):${N}"
for model in "tinyllama" "qwen2.5:0.5b"; do
    base="${model%%:*}"
    if ollama list 2>/dev/null | grep -q "$base"; then
        echo -e "   ${G}✓${N}  $model"
    else
        echo -e "   ${C}↓${N}  Pulling $model ..."
        OLLAMA_NUM_GPU=0 ollama pull "$model"
        echo -e "   ${G}✓${N}  $model done"
    fi
done

# ─── MCP Server ──────────────────────────────────
echo ""
echo -e "${C}🔧  MCP Server (port $MCP_PORT)...${N}"

# Kill any leftover
pkill -f "mcp_server/server.py" 2>/dev/null || true
sleep 1

OLLAMA_NUM_GPU=0 python3 mcp_server/server.py --port "$MCP_PORT" \
    > /tmp/mcp_server.log 2>&1 &
MCP_PID=$!

# Wait for /sse to return 200 — this means server is ready
echo -n "   waiting"
MCP_READY=0
for i in $(seq 1 30); do
    sleep 1
    # Check /sse returns 200 (FastMCP SSE endpoint)
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" \
             "http://127.0.0.1:${MCP_PORT}/sse" --max-time 1 2>/dev/null || echo "000")
    if [ "$STATUS" = "200" ]; then
        MCP_READY=1
        echo ""
        echo -e "${G}✅  MCP Server ready (SSE /sse → 200)${N}"
        break
    fi
    echo -n "."
done

if [ "$MCP_READY" = "0" ]; then
    echo ""
    echo -e "${Y}⚠  MCP Server slow — last log:${N}"
    tail -3 /tmp/mcp_server.log 2>/dev/null | sed 's/^/   /'
fi

# ─── API Gateway ─────────────────────────────────
echo -e "${C}🌐  API Gateway (port $GW_PORT)...${N}"

# Give MCP server 1 more second to fully initialise
sleep 1

python3 agent/api_gateway.py > /tmp/gateway.log 2>&1 &
GW_PID=$!

# Wait for gateway /health
echo -n "   waiting"
for i in $(seq 1 15); do
    sleep 1
    if curl -sf "http://127.0.0.1:${GW_PORT}/health" -o /dev/null 2>/dev/null; then
        echo ""
        # Parse health
        H=$(curl -s "http://127.0.0.1:${GW_PORT}/health" 2>/dev/null)
        MCP_S=$(python3 -c "
import sys,json
d=json.loads(sys.stdin.read())
m=d.get('mcp',{})
if m.get('connected'):
    print(f'✅ connected  tools: {m.get(\"tools\",0)}')
else:
    print(f'⚠  not connected: {str(m.get(\"error\",\"\"))[:60]}')
" <<< "$H" 2>/dev/null || echo "?")
        OL_S=$(python3 -c "
import sys,json
d=json.loads(sys.stdin.read())
o=d.get('ollama',{})
print('✅ online  models: '+str(o.get('models',[])))
" <<< "$H" 2>/dev/null || echo "?")
        echo -e "   MCP:    ${MCP_S}"
        echo -e "   Ollama: ${OL_S}"
        break
    fi
    echo -n "."
done
echo ""

# ─── Ready ───────────────────────────────────────
echo -e "${G}══════════════════════════════════════════════${N}"
echo -e "${G}  ✅  SemiAI is running!${N}"
echo -e "${G}══════════════════════════════════════════════${N}"
echo ""
echo -e "  Dashboard  →  ${C}http://localhost:${GW_PORT}${N}"
echo -e "  Health     →  ${C}http://localhost:${GW_PORT}/health${N}"
echo ""
echo -e "  Logs:"
echo -e "    MCP:     tail -f /tmp/mcp_server.log"
echo -e "    Gateway: tail -f /tmp/gateway.log"
echo ""
echo -e "  If MCP not connected: ${Y}curl -X POST http://localhost:${GW_PORT}/reconnect${N}"
echo ""
echo -e "  Press ${Y}Ctrl+C${N} to stop"

trap "kill $MCP_PID $GW_PID 2>/dev/null; echo -e '${Y}Stopped.${N}'" EXIT
wait
