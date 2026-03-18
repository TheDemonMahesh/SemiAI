"""
services/ollama_client.py
Async Ollama client — wraps all local model calls.
Each service passes its own model name; one shared HTTP client.
"""
from __future__ import annotations
import json
import re
import asyncio
import httpx
from typing import AsyncGenerator
from config.settings import settings


class OllamaClient:
    """
    Async client for Ollama local models.

    Usage:
        client = get_client()
        text   = await client.chat(model="mistral:7b", messages=[...])
        data   = await client.chat_json(model="mistral:7b", messages=[...])
        async for token in client.stream_tokens(model=..., messages=[...]):
            print(token, end="", flush=True)
    """

    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.ollama.base_url).rstrip("/")
        self._http = httpx.AsyncClient(
            base_url   = self.base_url,
            timeout    = httpx.Timeout(settings.ollama.timeout),
        )

    # ── Core chat ─────────────────────────────────────────────────────────

    async def chat(
        self,
        model:       str,
        messages:    list[dict],
        system:      str   = "",
        temperature: float = 0.05,
    ) -> str:
        """Send a chat request; return full response text."""
        payload: dict = {
            "model":   model,
            "messages":messages,
            "stream":  False,
            "options": {"temperature": temperature, "num_gpu": 0},
        }
        if system:
            payload["system"] = system
        try:
            resp = await self._http.post("/api/chat", json=payload)
        except httpx.ConnectError:
            raise RuntimeError(
                f"Ollama not running at {self.base_url}. "
                "Start it with:  OLLAMA_NUM_GPU=0 ollama serve"
            )
        if resp.status_code == 404:
            raise RuntimeError(
                f"Model '{model}' not found in Ollama. "
                f"Pull it with:  ollama pull {model}\n"
                f"Available models: run 'ollama list'"
            )
        resp.raise_for_status()
        data = resp.json()
        if "message" not in data:
            raise RuntimeError(f"Unexpected Ollama response: {data}")
        return data["message"]["content"]

    # ── JSON-enforced chat ────────────────────────────────────────────────

    async def chat_json(
        self,
        model:    str,
        messages: list[dict],
        system:   str = "",
        retries:  int = 2,
    ) -> dict:
        """Chat call that MUST return valid JSON. Retries with stricter prompt."""
        msgs = list(messages)
        for attempt in range(retries + 1):
            raw = await self.chat(model=model, messages=msgs, system=system)
            result = _extract_json(raw)
            if result:
                return result
            if attempt < retries:
                msgs = msgs + [{
                    "role":    "user",
                    "content": "Your response was not valid JSON. "
                               "Reply ONLY with the JSON object, no other text.",
                }]
        raise ValueError(f"{model} failed to return valid JSON. Last output: {raw[:300]}")

    # ── Streaming tokens ─────────────────────────────────────────────────

    async def stream_tokens(
        self,
        model:    str,
        messages: list[dict],
        system:   str = "",
    ) -> AsyncGenerator[str, None]:
        """Yield tokens as they arrive — for streaming UI."""
        payload = {
            "model":   model,
            "messages":messages,
            "stream":  True,
            "options": {"temperature": 0.1},
        }
        if system:
            payload["system"] = system
        async with self._http.stream("POST", "/api/chat", json=payload) as r:
            async for line in r.aiter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                token = chunk.get("message", {}).get("content", "")
                if token:
                    yield token
                if chunk.get("done"):
                    break

    # ── Model availability ────────────────────────────────────────────────

    async def list_models(self) -> list[str]:
        resp = await self._http.get("/api/tags")
        resp.raise_for_status()
        return [m["name"] for m in resp.json().get("models", [])]

    async def is_available(self, model: str) -> bool:
        try:
            models = await self.list_models()
            return any(model.split(":")[0] in m for m in models)
        except Exception:
            return False

    async def close(self):
        await self._http.aclose()


# ── Shared singleton ──────────────────────────────────────────────────────

_client: OllamaClient | None = None


def get_client() -> OllamaClient:
    global _client
    if _client is None:
        _client = OllamaClient()
    return _client


# ── JSON extraction helper ────────────────────────────────────────────────

def _extract_json(text: str) -> dict:
    """Extract JSON from LLM output that may have markdown fences or extra text."""
    text = text.strip()
    # Direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Strip markdown fences
    stripped = re.sub(r"```(?:json)?\s*", "", text).replace("```", "").strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    # Find first { ... } block
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group())
        except json.JSONDecodeError:
            pass
    return {}
