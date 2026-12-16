"""Dynamic AI model & inference backend optimizer with strict memory safety."""

from __future__ import annotations

from pathlib import Path

from core.hardware.models import (
    AccelBackend,
    GPUInfo,
    HardwareOverride,
    HardwareProfile,
    InferencePlan,
    ModelSpec,
)

DEFAULT_MODEL_CATALOG: list[ModelSpec] = [
    ModelSpec(name="llama3.1:70b-instruct-q4_K_M", params_b=70.0, vram_required_mb=42000, ram_required_mb=45000, tier="ultra", supports_hybrid=True),
    ModelSpec(name="llama3.1:8b-instruct-q4_K_M", params_b=8.0, vram_required_mb=5800, ram_required_mb=6500, tier="standard", supports_hybrid=True),
    ModelSpec(name="llama3.2:3b-instruct-q4_K_M", params_b=3.0, vram_required_mb=2600, ram_required_mb=3200, tier="balanced", supports_hybrid=True),
    ModelSpec(name="llama3.2:1b-instruct-q4_K_M", params_b=1.0, vram_required_mb=1200, ram_required_mb=1600, tier="compact", supports_hybrid=True),
    ModelSpec(name="qwen2.5:0.5b-instruct-q4_K_M", params_b=0.5, vram_required_mb=700, ram_required_mb=900, tier="tiny", supports_hybrid=False),
]


