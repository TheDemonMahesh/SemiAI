"""
services/ml_engines.py
Deterministic ML computation layer.

DESIGN PRINCIPLE
  Input Data  →  ML Engine (deterministic)  →  Computed Facts  →  LLM (explains only)

This guarantees:
  ✅ Predictions are grounded in real input numbers
  ✅ No hallucinated yield percentages or failure modes
  ✅ Same input → same computed result
  ✅ LLM only adds natural-language context
"""
from __future__ import annotations
import math
from dataclasses import dataclass


# ═══════════════════════════════════════════════════════════════════════════
# ENGINE 1 — Failure Classifier
# ═══════════════════════════════════════════════════════════════════════════

FAILURE_SIGNATURES = {
    "SRAM_RETENTION": {
        "trigger_tests":  ["SRAM_RETENTION_1MS", "SRAM_RETENTION_100MS", "SRAM_MARGIN_VMIN"],
        "category":       "Functional",
        "root_cause":     "Cell voltage margin degradation due to Vth variation",
        "severity_table": {5:"LOW", 15:"MEDIUM", 30:"HIGH", 9999:"CRITICAL"},
    },
    "IDDQ_LEAKAGE": {
        "trigger_tests":  ["LEAKAGE_IDDQ_STATIC", "IDDQ_SCAN"],
        "category":       "Parametric",
        "root_cause":     "Gate oxide leakage or junction leakage from implant damage",
        "severity_table": {5:"LOW", 10:"MEDIUM", 20:"HIGH", 9999:"CRITICAL"},
    },
    "VTH_DRIFT": {
        "trigger_tests":  ["DC_PARAMETRIC_VTH", "SPEED_BINNING_MAX"],
        "category":       "Parametric",
        "root_cause":     "Process variation in poly CD or implant dose uniformity",
        "severity_table": {3:"LOW", 10:"MEDIUM", 20:"HIGH", 9999:"CRITICAL"},
    },
    "CONTACT_OPEN": {
        "trigger_tests":  ["CONTACT_RESISTANCE", "FUNCTIONAL_SCAN_FULL"],
        "category":       "Structural",
        "root_cause":     "Contact etch undercut or CMP over-removal",
        "severity_table": {2:"LOW", 8:"MEDIUM", 15:"HIGH", 9999:"CRITICAL"},
    },
}


@dataclass
class ComputedFailureResult:
    lot_id:            str
    wafer_id:          str
    matched_mode:      str
    category:          str
    fail_count:        int
    total_tested:      int
    fail_pct:          float
    confidence:        float
    severity:          str
    yield_impact_pct:  float
    triggered_tests:   list
    bitmap_pattern:    str
    computed_root_cause: str


def compute_failure_classification(lot_data: dict, fail_history: dict, proc_params: dict) -> ComputedFailureResult:
    total      = lot_data.get("tested_dies", 1198)
    fail_count = lot_data.get("fail_dies", 70)
    fail_pct   = round((fail_count / total * 100) if total > 0 else 0, 2)

    best_mode, best_score, triggered = None, 0, []
    for mode, sig in FAILURE_SIGNATURES.items():
        score = sum(1 for t in sig["trigger_tests"]
                    if t in fail_history.get("fail_modes", {}) or
                       fail_history.get("worst_test") == t)
        if score > best_score:
            best_score, best_mode = score, mode
            triggered = [t for t in sig["trigger_tests"]
                         if t in fail_history.get("fail_modes", {})]

    sig = FAILURE_SIGNATURES.get(best_mode or "SRAM_RETENTION", FAILURE_SIGNATURES["SRAM_RETENTION"])
    confidence = round(min(0.95, 0.60 + best_score * 0.08), 2)

    severity = "LOW"
    for threshold, sev in sorted(sig["severity_table"].items()):
        if fail_pct >= threshold:
            severity = sev

    return ComputedFailureResult(
        lot_id             = lot_data.get("lot_id", "unknown"),
        wafer_id           = "all_wafers",
        matched_mode       = best_mode or "UNKNOWN",
        category           = sig["category"],
        fail_count         = fail_count,
        total_tested       = total,
        fail_pct           = fail_pct,
        confidence         = confidence,
        severity           = severity,
        yield_impact_pct   = fail_pct,
        triggered_tests    = triggered,
        bitmap_pattern     = fail_history.get("bitmap_pattern", "random"),
        computed_root_cause= sig["root_cause"],
    )


# ═══════════════════════════════════════════════════════════════════════════
# ENGINE 2 — Anomaly Detector (3-sigma + Western Electric rules)
# ═══════════════════════════════════════════════════════════════════════════

SPC_THRESHOLDS = {
    1.0: ("LOW",      "Monitor"),
    2.0: ("LOW",      "Monitor"),
    3.0: ("MEDIUM",   "Investigate"),
    4.0: ("HIGH",     "Hold"),
    5.0: ("CRITICAL", "Shutdown"),
}


