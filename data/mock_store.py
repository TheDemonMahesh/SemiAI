"""
data/mock_store.py
Realistic mock semiconductor fab data store.

In production replace each function with a real data source:
  get_lot_data()        → MES / LIMS query
  get_active_anomalies()→ SPC real-time stream
  get_equipment_fleet() → CMMS database
  get_yield_trend()     → time-series DB (InfluxDB / TimescaleDB)
  get_test_plan()       → test program database
"""
from __future__ import annotations
import random
from datetime import datetime, timedelta

# ── Lot data ──────────────────────────────────────────────────────────────

def get_lot_data(lot_id: str = "LOT-2026-0312") -> dict:
    return {
        "lot_id":          lot_id,
        "product":         "CHIP-28NM-SOC",
        "stage":           "Wafer Sort",
        "process_node":    "28nm",
        "wafers":          25,
        "total_dies":      1247,
        "tested_dies":     1198,
        "pass_dies":       1128,
        "fail_dies":       70,
        "yield_pct":       round(1128 / 1198 * 100, 2),
        "target_yield_pct":92.0,
        "started_at":      (datetime.utcnow() - timedelta(hours=6)).isoformat(),
    }


def get_all_lots() -> list[dict]:
    lots = []
    for i in range(8):
        lid  = f"LOT-2026-{308+i:04d}"
        fail = random.randint(40, 120)
        tot  = 1198
        lots.append({
            "lot_id":    lid,
            "yield_pct": round((tot - fail) / tot * 100, 2),
            "status":    random.choice(["In Test", "Complete", "On Hold", "In Test"]),
            "stage":     random.choice(["Wafer Sort", "Final Test", "Mid-Line"]),
            "fail_dies": fail,
        })
    return lots


def get_yield_trend(hours: int = 24) -> list[dict]:
    trend, base, now = [], 93.5, datetime.utcnow()
    for i in range(hours):
        base += random.gauss(0, 0.3)
        base  = max(88.0, min(98.0, base))
        trend.append({
            "timestamp": (now - timedelta(hours=hours - i)).isoformat(),
            "yield_pct": round(base, 2),
            "hour":      i,
        })
    return trend

# ── Anomalies ─────────────────────────────────────────────────────────────

def get_active_anomalies() -> list[dict]:
    return [
        {
            "id":         "ANO-2847",
            "equipment":  "Tester-03",
            "parameter":  "V_threshold",
            "value":      0.823,
            "nominal":    0.750,
            "sigma":      3.2,
            "severity":   "HIGH",
            "type":       "Drift",
            "detected_at":"14m ago",
            "spc_action": "Investigate",
            "lot_impact": ["LOT-2026-0312"],
        },
        {
            "id":         "ANO-2846",
            "equipment":  "Handler-01",
            "parameter":  "contact_resistance",
            "value":      4.2,
            "nominal":    3.5,
            "sigma":      2.3,
            "severity":   "MEDIUM",
            "type":       "Step",
            "detected_at":"31m ago",
            "spc_action": "Monitor",
            "lot_impact": ["LOT-2026-0311"],
        },
        {
            "id":         "ANO-2844",
            "equipment":  "Oven-02",
            "parameter":  "temperature_delta",
            "value":      3.1,
            "nominal":    0.0,
            "sigma":      1.9,
            "severity":   "MEDIUM",
            "type":       "Drift",
            "detected_at":"1h ago",
            "spc_action": "Monitor",
            "lot_impact": [],
        },
        {
            "id":         "ANO-2840",
            "equipment":  "Prober-04",
            "parameter":  "probe_force",
            "value":      78.0,
            "nominal":    80.0,
            "sigma":      1.1,
            "severity":   "LOW",
            "type":       "Drift",
            "detected_at":"2h ago",
            "spc_action": "Monitor",
            "lot_impact": [],
        },
    ]

# ── Equipment ─────────────────────────────────────────────────────────────

def get_equipment_fleet() -> list[dict]:
    return [
        {"id":"Tester-01",  "type":"Advantest T2000",       "health":94, "grade":"A", "pm_due_days":22, "alerts":0},
        {"id":"Tester-02",  "type":"Advantest T2000",       "health":88, "grade":"B", "pm_due_days":15, "alerts":1},
        {"id":"Tester-03",  "type":"Advantest T2000",       "health":67, "grade":"D", "pm_due_days":3,  "alerts":3},
        {"id":"Handler-01", "type":"Delta SCAN Handler",    "health":91, "grade":"A", "pm_due_days":18, "alerts":1},
        {"id":"Handler-02", "type":"Delta SCAN Handler",    "health":96, "grade":"A", "pm_due_days":30, "alerts":0},
        {"id":"Prober-04",  "type":"Tokyo Electron Prober", "health":85, "grade":"B", "pm_due_days":12, "alerts":1},
        {"id":"Oven-02",    "type":"Thermotron Burn-in",    "health":79, "grade":"C", "pm_due_days":8,  "alerts":2},
    ]

