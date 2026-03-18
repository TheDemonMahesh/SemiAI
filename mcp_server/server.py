
"""
mcp_server/server.py — SemiAI MCP Server
Tools use flat kwargs (no params wrapper) — required by FastMCP SDK.
2 models: tinyllama + qwen2.5:0.5b
"""
from __future__ import annotations
import sys, json
from pathlib import Path
from dataclasses import asdict
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from mcp.server.fastmcp import FastMCP
from config.settings import settings
from services.ollama_client import get_client, _extract_json
from services.ml_engines import (
    compute_failure_classification, compute_anomaly_detection,
    compute_yield_prediction, compute_test_optimization,
    compute_equipment_health,
)
from data.mock_store import (
    get_lot_data, get_failure_history, get_process_params,
    get_active_anomalies, get_equipment_fleet,
    get_test_plan, get_dashboard_summary,
)

mcp = FastMCP(name="semiconductor_test_mcp",
              host="0.0.0.0", port=settings.ports.mcp_server)

# ── LLM helper ────────────────────────────────────────────────────────────────

async def _llm(model: str, prompt: str, fallback: dict) -> dict:
    try:
        raw = await get_client().chat(
            model=model,
            messages=[{"role":"user","content":prompt}],
            system="Semiconductor expert. Reply ONLY with the JSON object. No markdown.",
            temperature=0.0,
        )
        parsed = _extract_json(raw)
        if parsed:
            return {**fallback, **{k:v for k,v in parsed.items() if v not in (None,"",[])} }
    except Exception as e:
        print(f"[LLM {model}] {e}", file=sys.stderr, flush=True)
    return fallback

# ── Tool 1 ────────────────────────────────────────────────────────────────────

@mcp.tool(name="classify_failures")
async def classify_failures(
    lot_id:   str           = "LOT-2026-0312",
    wafer_id: Optional[str] = None,
    depth:    str           = "full",
) -> str:
    """Classify die failure modes. Returns failure_mode, severity, fail_pct, root_cause."""
    c  = compute_failure_classification(
           get_lot_data(lot_id), get_failure_history(lot_id), get_process_params(lot_id))
    fb = {"root_cause": c.computed_root_cause,
          "actions":    ["Hold lot", "Review wafer map", "Check equipment"],
          "escalate":   c.severity in ("CRITICAL","HIGH")}
    llm = await _llm(
        settings.models.failure_classification,
        f"Lot {lot_id}: mode={c.matched_mode} sev={c.severity} fail%={c.fail_pct} "
        f"cause={c.computed_root_cause[:60]}\n"
        '{"root_cause":"1 sentence","actions":["a1","a2","a3"],"escalate":false}',
        fb)
    return json.dumps({
        "lot_id":              c.lot_id,
        "failure_mode":        c.matched_mode,
        "category":            c.category,
        "severity":            c.severity,
        "fail_count":          c.fail_count,
        "total_tested":        c.total_tested,
        "fail_pct":            c.fail_pct,
        "yield_impact_pct":    c.yield_impact_pct,
        "confidence":          c.confidence,
        "bitmap_pattern":      c.bitmap_pattern,
        "root_cause":          llm.get("root_cause", fb["root_cause"]),
        "recommended_actions": llm.get("actions",    fb["actions"]),
        "requires_escalation": llm.get("escalate",   fb["escalate"]),
        "model_used":          settings.models.failure_classification,
    })

# ── Tool 2 ────────────────────────────────────────────────────────────────────

