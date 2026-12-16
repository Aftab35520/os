"""Data models for hardware detection, model optimization, and runtime monitoring."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field

GPUVendor = Literal["nvidia", "amd", "intel", "none"]
AccelBackend = Literal["cuda", "rocm", "intel-sycl", "vulkan", "cpu"]
ExecutionMode = Literal["gpu", "hybrid", "cpu"]


class CPUInfo(BaseModel):
    model: str
    physical_cores: int
    logical_threads: int
    architecture: str
    flags: list[str] = Field(default_factory=list)


class GPUInfo(BaseModel):
    index: int = 0
    vendor: GPUVendor = "none"
    model: str = "None"
    vram_total_mb: int = 0
    vram_free_mb: int = 0
    vram_used_mb: int = 0
    utilization_pct: float = 0.0
    temperature_c: float | None = None
    driver: str = ""
    backends: list[AccelBackend] = Field(default_factory=list)
    healthy: bool = False


class MemoryInfo(BaseModel):
    total_mb: int
    available_mb: int
    used_mb: int
    percent: float


class HardwareProfile(BaseModel):
    cpu: CPUInfo
    memory: MemoryInfo
    gpus: list[GPUInfo] = Field(default_factory=list)
    detected_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ModelSpec(BaseModel):
    name: str
    family: str = "llama"
    quantization: str = "Q4_K_M"
    params_b: float
    vram_required_mb: int
    ram_required_mb: int
    tier: Literal["ultra", "standard", "balanced", "compact", "tiny"]
    supports_hybrid: bool = True


class InferencePlan(BaseModel):
    selected_model: str
    model_tier: str
    execution_mode: ExecutionMode
    backend: AccelBackend
    gpu_index: int | None = None
    gpu_model: str | None = None
    gpu_layers_pct: int = 0
    cpu_threads: int = 1
    estimated_vram_mb: int = 0
    estimated_ram_mb: int = 0
    reason: str
    manual_override: bool = False
    fallback_active: bool = False


class HardwareOverride(BaseModel):
    enabled: bool = False
    mode: Literal["auto", "gpu", "hybrid", "cpu"] = "auto"
    model_name: str | None = None


class RuntimeTelemetry(BaseModel):
    cpu_percent: float
    ram_used_mb: int
    ram_total_mb: int
    ram_available_mb: int
    ram_percent: float
    gpus: list[GPUInfo] = Field(default_factory=list)
    active_plan: InferencePlan
    gpu_failure_streak: int = 0
    gpu_recovery_streak: int = 0
    model_reload_count: int = 0
    last_tokens_per_sec: float | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
