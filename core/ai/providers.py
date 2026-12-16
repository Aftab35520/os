"""Model provider abstraction with Ollama streaming + GPU/CPU fallback."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

import httpx

from core.hardware.models import InferencePlan
from core.hardware.monitor import HardwareMonitor


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def is_available(self) -> bool:
        ...

    @abstractmethod
    async def list_models(self) -> list[str]:
        ...

    @abstractmethod
    async def generate(self, messages: list[dict[str, str]], plan: InferencePlan) -> dict[str, Any]:
        ...

    @abstractmethod
    async def stream_generate(self, messages: list[dict[str, str]], plan: InferencePlan) -> AsyncIterator[str]:
        ...


class OllamaProvider(LLMProvider):
    """Ollama HTTP provider honoring AION HardwareMonitor execution plans."""

    name = "ollama"

    def __init__(self, base_url: str = "http://127.0.0.1:11434", monitor: HardwareMonitor | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.monitor = monitor

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                if resp.status_code != 200:
                    return []
                return [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
        except Exception:
            return []

    @staticmethod
    def _build_payload(messages: list[dict[str, str]], plan: InferencePlan, stream: bool) -> dict[str, Any]:
        num_gpu = 0 if plan.execution_mode == "cpu" else max(1, int((plan.gpu_layers_pct / 100) * 32))
        return {
            "model": plan.selected_model,
            "messages": messages,
            "stream": stream,
            "options": {"num_thread": plan.cpu_threads, "num_gpu": num_gpu},
        }

    async def generate(self, messages: list[dict[str, str]], plan: InferencePlan) -> dict[str, Any]:
        payload = self._build_payload(messages, plan, stream=False)
        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
                if resp.status_code != 200:
                    err_txt = resp.text[:300]
                    if self.monitor and plan.execution_mode != "cpu" and any(
                        k in err_txt.lower() for k in ("cuda", "rocm", "gpu", "vram", "out of memory", "hip")
                    ):
                        fallback_plan = self.monitor.report_gpu_failure(f"Ollama GPU error: {err_txt}")
                        return await self.generate(messages, fallback_plan)
                    raise RuntimeError(f"Ollama returned HTTP {resp.status_code}: {err_txt}")
                data = resp.json()
                elapsed = max(0.01, time.perf_counter() - start)
                eval_count = data.get("eval_count", 0) or 0
                tps = (eval_count / elapsed) if eval_count else 0.0
                if self.monitor and tps > 0:
                    self.monitor.record_throughput(tps)
                return {
                    "text": data.get("message", {}).get("content", "").strip(),
                    "model": plan.selected_model,
                    "backend": plan.backend,
                    "execution_mode": plan.execution_mode,
                    "tokens_per_sec": round(tps, 2),
                }
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Ollama unreachable: {exc}") from exc

    async def stream_generate(self, messages: list[dict[str, str]], plan: InferencePlan) -> AsyncIterator[str]:
        payload = self._build_payload(messages, plan, stream=True)
        start = time.perf_counter()
        tokens = 0
        async with httpx.AsyncClient(timeout=90.0) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                if resp.status_code != 200:
                    err = (await resp.aread()).decode("utf-8", errors="ignore")[:300]
                    if self.monitor and plan.execution_mode != "cpu":
                        fb = self.monitor.report_gpu_failure(f"Ollama stream GPU error: {err}")
                        async for chunk in self.stream_generate(messages, fb):
                            yield chunk
                        return
                    raise RuntimeError(f"Ollama stream error {resp.status_code}: {err}")
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    obj = json.loads(line)
                    delta = obj.get("message", {}).get("content", "")
                    if delta:
                        tokens += 1
                        yield delta
                    if obj.get("done") and self.monitor and tokens:
                        elapsed = max(0.01, time.perf_counter() - start)
                        self.monitor.record_throughput(tokens / elapsed)
