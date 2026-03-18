"""
config/settings.py
Central configuration — model assignments, ports, Ollama settings.

LOCAL MODEL ASSIGNMENTS
═══════════════════════════════════════════════════════════════════════════
  Service                 Model                Reason
  ──────────────────────  ───────────────────  ──────────────────────────────
  Failure Classification  tinyllama       Chain-of-thought reasoning
  Anomaly Detection       tinyllama          Fast JSON, high-volume queries
  Yield Prediction        qwen2.5:0.5b          Causal + numerical reasoning
  Test Optimisation       qwen2.5:0.5b            Sequential planning
  Equipment Health        qwen2.5:0.5b          Lightweight, 30 s polling
  UI Agent / Orchestrator qwen2.5:0.5b         Best local multi-tool agent
═══════════════════════════════════════════════════════════════════════════

"""
from __future__ import annotations
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

# CPU-only mode — no CUDA/NVIDIA drivers required
os.environ.setdefault("OLLAMA_NUM_GPU", "0")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")


@dataclass
class Models:
    # Demo defaults — tiny models (~2.8 GB total, CPU-friendly)
    # Replace with production models in .env when ready
    failure_classification: str = "tinyllama"
    anomaly_detection:      str = "tinyllama"
    yield_prediction:       str = "qwen2.5:0.5b"
    test_optimization:      str = "qwen2.5:0.5b"
    equipment_health:       str = "qwen2.5:0.5b"
    ui_agent:               str = "qwen2.5:0.5b"


@dataclass
class Ports:
    mcp_server:  int = 8090
    api_gateway: int = 8080


@dataclass
class OllamaConfig:
    base_url: str = "http://localhost:11434"
    timeout:  int = 120


class Settings:
    def __init__(self):
        self.models = Models(
            failure_classification = os.getenv("MODEL_FAILURE",   "tinyllama"),
            anomaly_detection      = os.getenv("MODEL_ANOMALY",   "tinyllama"),
            yield_prediction       = os.getenv("MODEL_YIELD",     "qwen2.5:0.5b"),
            test_optimization      = os.getenv("MODEL_TEST_OPT",  "qwen2.5:0.5b"),
            equipment_health       = os.getenv("MODEL_EQUIPMENT", "qwen2.5:0.5b"),
            ui_agent               = os.getenv("MODEL_AGENT",     "qwen2.5:0.5b"),
        )
        self.ports = Ports(
            mcp_server  = int(os.getenv("MCP_SERVER_PORT",  8090)),
            api_gateway = int(os.getenv("API_GATEWAY_PORT", 8080)),
        )
        self.ollama = OllamaConfig(
            base_url = os.getenv("OLLAMA_HOST",    "http://localhost:11434"),
            timeout  = int(os.getenv("OLLAMA_TIMEOUT", 120)),
        )
        self.data_mode = os.getenv("DATA_MODE", "mock")

    def print_table(self):
        m = self.models
        rows = [
            ("Failure Classification", m.failure_classification, "tinyllama chain-of-thought"),
            ("Anomaly Detection",      m.anomaly_detection,      "tinyllama  JSON output"),
            ("Yield Prediction",       m.yield_prediction,       "qwen2.5:0.5b causal reasoning"),
            ("Test Optimisation",      m.test_optimization,      "qwen2.5:0.5b sequential planning"),
            ("Equipment Health",       m.equipment_health,       "qwen2.5:0.5b lightweight"),
            ("UI Agent",               m.ui_agent,               "qwen2.5:0.5b best local agent"),
        ]
        print("┌─────────────────────────────┬──────────────────────┬──────────────────────────────┐")
        print("│ Service                     │ Model                │ Reason                       │")
        print("├─────────────────────────────┼──────────────────────┼──────────────────────────────┤")
        for svc, mdl, reason in rows:
            print(f"│ {svc:<27} │ {mdl:<20} │ {reason:<28} │")
        print("└─────────────────────────────┴──────────────────────┴──────────────────────────────┘")


settings = Settings()