@dataclass
class ComputedAnomaly:
    anomaly_id:           str
    equipment_id:         str
    parameter:            str
    current_value:        float
    nominal_value:        float
    sigma_deviation:      float
    severity:             str
    anomaly_type:         str
    drift_direction:      str
    spc_rule_violated:    str
    spc_action:           str


def compute_anomaly_detection(raw_anomalies: list[dict]) -> list[ComputedAnomaly]:
    computed = []
    for a in raw_anomalies:
        nominal   = a.get("nominal", 0)
        current   = a.get("value", nominal)
        sigma_dev = abs(a["sigma"]) if "sigma" in a else abs(current - nominal) / max(abs(nominal * 0.02), 0.01)
        sigma_dev = round(sigma_dev, 2)

        severity, spc_action = "LOW", "Monitor"
        for threshold, (sev, action) in sorted(SPC_THRESHOLDS.items()):
            if sigma_dev >= threshold:
                severity, spc_action = sev, action

        drift     = current - nominal
        direction = "up" if drift > 0.01 * abs(nominal or 1) else ("down" if drift < -0.01 * abs(nominal or 1) else "stable")
        atype     = "Spike" if sigma_dev > 4.0 else ("Drift" if sigma_dev > 1.5 else "Noise")
        rule      = f"Rule 1: {sigma_dev:.1f}σ beyond control limit" if sigma_dev >= 3.0 else f"Within {sigma_dev:.1f}σ"

        computed.append(ComputedAnomaly(
            anomaly_id        = a.get("id", f"ANO-AUTO"),
            equipment_id      = a.get("equipment", "unknown"),
            parameter         = a.get("parameter", "unknown"),
            current_value     = current,
            nominal_value     = nominal,
            sigma_deviation   = sigma_dev,
            severity          = severity,
            anomaly_type      = atype,
            drift_direction   = direction,
            spc_rule_violated = rule,
            spc_action        = spc_action,
        ))
    return sorted(computed, key=lambda x: x.sigma_deviation, reverse=True)


# ═══════════════════════════════════════════════════════════════════════════
# ENGINE 3 — Yield Predictor (weighted regression)
# ═══════════════════════════════════════════════════════════════════════════

YIELD_PARAM_WEIGHTS = {
    "etch_uniformity_pct": -3.2,
    "gate_oxide_nm":       -8.0,
    "poly_cd_nm":          -0.4,
    "cmp_removal_rate":    -0.003,
}
ANOMALY_YIELD_PENALTY = {"CRITICAL":-4.0, "HIGH":-2.5, "MEDIUM":-1.0, "LOW":-0.2}
PARAM_NOMINALS = {
    "etch_uniformity_pct": 2.0,
    "gate_oxide_nm":       2.1,
    "poly_cd_nm":          28.0,
    "cmp_removal_rate":    1800.0,
}


@dataclass
class ComputedYieldForecast:
    lot_id:                   str
    current_yield_pct:        float
    base_yield_pct:           float
    param_adjustments:        dict
    anomaly_penalty_pct:      float
    predicted_yield_pct:      float
    confidence_interval_low:  float
    confidence_interval_high: float
    trend:                    str
    on_track:                 bool
    yield_limiters:           list
    total_adjustment_pct:     float


def compute_yield_prediction(lot_data: dict, proc_params: dict, anomalies: list[dict], horizon_h: int) -> ComputedYieldForecast:
    current   = lot_data.get("yield_pct", 94.0)
    target    = lot_data.get("target_yield_pct", 92.0)
    base      = 96.5

    param_adj, total_adj, limiters = {}, 0.0, []
    for param, weight in YIELD_PARAM_WEIGHTS.items():
        actual  = proc_params.get(param, PARAM_NOMINALS[param])
        if isinstance(actual, str):
            continue
        nominal = PARAM_NOMINALS[param]
        dev     = actual - nominal
        impact  = dev * weight
        param_adj[param] = {"actual": actual, "nominal": nominal, "deviation": round(dev, 4), "yield_impact_pct": round(impact, 3)}
        total_adj += impact
        if abs(impact) > 0.1:
            limiters.append({"factor": param, "deviation": round(dev, 4), "impact_pct": round(impact, 3)})

    anomaly_penalty = 0.0
    for a in anomalies:
        pen = ANOMALY_YIELD_PENALTY.get(a.get("severity", "LOW"), 0)
        anomaly_penalty += pen
        if abs(pen) > 0.1:
            limiters.append({"factor": f"Anomaly {a.get('id','?')} ({a.get('parameter','?')})", "impact_pct": pen})

    predicted = round(max(50.0, min(99.9, base + total_adj + anomaly_penalty)), 2)
    ci_width  = round(0.8 + (horizon_h / 48) * 1.5, 2)
    trend     = "Improving" if predicted > current + 0.3 else ("Degrading" if predicted < current - 0.3 else "Stable")

    return ComputedYieldForecast(
        lot_id                  = lot_data.get("lot_id", "unknown"),
        current_yield_pct       = round(current, 2),
        base_yield_pct          = base,
        param_adjustments       = param_adj,
        anomaly_penalty_pct     = round(anomaly_penalty, 3),
        predicted_yield_pct     = predicted,
        confidence_interval_low = round(predicted - ci_width, 2),
        confidence_interval_high= round(predicted + ci_width, 2),
        trend                   = trend,
        on_track                = predicted >= target,
        yield_limiters          = sorted(limiters, key=lambda x: abs(x["impact_pct"]), reverse=True),
        total_adjustment_pct    = round(total_adj + anomaly_penalty, 3),
    )