# ── Test plan ─────────────────────────────────────────────────────────────

def get_test_plan(plan_id: str = "TP_LOGIC_28NM_V4.2") -> dict:
    tests = [
        {"test_name":"DC_PARAMETRIC_VTH",   "time_ms":12.0,  "defect_catch_rate":0.72, "coverage_weight":0.85},
        {"test_name":"FUNCTIONAL_SCAN_FULL", "time_ms":145.0, "defect_catch_rate":0.88, "coverage_weight":0.95},
        {"test_name":"SRAM_RETENTION_1MS",  "time_ms":35.0,  "defect_catch_rate":0.65, "coverage_weight":0.78},
        {"test_name":"IDDQ_SCAN",           "time_ms":28.0,  "defect_catch_rate":0.79, "coverage_weight":0.90},
        {"test_name":"SPEED_BINNING_MAX",   "time_ms":55.0,  "defect_catch_rate":0.45, "coverage_weight":0.70},
        {"test_name":"LEAKAGE_IDDQ_STATIC", "time_ms":18.0,  "defect_catch_rate":0.81, "coverage_weight":0.88},
        {"test_name":"CONTACT_RESISTANCE",  "time_ms":8.0,   "defect_catch_rate":0.68, "coverage_weight":0.75},
        {"test_name":"SCAN_COMPRESSION_X8", "time_ms":78.0,  "defect_catch_rate":0.91, "coverage_weight":0.96},
        {"test_name":"SRAM_MARGIN_VMIN",    "time_ms":42.0,  "defect_catch_rate":0.70, "coverage_weight":0.82},
        {"test_name":"POWER_ON_RESET",      "time_ms":5.0,   "defect_catch_rate":0.88, "coverage_weight":0.50},
        {"test_name":"PLL_LOCK_TIME",       "time_ms":31.0,  "defect_catch_rate":0.48, "coverage_weight":0.55},
        {"test_name":"BURNIN_SHORT",        "time_ms":180.0, "defect_catch_rate":0.35, "coverage_weight":0.72},
        {"test_name":"IO_DRIVE_STRENGTH",   "time_ms":15.0,  "defect_catch_rate":0.52, "coverage_weight":0.65},
        {"test_name":"ANALOG_ADC_LIN",      "time_ms":67.0,  "defect_catch_rate":0.55, "coverage_weight":0.60},
        {"test_name":"FUNC_SCAN_FAST",      "time_ms":95.0,  "defect_catch_rate":0.84, "coverage_weight":0.92},
    ]
    return {
        "plan_id":       plan_id,
        "tests":         tests,
        "total_tests":   len(tests),
        "total_time_sec":round(sum(t["time_ms"] for t in tests) / 1000, 2),
        "coverage_pct":  98.7,
    }

# ── Process params ────────────────────────────────────────────────────────

def get_process_params(lot_id: str) -> dict:
    return {
        "lot_id":              lot_id,
        "gate_oxide_nm":       round(2.1  + random.gauss(0, 0.04), 3),
        "poly_cd_nm":          round(28.0 + random.gauss(0, 0.7),  1),
        "metal1_rs_ohm_sq":    round(0.065 + random.gauss(0, 0.003),4),
        "anneal_temp_C":       round(1050 + random.gauss(0, 2.5),  1),
        "etch_uniformity_pct": round(2.1  + abs(random.gauss(0, 0.3)), 2),
        "implant_dose_cm2":    "1.20e+13",
        "cmp_removal_rate":    round(1800 + random.gauss(0, 45),   0),
    }

# ── Failure history ───────────────────────────────────────────────────────

def get_failure_history(lot_id: str) -> dict:
    return {
        "lot_id":      lot_id,
        "fail_modes": {
            "SRAM_RETENTION": {"count":28, "pct":40},
            "IDDQ_HIGH":      {"count":18, "pct":26},
            "VTH_DRIFT":      {"count":14, "pct":20},
            "CONTACT_OPEN":   {"count":10, "pct":14},
        },
        "bitmap_pattern": "clustered_upper_left",
        "worst_test":     "SRAM_RETENTION_1MS",
        "die_fail_shape": "edge_effect",
    }

# ── Dashboard snapshot ────────────────────────────────────────────────────

def get_dashboard_summary() -> dict:
    lots      = get_all_lots()
    anomalies = get_active_anomalies()
    fleet     = get_equipment_fleet()
    return {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "kpis": {
            "current_yield_pct":    94.2,
            "target_yield_pct":     92.0,
            "active_lots":          sum(1 for l in lots if l["status"] == "In Test"),
            "active_anomalies":     len(anomalies),
            "critical_anomalies":   sum(1 for a in anomalies if a["severity"] == "HIGH"),
            "equipment_avg_health": round(sum(e["health"] for e in fleet) / len(fleet), 1),
            "test_coverage_pct":    98.7,
            "total_failures_1h":    47,
        },
        "lots":        lots[:6],
        "anomalies":   anomalies,
        "equipment":   fleet,
        "yield_trend": get_yield_trend(24),
    }
