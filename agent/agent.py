"""
agent/agent.py
════════════════════════════════════════════════════════════════════════════
SemiAI Agent

Models used:
  tinyllama    → failure classification, anomaly detection
  qwen2.5:0.5b → yield, test optimisation, equipment, synthesis

Flow:
  1. Keyword routing (fast, reliable — no JSON needed from LLM)
  2. Call MCP tools via SSE client
  3. Compact result summary (~80 tokens) → qwen2.5:0.5b synthesises
  4. Stream tokens back to UI

Streaming WebSocket events:
  {type:"status",    data:{message}}
  {type:"tool_plan", data:{reasoning, tools}}
  {type:"tool_start",data:{tool, model, args}}
  {type:"tool_done", data:{tool, model, summary}}
  {type:"token",     data:{token}}
  {type:"done",      data:{tools_used, model}}
  {type:"error",     data:{message}}
════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations
import sys, json
from pathlib import Path
from typing import AsyncGenerator

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import settings
from services.ollama_client import get_client

# ── Model map per tool ────────────────────────────────────────────────────────

TOOL_MODELS = {
    "classify_failures":    settings.models.failure_classification,   # tinyllama
    "detect_anomalies":     settings.models.anomaly_detection,        # tinyllama
    "predict_yield":        settings.models.yield_prediction,         # qwen2.5:0.5b
    "optimize_test_plan":   settings.models.test_optimization,        # qwen2.5:0.5b
    "get_equipment_health": settings.models.equipment_health,         # qwen2.5:0.5b
    "get_dashboard_data":   "data_only",
}

# ── Keyword routing ───────────────────────────────────────────────────────────

ROUTES = [
    (["fail", "defect", "sram", "vth", "root cause", "die fail", "classify"],
     "classify_failures",
     {"lot_id": "LOT-2026-0312", "depth": "full"}),

    (["anomaly", "anomalies", "drift", "spc", "excursion", "alert", "sensor"],
     "detect_anomalies",
     {"equipment_id": "all", "time_window_hours": 2.0}),

    (["yield", "predict", "forecast", "yield drop", "yield loss", "lot performance"],
     "predict_yield",
     {"lot_id": "LOT-2026-0312", "forecast_horizon_hours": 24}),

    (["test plan", "test time", "coverage", "throughput", "optimis", "optimiz", "sequence"],
     "optimize_test_plan",
     {"test_plan_id": "TP_LOGIC_28NM_V4.2", "strategy": "balanced", "target_coverage_pct": 98.0}),

    (["equipment", "health", "maintenance", "pm ", "tester", "handler", "fleet", "degrad"],
     "get_equipment_health",
     {"equipment_id": "all", "include_work_order": False}),
]

DEFAULT_TOOL = ("get_dashboard_data", {"section": "all"})


def keyword_route(text: str) -> list[dict]:
    """Route a question to one or more tools by keyword matching."""
    t     = text.lower()
    tools = []
    seen  = set()
    for keywords, tool_name, default_args in ROUTES:
        if any(kw in t for kw in keywords) and tool_name not in seen:
            tools.append({"name": tool_name, "args": default_args.copy()})
            seen.add(tool_name)
    if not tools:
        tools.append({"name": DEFAULT_TOOL[0], "args": DEFAULT_TOOL[1].copy()})
    return tools


# ── Result compactor ──────────────────────────────────────────────────────────

def compact(tool_name: str, result: dict) -> str:
    """
    Convert full tool JSON into ~60-token summary.
    Small models (0.5b) can't process 3KB JSON — this makes synthesis reliable.
    """
    if "error" in result:
        return f"{tool_name}: ERROR — {result['error']}"

    if tool_name == "classify_failures":
        return (
            f"Failure: mode={result.get('failure_mode','?')} "
            f"severity={result.get('severity','?')} "
            f"fail_pct={result.get('fail_pct','?')}% "
            f"yield_impact=-{result.get('yield_impact_pct','?')}% "
            f"cause={result.get('root_cause', result.get('root_cause_explanation','?'))[:80]} "
            f"actions={result.get('recommended_actions',result.get('actions',[]))[:2]}"
        )
    if tool_name == "detect_anomalies":
        anoms = result.get("anomalies", [])
        top   = [f"{a.get('equipment_id','?')}:{a.get('parameter','?')} {a.get('sigma_deviation','?')}σ [{a.get('severity','?')}]"
                 for a in anoms[:3]]
        return (f"Anomalies: count={result.get('anomaly_count',0)} "
                f"risk={result.get('overall_risk','?')} "
                f"action={result.get('immediate_action','?')} "
                f"top={top}")
    if tool_name == "predict_yield":
        return (f"Yield: current={result.get('current_yield_pct','?')}% "
                f"predicted={result.get('predicted_yield_pct','?')}% "
                f"trend={result.get('trend','?')} "
                f"on_track={result.get('on_track','?')} "
                f"explanation={result.get('explanation','?')[:80]}")
    if tool_name == "optimize_test_plan":
        return (f"Test: {result.get('original_tests',result.get('original_test_count','?'))}"
                f"→{result.get('optimized_tests',result.get('optimized_test_count','?'))} tests "
                f"saved={result.get('time_reduction_pct','?')}% "
                f"coverage={result.get('coverage_pct','?')}% "
                f"summary={result.get('summary',result.get('optimisation_summary','?'))[:80]}")
    if tool_name == "get_equipment_health":
        fs    = result.get("fleet_summary", {})
        units = result.get("units", [])
        worst = sorted(units, key=lambda u: u.get("health_score", 100))[:3]
        wstr  = [f"{u.get('equipment_id','?')}:{u.get('health_score','?')}%({u.get('grade','?')})" for u in worst]
        return (f"Equipment: avg={fs.get('avg_health','?')}% "
                f"critical={fs.get('critical',fs.get('critical_count',0))} "
                f"attention={fs.get('attention',fs.get('attention_count',0))} "
                f"worst={wstr} "
                f"assessment={result.get('fleet_assessment','?')[:80]}")
    if tool_name == "get_dashboard_data":
        kpis = result.get("kpis", {})
        return (f"Dashboard: yield={kpis.get('current_yield_pct','?')}% "
                f"failures={kpis.get('total_failures_1h','?')}/hr "
                f"anomalies={kpis.get('active_anomalies','?')} "
                f"equip_health={kpis.get('equipment_avg_health','?')}% "
                f"coverage={kpis.get('test_coverage_pct','?')}%")
    return f"{tool_name}: {json.dumps(result)[:200]}"


def tool_display_summary(tool_name: str, result: dict) -> str:
    """Short one-line summary shown in the flow panel tool card."""
    if "error" in result:
        return f"Error: {result['error']}"
    if tool_name == "classify_failures":
        return (f"Mode: {result.get('failure_mode','?')}  "
                f"Severity: {result.get('severity','?')}  "
                f"Fail: {result.get('fail_pct','?')}%  "
                f"Model: {result.get('model_used','?')}")
    if tool_name == "detect_anomalies":
        return (f"{result.get('anomaly_count',0)} anomalies  "
                f"Risk: {result.get('overall_risk','?')}  "
                f"Model: {result.get('model_used','?')}")
    if tool_name == "predict_yield":
        return (f"Predicted: {result.get('predicted_yield_pct','?')}%  "
                f"Trend: {result.get('trend','?')}  "
                f"On-track: {result.get('on_track','?')}  "
                f"Model: {result.get('model_used','?')}")
    if tool_name == "optimize_test_plan":
        orig = result.get('original_tests', result.get('original_test_count','?'))
        opt  = result.get('optimized_tests', result.get('optimized_test_count','?'))
        return (f"Tests: {orig}→{opt}  "
                f"Saved: {result.get('time_reduction_pct','?')}%  "
                f"Model: {result.get('model_used','?')}")
    if tool_name == "get_equipment_health":
        fs = result.get("fleet_summary", {})
        return (f"Avg health: {fs.get('avg_health','?')}%  "
                f"Critical: {fs.get('critical', fs.get('critical_count',0))}  "
                f"Model: {result.get('model_used','?')}")
    if tool_name == "get_dashboard_data":
        k = result.get("kpis", {})
        return (f"Yield: {k.get('current_yield_pct','?')}%  "
                f"Anomalies: {k.get('active_anomalies','?')}  "
                f"Failures: {k.get('total_failures_1h','?')}/hr")
    return "Result received"


# ── Agent ─────────────────────────────────────────────────────────────────────

class SemiAIAgent:

    def __init__(self, mcp_client=None):
        self.mcp    = mcp_client
        self.model  = settings.models.ui_agent
        self.ollama = get_client()

    async def _call_tool(self, name: str, args: dict) -> dict:
        if self.mcp is None:
            return {"error": "MCP not connected", "tool": name}
        try:
            raw = await self.mcp.call_tool(name, args, timeout=120.0)
            return json.loads(raw) if raw else {}
        except Exception as e:
            print(f"[Agent] tool {name} error: {e}", file=sys.stderr, flush=True)
            return {"error": str(e), "tool": name}

    async def stream(self, user_input: str) -> AsyncGenerator[dict, None]:
        # 1. Route
        tools = keyword_route(user_input)
        reasoning = f"keyword routing: {[t['name'] for t in tools]}"

        yield {"type": "status", "data": {"message": "Routing query..."}}
        yield {"type": "tool_plan", "data": {"reasoning": reasoning,
                                              "tools": [t["name"] for t in tools]}}

        # 2. Call each tool
        results = []
        for spec in tools:
            name  = spec["name"]
            args  = spec["args"]
            model = TOOL_MODELS.get(name, self.model)

            yield {"type": "tool_start", "data": {"tool": name, "model": model, "args": args}}

            result = await self._call_tool(name, args)
            results.append({"tool": name, "model": model, "result": result})

            yield {"type": "tool_done", "data": {
                "tool":    name,
                "model":   model,
                "summary": tool_display_summary(name, result),
                "result":  result,
            }}

        if not results:
            yield {"type": "error", "data": {"message": "No tools selected."}}
            return

        # 3. Synthesise — compact results so small model can handle them
        compact_data = "\n".join(compact(r["tool"], r["result"]) for r in results)
        prompt = f"Question: {user_input}\n\nData:\n{compact_data}\n\nAnswer (2-4 sentences, cite numbers):"

        yield {"type": "status", "data": {"message": f"Synthesising with {self.model}..."}}

        async for token in self.ollama.stream_tokens(
            model    = self.model,
            messages = [{"role": "user", "content": prompt}],
            system   = "You are SemiAI. Answer the question using the data provided. Be specific with numbers. Keep it concise.",
        ):
            yield {"type": "token", "data": {"token": token}}

        yield {"type": "done", "data": {
            "tools_used": [r["tool"] for r in results],
            "model":      self.model,
        }}

    async def run(self, user_input: str) -> dict:
        """Non-streaming REST endpoint."""
        tools   = keyword_route(user_input)
        results = []
        for spec in tools:
            r = await self._call_tool(spec["name"], spec["args"])
            results.append({"tool": spec["name"], "model": TOOL_MODELS.get(spec["name"],"?"), "result": r})

        compact_data = "\n".join(compact(r["tool"], r["result"]) for r in results)
        prompt  = f"Question: {user_input}\n\nData:\n{compact_data}\n\nAnswer:"

        try:
            answer = await self.ollama.chat(
                model    = self.model,
                messages = [{"role": "user", "content": prompt}],
                system   = "Answer using the data. Cite numbers. Be concise.",
                temperature=0.1,
            )
        except Exception as e:
            answer = compact_data  # fallback: return raw data

        return {
            "question":    user_input,
            "tool_results":results,
            "answer":      answer,
            "model":       self.model,
        }