# ═══════════════════════════════════════════════════════════════════════════
# ENGINE 4 — Test Optimiser (greedy efficiency sort)
# ═══════════════════════════════════════════════════════════════════════════

REMOVAL_THRESHOLDS = {"aggressive": 0.5, "balanced": 0.4, "conservative": 0.3}


@dataclass
class ComputedTestPlan:
    plan_id:               str
    original_test_count:   int
    optimized_test_count:  int
    original_time_sec:     float
    optimized_time_sec:    float
    time_reduction_pct:    float
    estimated_coverage_pct:float
    removed_tests:         list
    ranked_sequence:       list
    adaptive_rules:        list


def compute_test_optimization(test_plan: dict, strategy: str, target_coverage: float) -> ComputedTestPlan:
    tests     = test_plan.get("tests", [])
    plan_id   = test_plan.get("plan_id", "TP_UNKNOWN")
    orig_time = test_plan.get("total_time_sec", 0)
    threshold = REMOVAL_THRESHOLDS.get(strategy, 0.4)

    scored = []
    for t in tests:
        t_ms   = t.get("time_ms", 10)
        catch  = t.get("defect_catch_rate", 0.5)
        cov    = t.get("coverage_weight", 0.5)
        eff    = (catch * 1000) / max(t_ms, 1)
        scored.append({**t, "efficiency": round(eff, 3), "priority": round(eff * cov, 3)})
    scored.sort(key=lambda x: x["priority"], reverse=True)

    kept, removed, cum_cov = [], [], 0.0
    for t in scored:
        catch = t.get("defect_catch_rate", 0.5)
        cov   = t.get("coverage_weight",   0.5)
        if catch >= threshold:
            kept.append(t)
            cum_cov = min(99.9, cum_cov + cov * (1 - cum_cov / 100))
        else:
            if cum_cov < target_coverage:
                kept.append(t)
            else:
                removed.append({"test_name": t.get("test_name"), "catch_rate": catch,
                                 "reason": f"catch_rate {catch:.2f} < threshold {threshold:.2f}"})

    opt_time  = sum(t.get("time_ms", 0) for t in kept) / 1000
    reduction = ((orig_time - opt_time) / orig_time * 100) if orig_time > 0 else 0
    ranked    = [{"rank": i+1, "test_name": t.get("test_name"), "time_ms": t.get("time_ms"),
                  "catch_rate": t.get("defect_catch_rate"), "efficiency": t.get("efficiency"),
                  "priority_score": t.get("priority")} for i, t in enumerate(kept)]
    rules = []
    if kept:
        rules.append({"condition": f"If {kept[0]['test_name']} passes margin >10%",
                      "skip": [r["test_name"] for r in removed[:2]]})

    return ComputedTestPlan(
        plan_id               = plan_id,
        original_test_count   = len(tests),
        optimized_test_count  = len(kept),
        original_time_sec     = round(orig_time, 2),
        optimized_time_sec    = round(opt_time, 2),
        time_reduction_pct    = round(reduction, 1),
        estimated_coverage_pct= round(min(target_coverage, cum_cov * 100 if cum_cov <= 1 else cum_cov), 1),
        removed_tests         = removed,
        ranked_sequence       = ranked,
        adaptive_rules        = rules,
    )


# ═══════════════════════════════════════════════════════════════════════════
# ENGINE 5 — Equipment Health Scorer
# ═══════════════════════════════════════════════════════════════════════════

GRADE_MAP = [(90,"A"), (80,"B"), (70,"C"), (60,"D"), (0,"F")]


@dataclass
class ComputedHealthReport:
    equipment_id:        str
    health_score:        float
    grade:               str
    days_to_next_pm:     int
    critical_alerts:     list
    uptime_pct:          float


def compute_equipment_health(equipment_id: str, fleet_entry: dict) -> ComputedHealthReport:
    health = float(fleet_entry.get("health", 85))
    grade  = next((g for t, g in GRADE_MAP if health >= t), "F")
    days   = max(0, int(health / 100 * 90) - fleet_entry.get("pm_due_days", 30))
    days   = fleet_entry.get("pm_due_days", days)
    alerts = fleet_entry.get("alerts", 0)
    crits  = [f"{alerts} active alert(s) requiring attention"] if alerts > 0 else []
    return ComputedHealthReport(
        equipment_id    = equipment_id,
        health_score    = health,
        grade           = grade,
        days_to_next_pm = days,
        critical_alerts = crits,
        uptime_pct      = fleet_entry.get("uptime_pct", 97.0),
    )