@mcp.tool(name="detect_anomalies")
async def detect_anomalies(
    equipment_id:      str           = "all",
    time_window_hours: float         = 2.0,
    severity_filter:   Optional[str] = None,
) -> str:
    """Detect sensor anomalies on ATE equipment. Returns count, risk level, anomaly list."""
    raw = get_active_anomalies()
    if equipment_id != "all":
        raw = [a for a in raw if a["equipment"] == equipment_id]
    if severity_filter:
        raw = [a for a in raw if a.get("severity","").upper() == severity_filter.upper()]

    computed = compute_anomaly_detection(raw)
    items    = [asdict(a) for a in computed]

    if not items:
        return json.dumps({"equipment_id":equipment_id, "anomaly_count":0,
                           "overall_risk":"Normal", "anomalies":[],
                           "model_used":settings.models.anomaly_detection})

    sev_rank = {"CRITICAL":0,"HIGH":1,"MEDIUM":2,"LOW":3}
    top_sev  = min(items, key=lambda x: sev_rank.get(x["severity"],4))["severity"]
    risk_map = {"CRITICAL":"Critical","HIGH":"High","MEDIUM":"Elevated","LOW":"Normal"}
    fb  = {"risk": risk_map.get(top_sev,"Normal"),
           "action": f"Investigate {top_sev.lower()} anomalies"}
    llm = await _llm(
        settings.models.anomaly_detection,
        f"Anomalies: {[{'id':a['anomaly_id'],'param':a['parameter'],'sigma':a['sigma_deviation'],'sev':a['severity']} for a in items[:4]]}\n"
        '{"risk":"Elevated","action":"1 sentence SPC action"}',
        fb)
    return json.dumps({
        "equipment_id":    equipment_id,
        "anomaly_count":   len(items),
        "highest_severity":top_sev,
        "overall_risk":    llm.get("risk",  fb["risk"]),
        "immediate_action":llm.get("action",fb["action"]),
        "anomalies":       items,
        "model_used":      settings.models.anomaly_detection,
    })

# ── Tool 3 ────────────────────────────────────────────────────────────────────

@mcp.tool(name="predict_yield")
async def predict_yield(
    lot_id:                  str  = "LOT-2026-0312",
    forecast_horizon_hours:  int  = 24,
    include_recommendations: bool = True,
) -> str:
    """Predict lot yield via process parameter regression. Returns predicted_yield_pct, trend, limiters."""
    lot = get_lot_data(lot_id)
    c   = compute_yield_prediction(
            lot, get_process_params(lot_id),
            get_active_anomalies(), forecast_horizon_hours)
    fb  = {"explanation": f"Yield {c.predicted_yield_pct}% via regression. Trend: {c.trend}.",
           "recommendations": [{"action":"Review etch uniformity","gain_pct":0.5}]}
    llm = await _llm(
        settings.models.yield_prediction,
        f"Yield: current={c.current_yield_pct}% predicted={c.predicted_yield_pct}% "
        f"trend={c.trend} on_track={c.on_track}\n"
        '{"explanation":"1 sentence","recommendations":[{"action":"...","gain_pct":0.5}]}',
        fb)
    return json.dumps({
        "lot_id":              c.lot_id,
        "current_yield_pct":   c.current_yield_pct,
        "predicted_yield_pct": c.predicted_yield_pct,
        "confidence_low":      c.confidence_interval_low,
        "confidence_high":     c.confidence_interval_high,
        "trend":               c.trend,
        "on_track":            c.on_track,
        "target_yield_pct":    lot.get("target_yield_pct", 92.0),
        "anomaly_penalty_pct": c.anomaly_penalty_pct,
        "yield_limiters":      c.yield_limiters[:5],
        "explanation":         llm.get("explanation",     fb["explanation"]),
        "recommendations":     llm.get("recommendations", fb["recommendations"]) if include_recommendations else [],
        "model_used":          settings.models.yield_prediction,
    })

# ── Tool 4 ────────────────────────────────────────────────────────────────────

@mcp.tool(name="optimize_test_plan")
async def optimize_test_plan(
    test_plan_id:        str   = "TP_LOGIC_28NM_V4.2",
    target_coverage_pct: float = 98.0,
    strategy:            str   = "balanced",
) -> str:
    """Optimise ATE test sequence. Returns time_reduction_pct, ranked sequence, removed tests."""
    c   = compute_test_optimization(
            get_test_plan(test_plan_id), strategy, target_coverage_pct)
    fb  = {"summary": f"Saved {c.time_reduction_pct:.1f}%. Coverage {c.estimated_coverage_pct:.1f}%.",
           "risk":    "Monitor coverage on first production run."}
    llm = await _llm(
        settings.models.test_optimization,
        f"Test opt: {c.original_test_count}→{c.optimized_test_count} "
        f"saved={c.time_reduction_pct:.1f}% coverage={c.estimated_coverage_pct:.1f}%\n"
        '{"summary":"1 sentence","risk":"1 sentence"}',
        fb)
    return json.dumps({
        "test_plan_id":       c.plan_id,
        "original_tests":     c.original_test_count,
        "optimized_tests":    c.optimized_test_count,
        "original_time_sec":  c.original_time_sec,
        "optimized_time_sec": c.optimized_time_sec,
        "time_reduction_pct": c.time_reduction_pct,
        "coverage_pct":       c.estimated_coverage_pct,
        "strategy":           strategy,
        "top_10_sequence":    c.ranked_sequence[:10],
        "removed_tests":      c.removed_tests,
        "summary":            llm.get("summary", fb["summary"]),
        "risk_note":          llm.get("risk",    fb["risk"]),
        "model_used":         settings.models.test_optimization,
    })