class ModelOptimizer:
    """Selects optimal inference device (GPU/Hybrid/CPU) and model size without OOM risk."""

    def __init__(
        self,
        catalog: list[ModelSpec] | None = None,
        max_ram_fraction: float = 0.70,
        max_vram_fraction: float = 0.85,
        min_free_ram_mb: int = 1024,
        override_path: str | Path = "/opt/aion/data/hardware_override.json",
    ) -> None:
        self.catalog = catalog or DEFAULT_MODEL_CATALOG
        self.max_ram_fraction = max_ram_fraction
        self.max_vram_fraction = max_vram_fraction
        self.min_free_ram_mb = min_free_ram_mb
        self.override_path = Path(override_path)

    def load_override(self) -> HardwareOverride:
        if self.override_path.exists():
            try:
                return HardwareOverride.model_validate_json(self.override_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return HardwareOverride()

    def save_override(self, override: HardwareOverride) -> HardwareOverride:
        self.override_path.parent.mkdir(parents=True, exist_ok=True)
        self.override_path.write_text(override.model_dump_json(indent=2), encoding="utf-8")
        return override

    def safe_ram_budget_mb(self, profile: HardwareProfile) -> int:
        by_fraction = int(profile.memory.available_mb * self.max_ram_fraction)
        by_headroom = max(0, profile.memory.available_mb - self.min_free_ram_mb)
        return max(0, min(by_fraction, by_headroom))

    def safe_vram_budget_mb(self, gpu: GPUInfo) -> int:
        usable = gpu.vram_free_mb if gpu.vram_free_mb > 0 else gpu.vram_total_mb
        return max(0, int(usable * self.max_vram_fraction))

    @staticmethod
    def _preferred_gpu_backend(gpu: GPUInfo) -> AccelBackend:
        for b in ("cuda", "rocm", "intel-sycl", "vulkan"):
            if b in gpu.backends:
                return b
        return "cpu"

    def _best_gpu(self, profile: HardwareProfile) -> GPUInfo | None:
        healthy = [g for g in profile.gpus if g.healthy and g.vendor != "none" and self._preferred_gpu_backend(g) != "cpu"]
        if not healthy:
            return None
        priority = {"cuda": 3, "rocm": 2, "intel-sycl": 1, "vulkan": 0}
        return max(
            healthy,
            key=lambda g: (priority.get(self._preferred_gpu_backend(g), -1), g.vram_free_mb or g.vram_total_mb),
        )

    def _find_spec(self, model_name: str) -> ModelSpec | None:
        for spec in self.catalog:
            if spec.name == model_name:
                return spec
        return None

    def select_plan(
        self,
        profile: HardwareProfile,
        *,
        force_cpu_fallback: bool = False,
        override: HardwareOverride | None = None,
    ) -> InferencePlan:
        ov = override or self.load_override()
        ram_budget = self.safe_ram_budget_mb(profile)
        cpu_threads = max(1, min(profile.cpu.physical_cores, profile.cpu.logical_threads))
        gpu = None if force_cpu_fallback else self._best_gpu(profile)

        if ov.enabled and ov.mode == "cpu":
            gpu = None

        manual_spec = self._find_spec(ov.model_name) if (ov.enabled and ov.model_name) else None
        candidates = [manual_spec] if manual_spec else self.catalog

        for spec in candidates:
            if spec is None:
                continue

            if gpu is not None and (not ov.enabled or ov.mode in ("auto", "gpu")):
                vram_budget = self.safe_vram_budget_mb(gpu)
                backend = self._preferred_gpu_backend(gpu)
                if spec.vram_required_mb <= vram_budget:
                    return InferencePlan(
                        selected_model=spec.name,
                        model_tier=spec.tier,
                        execution_mode="gpu",
                        backend=backend,
                        gpu_index=gpu.index,
                        gpu_model=gpu.model,
                        gpu_layers_pct=100,
                        cpu_threads=max(1, cpu_threads // 2),
                        estimated_vram_mb=spec.vram_required_mb,
                        estimated_ram_mb=min(ram_budget, 512),
                        reason=f"Full {backend.upper()} GPU acceleration on {gpu.model} ({vram_budget} MB safe VRAM budget).",
                        manual_override=ov.enabled,
                        fallback_active=force_cpu_fallback,
                    )

            if gpu is not None and spec.supports_hybrid and (not ov.enabled or ov.mode in ("auto", "hybrid")):
                vram_budget = self.safe_vram_budget_mb(gpu)
                backend = self._preferred_gpu_backend(gpu)
                if vram_budget >= int(spec.vram_required_mb * 0.40) and (vram_budget + ram_budget) >= spec.ram_required_mb:
                    gpu_pct = min(90, max(40, int((vram_budget / spec.vram_required_mb) * 100)))
                    ram_needed = max(512, spec.ram_required_mb - vram_budget)
                    if ram_needed <= ram_budget:
                        return InferencePlan(
                            selected_model=spec.name,
                            model_tier=spec.tier,
                            execution_mode="hybrid",
                            backend=backend,
                            gpu_index=gpu.index,
                            gpu_model=gpu.model,
                            gpu_layers_pct=gpu_pct,
                            cpu_threads=cpu_threads,
                            estimated_vram_mb=vram_budget,
                            estimated_ram_mb=ram_needed,
                            reason=f"Hybrid {backend.upper()}+CPU offload ({gpu_pct}% GPU layers, {ram_needed} MB RAM).",
                            manual_override=ov.enabled,
                            fallback_active=force_cpu_fallback,
                        )

            if not ov.enabled or ov.mode in ("auto", "cpu") or force_cpu_fallback:
                if spec.ram_required_mb <= ram_budget:
                    if not manual_spec and spec.params_b > 8.0:
                        continue
                    reason = (
                        "Automatic CPU fallback active after GPU failure."
                        if force_cpu_fallback
                        else f"CPU inference ({cpu_threads} threads, {ram_budget} MB safe RAM budget)."
                    )
                    return InferencePlan(
                        selected_model=spec.name,
                        model_tier=spec.tier,
                        execution_mode="cpu",
                        backend="cpu",
                        gpu_index=None,
                        gpu_model=None,
                        gpu_layers_pct=0,
                        cpu_threads=cpu_threads,
                        estimated_vram_mb=0,
                        estimated_ram_mb=spec.ram_required_mb,
                        reason=reason,
                        manual_override=ov.enabled,
                        fallback_active=force_cpu_fallback,
                    )

        if manual_spec is not None:
            return self.select_plan(profile, force_cpu_fallback=force_cpu_fallback, override=HardwareOverride(enabled=False))

        smallest = self.catalog[-1]
        return InferencePlan(
            selected_model=smallest.name,
            model_tier=smallest.tier,
            execution_mode="cpu",
            backend="cpu",
            cpu_threads=cpu_threads,
            estimated_vram_mb=0,
            estimated_ram_mb=min(ram_budget, smallest.ram_required_mb),
            reason="Low-memory safe mode: constrained to smallest quantized model.",
            manual_override=False,
            fallback_active=force_cpu_fallback,
        )