# ── Tool 5 ────────────────────────────────────────────────────────────────────

@mcp.tool(name="get_equipment_health")
async def get_equipment_health(
    equipment_id:       str  = "all",
    include_work_order: bool = False,
) -> str:
    """Score equipment health 0-100. Returns health scores, grades, priority maintenance actions."""
    fleet   = get_equipment_fleet()
    targets = fleet if equipment_id=="all" else [e for e in fleet if e["id"]==equipment_id]
    if not targets:
        return json.dumps({"error": f"Equipment '{equipment_id}' not found"})

    units = [{"fleet":e, "c":compute_equipment_health(e["id"],e)} for e in targets]
    avg   = round(sum(u["c"].health_score for u in units)/len(units), 1)

    fb = {
        "assessment": (
            f"{len(units)} units, avg health {avg:.0f}%. " +
            ("Needs attention: " + ", ".join(u["fleet"]["id"] for u in units if u["c"].health_score<75) + "."
             if any(u["c"].health_score<75 for u in units) else "All units nominal.")
        ),
        "priority": [
            {"id": u["fleet"]["id"],
             "action": f"PM due in {u['fleet'].get('pm_due_days',30)}d",
             "urgency": "Immediate" if u["c"].health_score<60 else "7d"}
            for u in units if u["c"].health_score<75
        ],
    }
    llm = await _llm(
        settings.models.equipment_health,
        f"Fleet: {[{'id':u['fleet']['id'],'h':u['c'].health_score,'g':u['c'].grade,'alerts':u['fleet'].get('alerts',0)} for u in units]}\n"
        '{"assessment":"1 sentence","priority":[{"id":"...","action":"...","urgency":"7d"}]}',
        fb)

    result_units = [
        {"equipment_id":  u["c"].equipment_id,
         "type":          u["fleet"].get("type","ATE"),
         "health_score":  u["c"].health_score,
         "grade":         u["c"].grade,
         "pm_due_days":   u["fleet"].get("pm_due_days",30),
         "alerts":        u["fleet"].get("alerts",0)}
        for u in units
    ]
    return json.dumps({
        "equipment_id": equipment_id,
        "fleet_summary": {
            "total":     len(result_units),
            "avg_health":avg,
            "critical":  sum(1 for u in result_units if u["health_score"]<60),
            "attention": sum(1 for u in result_units if 60<=u["health_score"]<75),
        },
        "units":            result_units,
        "fleet_assessment": llm.get("assessment", fb["assessment"]),
        "priority_actions": llm.get("priority",   fb["priority"]),
        "model_used":       settings.models.equipment_health,
    })

# ── Tool 6 ────────────────────────────────────────────────────────────────────

@mcp.tool(name="get_dashboard_data")
async def get_dashboard_data(section: str = "all") -> str:
    """Live dashboard snapshot — no AI, pure data. Sections: all|kpis|lots|anomalies|equipment|yield_trend"""
    data = get_dashboard_summary()
    if section == "all":
        return json.dumps(data)
    return json.dumps({section: data.get(section, {})})

# ── Entry ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--port",  type=int, default=settings.ports.mcp_server)
    p.add_argument("--host",  type=str, default="0.0.0.0")
    p.add_argument("--stdio", action="store_true")
    args = p.parse_args()

    print(f"\n  SemiAI MCP Server", file=sys.stderr)
    print(f"  Models : {settings.models.failure_classification} / {settings.models.yield_prediction}", file=sys.stderr)
    print(f"  SSE    : http://{args.host}:{args.port}/sse\n", file=sys.stderr)

    if args.stdio:
        mcp.run(transport="stdio")
    else:
        try:
            mcp.settings.host = args.host
            mcp.settings.port = args.port
        except Exception:
            pass
        mcp.run(transport="sse")
